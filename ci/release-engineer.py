"""The facts for the release engineer, and the one guarded action it may take.

    release-engineer.py facts              everything that is known now, as JSON on standard output
    release-engineer.py promote VERSION    start the promotion of a candidate, and only if it is ready

The release engineer is a routine in Claude on the web, once a day (its prompt, kept in the routine
so that the owner can change the role at any time, says what it does with this). It reads. The one thing it may change is to start the workflow promote.yml for a
candidate, and the conditions for that are here, in code with tests, and not in a prompt: a candidate
is ready only when every BLOCKING check passes, the promotion is started with skip_wait false and no
reason (the wait is never skipped by this program), and nothing is started when a promotion is already
on its way. The promotion still waits for the owner's approval of the environment release.

Environment: GH_TOKEN (a read token is enough for `facts`; `promote` needs the right to run workflows),
GITHUB_REPOSITORY (default htcosta/quarkos). Everything that is read from the repository, the registry
or the web is data: this program never acts on what a page says, only on what it measures.
"""
import datetime
import json
import os
import re
import socket
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

REPO = os.environ.get("GITHUB_REPOSITORY", "htcosta/quarkos")
TOKEN = os.environ.get("GH_TOKEN", "")
MIN_HOURS = 48
# the jobs of a candidate's pipeline run that have to have succeeded
REQUIRED_JOBS = ("gate", "candidate", "candidate-iso", "vmsoak")
# the scheduled workflows, and how many hours without a run is too long (None: it runs on events)
WATCHES = {"addons-watch": 8 * 24, "posture": 30, "tools-watch": 8 * 24, "base-watch": 30, "image-watch": 13, "tools-lock": 30, "cleanup": 8 * 24, "pages": None}
IN_FLIGHT = ("queued", "in_progress", "waiting", "requested", "pending")
ACCEPT = ("application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json, "
          "application/vnd.docker.distribution.manifest.v2+json")
VERSION = re.compile(r"^\d{8}\.\d+$")
# the only places this program talks to; an address that an answer carries is not followed elsewhere
ALLOWED_HOSTS = ("api.github.com", "github.com", "ghcr.io", "quarkos.org")
SOURCE_DIRS = ("system_files/", "installer/", "control/", "build_files/", "ci/", "Containerfile")


def now():
    return datetime.datetime.now(datetime.timezone.utc)


def parse_time(text):
    return datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))


def age_hours(text):
    return (now() - parse_time(text)).total_seconds() / 3600


def http(url, headers=None, method="GET", data=None, timeout=30):
    """(status, headers, body); status 0 when the request could not be made at all, or is not allowed:
    only https, and only to the hosts above (the first address; a redirect of one of them is followed)"""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in ALLOWED_HOSTS:
        return 0, {}, b""
    # checked against ALLOWED_HOSTS just above
    req = urllib.request.Request(url, headers=headers or {}, method=method, data=data)  # nosemgrep: python-ssrf-request
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # nosemgrep: python-ssrf-request
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read()
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()
    except Exception:  # no network, a timeout: the caller says so
        return 0, {}, b""


def gh(path, method="GET", body=None):
    """(status, JSON or None) of the repository's API"""
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "quarkos-release-engineer",
               "X-GitHub-Api-Version": "2022-11-28"}
    if TOKEN:
        headers["Authorization"] = "Bearer " + TOKEN
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    status, _, raw = http(f"https://api.github.com/repos/{REPO}/{path}", headers, method, data)
    try:
        return status, (json.loads(raw) if raw else None)
    except ValueError:
        return status, None


def registry_token(repo):
    status, _, raw = http(f"https://ghcr.io/token?scope=repository:{repo}:pull")
    try:
        return json.loads(raw)["token"] if status == 200 else ""
    except (ValueError, KeyError):
        return ""


def image(repo, tag, token):
    """{digest, version, revision} of what a tag of a registry holds, or None when there is none"""
    headers = {"Authorization": "Bearer " + token, "Accept": ACCEPT}
    status, hdr, raw = http(f"https://ghcr.io/v2/{repo}/manifests/{tag}", headers)
    if status != 200:
        return None
    info = {"digest": hdr.get("docker-content-digest", ""), "version": "", "revision": ""}
    try:
        config = json.loads(raw)["config"]["digest"]
        status, _, blob = http(f"https://ghcr.io/v2/{repo}/blobs/{config}", headers)
        labels = (json.loads(blob).get("config") or {}).get("Labels") or {}
        info["version"] = labels.get("org.opencontainers.image.version", "")
        info["revision"] = labels.get("org.opencontainers.image.revision", "")
    except (ValueError, KeyError):
        pass
    return info


def signature_exists(repo, digest, token):
    """cosign keeps the signature of a digest under the tag sha256-<hex>.sig; whether it verifies is
    checked by the promotion itself, with the keys"""
    status, _, _ = http(f"https://ghcr.io/v2/{repo}/manifests/{digest.replace(':', '-')}.sig",
                        {"Authorization": "Bearer " + token, "Accept": ACCEPT}, "HEAD")
    return status == 200


def check(name, ok, detail="", blocking=True):
    return {"name": name, "ok": bool(ok), "detail": detail, "blocking": blocking}


def compare_metrics(new, old):
    """what the boot test measured on the candidate that is clearly worse than on the previous release"""
    problems = []

    def get(d, *keys):
        for k in keys:
            d = d.get(k) if isinstance(d, dict) else None
        return d

    def worse(label, a, b, limit):
        if isinstance(a, (int, float)) and isinstance(b, (int, float)) and b > 0 and a > b * (1 + limit):
            problems.append(f"{label}: {a:g} against {b:g} ({(a / b - 1) * 100:.0f}% more)")

    worse("login screen after (s)", get(new, "boot", "greeter_visible_s"), get(old, "boot", "greeter_visible_s"), 0.30)
    worse("memory used when idle (MB)", get(new, "memory", "idle_used_mb"), get(old, "memory", "idle_used_mb"), 0.20)
    worse("/usr (KB)", get(new, "disk", "usr_kb"), get(old, "disk", "usr_kb"), 0.08)
    a, b = get(new, "packages", "rpm_count"), get(old, "packages", "rpm_count")
    if isinstance(a, int) and isinstance(b, int) and b and abs(a - b) > b * 0.08:
        problems.append(f"packages: {a} against {b}")
    for label, keys in (("units that failed", ("units", "failed_count")), ("enforced SELinux denials", ("selinux", "enforced_denials"))):
        if (get(new, *keys) or 0) > 0:
            problems.append(f"{label}: {get(new, *keys)}")
    if get(new, "journal", "unexpected_errors"):
        problems.append(f"errors in the journal that nobody expects: {len(get(new, 'journal', 'unexpected_errors'))}")
    if get(new, "verdict"):
        problems.append("the boot test's own verdict is not empty: " + "; ".join(get(new, "verdict"))[:200])
    return problems


def asset_json(rel, name):
    for a in rel.get("assets", []):
        if a["name"] == name:
            status, _, raw = http(a["browser_download_url"], {"User-Agent": "quarkos-release-engineer"})
            return raw if status == 200 else None
    return None


def candidate_checks(rel, previous, stable, tokens):
    """the checks on one candidate (a pre-release page); the blocking ones decide whether it is ready"""
    version = rel["tag_name"]
    repo, installer = REPO.lower(), REPO.lower() + "-installer"
    checks = [check("the page is a pre-release", rel.get("prerelease") and not rel.get("draft"),
                    "a release already, or never a candidate" if not rel.get("prerelease") else "")]
    hours = age_hours(rel["published_at"])
    checks.append(check(f"{MIN_HOURS} hours in testing", hours >= MIN_HOURS, f"{hours:.0f} of {MIN_HOURS} hours"))
    # the pipeline run of the tag
    status, runs = gh(f"actions/runs?event=push&branch={version}&per_page=1")
    run = ((runs or {}).get("workflow_runs") or [None])[0]
    if run:
        status, jobs = gh(f"actions/runs/{run['id']}/jobs?per_page=100")
        results = {j["name"]: j.get("conclusion") for j in (jobs or {}).get("jobs", [])}
        bad = [f"{n}={results.get(n)}" for n in REQUIRED_JOBS if results.get(n) != "success"]
        checks.append(check("the pipeline run of the tag passed its gate, candidate, installer and soak", not bad,
                            ", ".join(bad) or f"run {run['id']}"))
    else:
        checks.append(check("the pipeline run of the tag passed its gate, candidate, installer and soak", False, "no run found for the tag"))
    # the images
    sysimg, sysint = image(repo, version, tokens["system"]), image(repo, "testing", tokens["system"])
    insimg, insint = image(installer, version, tokens["installer"]), image(installer, "testing", tokens["installer"])
    same = bool(sysimg and sysint and sysimg["digest"] == sysint["digest"])
    checks.append(check("the system image on the version is the one on testing", same,
                        (sysimg or {}).get("digest", "no image") if same else f"version {(sysimg or {}).get('digest')}, testing {(sysint or {}).get('digest')}"))
    same_i = bool(insimg and insint and insimg["digest"] == insint["digest"])
    checks.append(check("the installer image on the version is the one on testing", same_i,
                        (insimg or {}).get("digest", "no image") if same_i else f"version {(insimg or {}).get('digest')}, testing {(insint or {}).get('digest')}"))
    sigs = bool(sysimg and insimg and signature_exists(repo, sysimg["digest"], tokens["system"])
                and signature_exists(installer, insimg["digest"], tokens["installer"]))
    checks.append(check("both images carry a signature (the promotion verifies it with the key)", sigs, ""))
    checks.append(check("stable is not this image already", not (stable and sysimg and stable["digest"] == sysimg["digest"]),
                        (stable or {}).get("digest", "")))
    # the report and the numbers
    report = asset_json(rel, "release-report.md")
    head = (report or b"")[:600].decode("utf-8", "replace")
    checks.append(check("the release report says READY", "## READY" in head, head.splitlines()[2] if len(head.splitlines()) > 2 else "no report"))
    new = asset_json(rel, "vmtest-metrics.json")
    old = asset_json(previous, "vmtest-metrics.json") if previous else None
    try:
        problems = compare_metrics(json.loads(new), json.loads(old)) if new and old else (
            compare_metrics(json.loads(new), {}) if new else ["the boot test's numbers are not on the page"])
    except ValueError:
        problems = ["the boot test's numbers cannot be read"]
    checks.append(check("the boot test's numbers are not clearly worse than the previous release's", not problems,
                        "; ".join(problems) or ("compared with " + previous["tag_name"] if old else "no earlier release has numbers to compare with")))
    # a promotion that is already on its way
    status, promos = gh("actions/workflows/promote.yml/runs?per_page=10")
    flying = [r for r in (promos or {}).get("workflow_runs", []) if r.get("status") in IN_FLIGHT]
    checks.append(check("no promotion is on its way", not flying, ", ".join(str(r["id"]) for r in flying)))
    # for the owner to read, not blocking
    status, cmp = gh(f"compare/{version}...main")
    if cmp and "ahead_by" in cmp:
        touched = sorted({f["filename"].split("/")[0] for f in cmp.get("files", []) if f["filename"].startswith(SOURCE_DIRS)})
        checks.append(check("main has moved on since the candidate", True,
                            f"{cmp['ahead_by']} commit(s) ahead; touching: {', '.join(touched) or 'nothing of the image or the pipeline'}", blocking=False))
    return checks


def blockers(checks):
    return [c for c in checks if c["blocking"] and not c["ok"]]


def site():
    out = {"host": "quarkos.org"}
    status, _, _ = http("https://quarkos.org/", method="HEAD", timeout=20)
    out["status"] = status
    try:
        with socket.create_connection(("quarkos.org", 443), timeout=15) as sock:
            with ssl.create_default_context().wrap_socket(sock, server_hostname="quarkos.org") as tls:
                cert = tls.getpeercert()
        end = datetime.datetime.strptime(cert["notAfter"], "%b %d %H:%M:%S %Y %Z").replace(tzinfo=datetime.timezone.utc)
        out["cert_not_after"] = end.isoformat()
        out["cert_days_left"] = (end - now()).days
    except Exception as e:  # the certificate that does not verify is the finding
        out["cert_error"] = str(e)[:100]
    return out


def facts():
    errors = []
    out = {"now": now().isoformat(timespec="seconds"), "repo": REPO, "token": bool(TOKEN), "errors": errors}

    status, runs = gh("actions/runs?branch=main&event=push&per_page=10")
    out["main_runs"] = [{"id": r["id"], "workflow": r.get("name"), "sha": r["head_sha"][:7], "status": r["status"],
                         "conclusion": r.get("conclusion"), "url": r["html_url"],
                         "age_hours": round(age_hours(r["created_at"]), 1)} for r in (runs or {}).get("workflow_runs", [])]
    if runs is None:
        errors.append(f"the runs of main could not be read (status {status})")

    out["workflows"] = {}
    for name, limit in WATCHES.items():
        status, w = gh(f"actions/workflows/{name}.yml/runs?per_page=1")
        r = ((w or {}).get("workflow_runs") or [None])[0]
        if not r:
            out["workflows"][name] = {"last": None, "stale": limit is not None}
            continue
        hours = age_hours(r["created_at"])
        out["workflows"][name] = {"conclusion": r.get("conclusion"), "status": r["status"], "age_hours": round(hours, 1),
                                  "stale": bool(limit and hours > limit), "url": r["html_url"]}

    status, prs = gh("pulls?state=open&per_page=30")
    out["pull_requests"] = [{"number": p["number"], "title": p["title"][:90], "age_days": round(age_hours(p["created_at"]) / 24, 1),
                             "draft": p.get("draft", False)} for p in (prs or [])]
    status, issues = gh("issues?state=open&per_page=30")
    out["issues"] = [{"number": i["number"], "title": i["title"][:90], "age_days": round(age_hours(i["created_at"]) / 24, 1)}
                     for i in (issues or []) if "pull_request" not in i]

    out["alerts"] = {}
    status, cs = gh("code-scanning/alerts?state=open&per_page=100")
    if status == 200 and isinstance(cs, list):
        levels = {}
        for a in cs:
            lvl = a.get("rule", {}).get("security_severity_level") or "none"
            levels[lvl] = levels.get(lvl, 0) + 1
        out["alerts"]["code_scanning_open"] = {"total": len(cs), "by_level": levels}
    else:
        out["alerts"]["code_scanning_open"] = f"not readable (status {status})"
    status, dep = gh("dependabot/alerts?state=open&per_page=100")
    out["alerts"]["dependabot_open"] = len(dep) if status == 200 and isinstance(dep, list) else f"not readable (status {status})"
    status, var = gh("actions/variables/CHANNELS")
    out["channels_variable"] = (var or {}).get("value") if status == 200 else f"not readable (status {status})"

    repo, installer = REPO.lower(), REPO.lower() + "-installer"
    tokens = {"system": registry_token(repo), "installer": registry_token(installer)}
    out["channels"] = {"system": {t: image(repo, t, tokens["system"]) for t in ("stable", "testing")},
                       "installer": {t: image(installer, t, tokens["installer"]) for t in ("stable", "testing")}}

    status, rels = gh("releases?per_page=20")
    rels = [r for r in (rels or []) if not r.get("draft")]
    full = [r for r in rels if not r.get("prerelease")]
    candidates = sorted([r for r in rels if r.get("prerelease")], key=lambda r: r["published_at"], reverse=True)[:2]
    previous = full[0] if full else None
    out["latest_release"] = previous["tag_name"] if previous else None
    out["candidates"] = []
    for rel in candidates:
        checks = candidate_checks(rel, previous, out["channels"]["system"]["stable"], tokens)
        out["candidates"].append({"version": rel["tag_name"], "published_at": rel["published_at"],
                                  "age_hours": round(age_hours(rel["published_at"]), 1), "ready": not blockers(checks), "checks": checks})
    ready = [c for c in out["candidates"] if c["ready"]]
    out["ready_to_promote"] = ready[0]["version"] if ready else None
    out["site"] = site()
    return out


def promote(version):
    """start promote.yml for a candidate that is ready: (exit status, what to say)"""
    if not VERSION.match(version or ""):
        return 2, {"started": False, "why": f"'{version}' is not the tag of a candidate (YYYYMMDD.N)"}
    if not TOKEN:
        return 2, {"started": False, "why": "there is no GH_TOKEN, so no workflow can be started"}
    f = facts()
    cand = next((c for c in f["candidates"] if c["version"] == version), None)
    if cand is None:
        return 3, {"started": False, "why": f"{version} is not one of the two newest candidates"}
    bad = blockers(cand["checks"])
    if bad:
        return 3, {"started": False, "why": "not ready", "blocking": [f"{c['name']}: {c['detail']}" for c in bad]}
    # skip_wait is always false here: the two days are never skipped by this program
    status, _ = gh("actions/workflows/promote.yml/dispatches", "POST",
                   {"ref": "main", "inputs": {"version": version, "skip_wait": "false", "reason": ""}})
    if status != 204:
        return 4, {"started": False, "why": f"GitHub refused to start the promotion (status {status})"}
    for _ in range(6):
        time.sleep(10)
        status, promos = gh("actions/workflows/promote.yml/runs?per_page=5")
        for r in (promos or {}).get("workflow_runs", []):
            if age_hours(r["created_at"]) < 0.1 and r.get("event") == "workflow_dispatch":
                return 0, {"started": True, "version": version, "run": r["html_url"], "status": r["status"],
                           "next": "the promotion waits for the owner to approve the environment release"}
    return 0, {"started": True, "version": version, "run": None, "note": "dispatched; the run did not show yet"}


def main(argv):
    if len(argv) >= 2 and argv[1] == "facts":
        print(json.dumps(facts(), indent=1))
        return 0
    if len(argv) == 3 and argv[1] == "promote":
        code, what = promote(argv[2])
        print(json.dumps(what, indent=1))
        return code
    print(__doc__.split("Environment:")[0].strip(), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
