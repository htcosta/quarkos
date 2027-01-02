"""Does a published advisory name a release that a candidate was built with?

    advisories.py --lock FILE [--manifests DIR] [--accepted FILE]

FILE is build_files/tools.lock.toml of the candidate's commit. For each locked program whose
description has `osv`, two lists are asked: OSV (which has GitHub's reviewed advisories) for that
version, and the advisories that the project published on GitHub. A finding fails, unless
ci/policy/advisories-accepted.toml names it with a reason. A list that cannot be read fails too:
"nothing found" has to mean that it was looked at.
"""
import argparse
import json
import os
import re
import sys
import tomllib
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OSV = "https://api.osv.dev/v1/query"


def fetch(url, body=None):
    headers = {"User-Agent": "quarkos-build", "Accept": "application/json"}
    if url.startswith("https://api.github.com/") and os.environ.get("GH_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]
    request = urllib.request.Request(url, data=json.dumps(body).encode() if body else None, headers=headers)
    # the token goes to api.github.com and nowhere else: the condition above checks the address
    with urllib.request.urlopen(request, timeout=60) as answer:  # nosemgrep: python-sensitive-data-exfiltration
        return json.load(answer)


def numbers(version):
    return [int(n) for n in re.findall(r"\d+", version)]


def in_range(version, text):
    """is VERSION in a range as GitHub writes it (">= 1.0, < 1.2.3")? A range that cannot be read
    counts as yes: a person has to look."""
    if not text or not text.strip():
        return True
    have = numbers(version)
    for part in text.split(","):
        # the spaces belong to the operator: two optional runs of them in a row backtrack
        match = re.fullmatch(r"(?:(<=|>=|<|>|=)\s*)?v?(\d+(?:\.\d+)*)", part.strip())
        if not match:
            return True
        want = numbers(match.group(2))
        width = max(len(have), len(want))
        a, b = have + [0] * (width - len(have)), want + [0] * (width - len(want))
        if not {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b, "=": a == b, None: a == b}[match.group(1)]:
            return False
    return True


def advisories_of(repo, ecosystem, package, version, get):
    """{id: summary}"""
    found = {}
    answer = get(OSV, {"package": {"ecosystem": ecosystem, "name": package}, "version": version})
    for item in answer.get("vulns", []):
        if not item.get("withdrawn"):
            found[item["id"]] = item.get("summary", "")
    for item in get(f"https://api.github.com/repos/{repo}/security-advisories?state=published&per_page=100"):
        if item.get("withdrawn_at"):
            continue
        ranges = [v.get("vulnerable_version_range") for v in item.get("vulnerabilities") or []]
        if not ranges or any(in_range(version, r) for r in ranges):
            found[item["ghsa_id"]] = item.get("summary", "")
    return found


def main(argv, get=fetch):
    parser = argparse.ArgumentParser()
    parser.add_argument("--lock", required=True)
    parser.add_argument("--manifests", default=os.path.join(ROOT, "build_files", "tools"))
    parser.add_argument("--accepted", default=os.path.join(ROOT, "ci", "policy", "advisories-accepted.toml"))
    args = parser.parse_args(argv[1:])
    with open(args.lock, "rb") as fh:  # nosemgrep: python-path-traversal
        lock = tomllib.load(fh)
    with open(args.accepted, "rb") as fh:  # nosemgrep: python-path-traversal
        accepted = tomllib.load(fh).get("accepted", {})
    failed = 0
    # the folder is this repository's, or the argument of a test
    for name in sorted(os.listdir(args.manifests)):  # nosemgrep: python-path-traversal
        if not name.endswith(".toml"):
            continue
        # the folder is this repository's, or the argument of a test
        with open(os.path.join(args.manifests, name), "rb") as fh:  # nosemgrep: python-path-traversal
            tool = tomllib.load(fh)
        if "osv" not in tool:
            continue
        entry = lock.get(tool["name"])
        if not entry:
            print(f"{tool['name']}: not locked in this candidate, so not checked")
            continue
        version = entry["tag"].removeprefix("v")
        ecosystem, _, package = tool["osv"].partition(":")
        found = advisories_of(tool["repo"], ecosystem, package, version, get)
        for advisory, summary in sorted(found.items()):
            reason = str(accepted.get(advisory, "")).strip()
            summary = " ".join(summary.split())[:160]
            if reason:
                print(f"{tool['name']} {version}: {advisory} accepted: {reason}")
            else:
                failed += 1
                print(f"{tool['name']} {version}: {advisory} {summary}")
        if not found:
            print(f"{tool['name']} {version}: no advisory")
    if failed:
        print(f"{failed} advisories: take a newer release, or name each in ci/policy/advisories-accepted.toml with a reason")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
