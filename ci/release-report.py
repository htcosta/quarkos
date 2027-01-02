"""The page to read before approving a release: one place for the verdict, what is being approved,
what changed, and the numbers of the tests, instead of twelve job summaries.

    release-report.py OUT.md

It runs after every job that has to succeed (also when one failed: the page then says why it is
not ready) and before the release job, which waits for an approval. Everything comes from the
environment of the run, the GitHub API, the git history, and the artifacts of the earlier jobs
in the folders vmtest-out, vmsoak-out and ci-out-scan. A section that cannot be made says so and
the page still comes out: a broken report must never be what stops a release, or hides why.

Environment: NEEDS (the `needs` context as JSON), EVENT, REF, SHA, IMAGE (the changes job's
answer), DIGEST and VERSION (the build job's outputs), GITHUB_TOKEN, GITHUB_REPOSITORY,
GITHUB_RUN_ID, GITHUB_SERVER_URL."""
import collections
import json
import os
import subprocess
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gate  # noqa: E402

GATE_JOBS = ("lint", "secrets", "sast", "deps", "test-go", "test-scripts", "docs", "tools", "build", "scan", "audit",
             "vmtest", "vmaddons", "vminstall", "vmupdate", "vmsoak")
AREAS = (("system_files/", "the image's files"), ("installer/", "the installer"), ("control/", "quarkos control"),
         ("ci/", "the pipeline"), (".github/", "the pipeline"), ("tests/", "tests"), ("docs/", "the documentation"),
         ("design/", "the design"), ("build_files/", "the image build"), ("Containerfile", "the image build"))
COMMITS_SHOWN = 40


def duration(job):
    """'3m 09s' from the two timestamps of a job of the API, or '' when it did not run"""
    from datetime import datetime
    try:
        a = datetime.fromisoformat(job["started_at"].replace("Z", "+00:00"))
        b = datetime.fromisoformat(job["completed_at"].replace("Z", "+00:00"))
    except (KeyError, TypeError, ValueError, AttributeError):
        return ""
    s = int((b - a).total_seconds())
    return f"{s // 3600}h {s % 3600 // 60:02d}m" if s >= 3600 else f"{s // 60}m {s % 60:02d}s"


def gates_table(jobs):
    """a row for every job of the run that is one of the gates, the matrix cases each on their own"""
    rows = ["| job | result | time |", "|---|---|---|"]
    for j in sorted(jobs, key=lambda j: j.get("started_at") or ""):
        if j["name"].split(" ")[0] in GATE_JOBS:
            rows.append(f"| {j['name']} | {j.get('conclusion') or j.get('status')} | {duration(j)} |")
    return "\n".join(rows)


def areas_of(files):
    """how many of the changed files are in which part of the repository"""
    count = collections.Counter()
    for f in files:
        count[next((name for prefix, name in AREAS if f.startswith(prefix)), "other")] += 1
    return ", ".join(f"{name} {n}" for name, n in count.most_common())


def scan_counts(report):
    """(by severity, with a fix) of the findings in grype's JSON"""
    matches = report.get("matches", [])
    sev = collections.Counter(m["vulnerability"]["severity"] for m in matches)
    fixed = sum(1 for m in matches if m["vulnerability"].get("fix", {}).get("state") == "fixed")
    return dict(sev), fixed


def severities(sev):
    """'Critical 0, High 17, Medium 13, Low 2': the ones that stop a release are always named"""
    names = ["Critical", "High", "Medium", "Low"] + sorted(k for k in sev if k not in ("Critical", "High", "Medium", "Low"))
    return ", ".join(f"{k} {sev.get(k, 0)}" for k in names)


def delta(now, before, unit="", better="lower"):
    """'12.3 s (was 11.0, +1.3)': the number, the earlier one and the change; nothing earlier, nothing said"""
    if now is None:
        return "not measured"
    now = round(now, 1)
    if before is None:
        return f"{now:g}{unit}"
    before = round(before, 1)
    d = now - before
    mark = "" if d == 0 else (" worse" if (d > 0) == (better == "lower") else " better")
    return f"{now:g}{unit} (was {before:g}, {d:+.1f}{mark})"


def machine_rows(m, base):
    """the table of the machine: what the boot test measured, with the earlier release beside it"""
    g = lambda d, *keys: _dig(d, keys)
    rows = [("login screen after (s)", g(m, "boot", "greeter_visible_s"), g(base, "boot", "greeter_visible_s"), "lower"),
            ("a shell on the console after (s)", g(m, "boot", "shell_ready_s"), g(base, "boot", "shell_ready_s"), "lower"),
            ("memory used when idle (MB)", g(m, "memory", "idle_used_mb"), g(base, "memory", "idle_used_mb"), "lower"),
            ("packages", g(m, "packages", "rpm_count"), g(base, "packages", "rpm_count"), "lower"),
            ("/usr (MB)", _mb(g(m, "disk", "usr_kb")), _mb(g(base, "disk", "usr_kb")), "lower"),
            ("listening ports", g(m, "ports", "listening"), g(base, "ports", "listening"), "lower"),
            ("setuid files", g(m, "suid", "count"), g(base, "suid", "count"), "lower"),
            ("SELinux denials, enforced", g(m, "selinux", "enforced_denials"), g(base, "selinux", "enforced_denials"), "lower"),
            ("units that failed", g(m, "units", "failed_count"), g(base, "units", "failed_count"), "lower"),
            ("errors in the journal that nobody expects", len(g(m, "journal", "unexpected_errors") or []),
             len(g(base, "journal", "unexpected_errors") or []) if base else None, "lower")]
    out = ["| what | now |", "|---|---|"]
    for name, now, before, better in rows:
        out.append(f"| {name} | {delta(now, before, '', better)} |")
    return "\n".join(out)


def _dig(d, keys):
    for k in keys:
        d = d.get(k) if isinstance(d, dict) else None
    return d


def _mb(kb):
    return None if kb is None else round(kb / 1024, 1)


def soak_lines(soak):
    if not soak:
        return ["No soak in this run (it runs on a release tag, on Mondays and by hand)."]
    f, l = soak.get("first") or {}, soak.get("last") or {}
    mb = lambda kb: "?" if kb is None else f"{kb / 1024:.0f}"
    lines = [f"**{soak.get('minutes', '?')} of {soak.get('wanted_minutes', '?')} minutes**, {soak.get('samples', 0)} samples, "
             f"{sum((soak.get('actions') or {}).values())} actions, {soak.get('locks', 0)} locks and unlocks.", "",
             f"Memory available at the start, end and lowest: {mb(f.get('mem_avail_kb'))} / {mb(l.get('mem_avail_kb'))} / "
             f"{mb(soak.get('mem_avail_min_kb'))} MB. niri memory at the start and end: {mb(f.get('rss_niri_kb'))} / "
             f"{mb(l.get('rss_niri_kb'))} MB. Errors in the journal: {f.get('journal_errors', '?')} / {l.get('journal_errors', '?')}."]
    for what, key in (("Stopped it", "failures"), ("To look at", "notes")):
        if soak.get(key):
            lines += ["", f"**{what}:**"] + [f"- {x}" for x in soak[key]]
    return lines


def addons_line(runs):
    """what the last Friday test of the add-ons said, and how old it is"""
    if not runs:
        return "No run of the add-ons test found."
    r = runs[0]
    return f"The last test of the add-ons (`addons-watch`) {r.get('conclusion') or r.get('status')} on {str(r.get('created_at'))[:10]}: {r.get('html_url', '')}"


def outcome(version, tag, channels):
    """what the run does at its end, in words: a release that waits for the approval, a candidate, or nothing"""
    if not tag:
        return "nothing: this run does not release"
    if channels:
        return (f"a candidate, with no approval: the image is signed with the testing key, `{version}` and `testing` are set on it "
                "(never `stable`), and a pre-release page is made; it becomes the release when it is promoted")
    return f"after the approval, the image is signed with the quarkos key, `{version}` and `stable` are set on it, and the release page is published"


def render(c):
    """the page, from a dict of what was collected; each value may be None when it could not be"""
    ok, lines = c["verdict"]
    out = [f"# Release report: {c['title']}", "",
           ("## READY: every job that had to succeed did." if ok else "## NOT READY: a job that had to succeed did not."), ""]
    if not ok:
        out += ["```", *[ln for ln in lines if ln.startswith("FAIL")], "```", ""]
    out += ["## What you approve", "", "| | |", "|---|---|"] + [f"| {k} | {v} |" for k, v in c["approve"]] + [""]
    out += ["## Changes since the previous release", "", c["changes"], ""]
    out += ["## The jobs", "", c["gates"] or "unavailable", ""]
    out += ["## The image", "", c["image"], ""]
    out += ["## The machine (boot test)", "", c["machine"], ""]
    for note in c.get("machine_notes") or []:
        out.append(f"- to read: {note}")
    out += ["", "## The soak", "", *c["soak"], "", "## The add-ons", "", c["addons"], "", "## Where everything is", "", *c["links"], ""]
    return "\n".join(out)


# Collecting. A failing source is caught by `attempt`, so the page comes out without that part.
def api(path, token, repo):
    req = urllib.request.Request(f"https://api.github.com/repos/{repo}/{path}", headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "User-Agent": "quarkos-release-report"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def read_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def registry_digest(repo, tag):
    name = repo.lower()
    try:
        with urllib.request.urlopen(f"https://ghcr.io/token?scope=repository:{name}:pull", timeout=20) as r:
            token = json.load(r)["token"]
        req = urllib.request.Request(f"https://ghcr.io/v2/{name}/manifests/{tag}", method="HEAD", headers={
            "Authorization": f"Bearer {token}", "Accept": "application/vnd.oci.image.index.v1+json, "
            "application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.headers.get("Docker-Content-Digest")
    except Exception:
        return None


def attempt(what, fn, default=None):
    try:
        return fn()
    except Exception as e:  # a section that cannot be made is said so; the page still comes out
        print(f"release report: {what} unavailable: {e}", file=sys.stderr)
        return default


def previous_tag(current):
    tags = git("tag", "--list", "[0-9]*.[0-9]*", "--sort=-v:refname").split()
    return next((t for t in tags if t != current), None)


def changes_text(prev):
    if not prev:
        return "There is no earlier release: everything is new."
    log = git("log", "--format=%h %s", f"{prev}..HEAD").splitlines()
    files = git("diff", "--name-only", f"{prev}..HEAD").splitlines()
    text = f"{len(log)} commit(s) and {len(files)} file(s) since `{prev}`: {areas_of(files) or 'nothing'}.\n\n"
    text += "\n".join(f"- {ln}" for ln in log[:COMMITS_SHOWN])
    return text + (f"\n- ... and {len(log) - COMMITS_SHOWN} more" if len(log) > COMMITS_SHOWN else "")


def baseline(repo, token):
    """the metrics of the boot test that the previous release attached to its page, or None"""
    rel = api("releases/latest", token, repo)
    for a in rel.get("assets", []):
        if a["name"] == "vmtest-metrics.json":
            req = urllib.request.Request(a["browser_download_url"], headers={"User-Agent": "quarkos-release-report"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
    return None


def main(argv):
    e = os.environ.get
    repo, token, run = e("GITHUB_REPOSITORY", ""), e("GITHUB_TOKEN", ""), e("GITHUB_RUN_ID", "")
    event, ref, image = e("EVENT", ""), e("REF", ""), e("IMAGE", "true")
    server = e("GITHUB_SERVER_URL", "https://github.com")
    needs = json.loads(e("NEEDS") or "{}")
    results = {n: (v or {}).get("result", "missing") for n, v in needs.items()}
    verdict = gate.judge(results, event, ref, image)
    tag = ref.removeprefix("refs/tags/") if ref.startswith("refs/tags/") else None
    prev = attempt("previous release", lambda: previous_tag(tag))
    jobs = attempt("jobs", lambda: api(f"actions/runs/{run}/jobs?per_page=100", token, repo)["jobs"], [])
    vm = read_json("vmtest-out/metrics.json") or {}
    base = attempt("baseline", lambda: baseline(repo, token))
    soak = None
    for root, _, names in os.walk("vmsoak-out"):
        if "metrics.json" in names:
            soak = (read_json(os.path.join(root, "metrics.json")) or {}).get("soak") or soak
    scan = read_json("ci-out-scan/grype.json")
    sev, fixed = scan_counts(scan) if scan else ({}, 0)
    stable = attempt("stable digest", lambda: registry_digest(repo, "stable"))
    addons = attempt("addons", lambda: api("actions/workflows/addons-watch.yml/runs?branch=main&per_page=1", token, repo)["workflow_runs"], [])
    run_url = f"{server}/{repo}/actions/runs/{run}"
    version = e("VERSION") or tag or "(not a release)"
    c = {"title": f"quarkos {version}" + ("" if tag else f" (a run of {event}, not a release)"),
         "verdict": verdict,
         "approve": [("version", f"`{version}`" + ((" (a candidate tag)" if e("CHANNELS") == "true" else " (a release tag)") if tag else "")), ("commit", f"`{e('SHA', '')[:12]}`"),
                     ("image", f"`{e('DIGEST') or 'unknown'}`"), ("`stable` points to now", f"`{stable or 'unknown'}`"),
                     ("what this run does at its end", outcome(version, tag, e("CHANNELS") == "true")),
                     ("previous release", f"`{prev}`" if prev else "none")],
         "changes": attempt("changes", lambda: changes_text(prev), "unavailable"),
         "gates": gates_table(jobs) if jobs else None,
         "image": (f"{sum(sev.values())} findings by grype after the accepted ones ({severities(sev)}); "
                   f"{fixed} have a fix. The gate stops on a Critical with a fix, and on a High with a fix in a Fedora package.")
         if scan else "the scan's report was not found",
         "machine": machine_rows(vm, base) if vm else "the boot test's metrics were not found",
         "machine_notes": vm.get("notes") if vm else None,
         "soak": soak_lines(soak),
         "addons": addons_line(addons or []),
         "links": [f"- this run: {run_url}", f"- the artifacts of the tests (screenshots, serial logs, metrics): {run_url}#artifacts",
                   "- how to read it: https://quarkos.org/build/testing/"]}
    if not base:
        c["machine"] += "\n\nNo earlier release has attached its numbers yet, so nothing is compared."
    text = render(c)
    # the path of the page is given by the release-report job itself
    with open(argv[1], "w", encoding="utf-8") as fh:  # nosemgrep: python-path-traversal
        fh.write(text)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
