"""Accepted Go findings of ci/policy/grype.yaml against what govulncheck finds in the binaries.
usage: grype-evidence.py ci/policy/grype.yaml TOOLS-ROOT
A line of grype.yaml that accepts a Go finding in a program of the image says, in its comment, that the vulnerable code is not
called. TOOLS-ROOT is the tree that the tools stage made (tools-out/): the programs that come from their developers are the very
files that are in the image. For every rule whose location is such a program, govulncheck runs on it in binary mode, and a rule
fails when govulncheck finds a call of the vulnerable function in the program, whether the rule names the advisory as GO-, GHSA-
or CVE-. govulncheck in binary mode sometimes names a function that is not in the program (a wildcard for a whole package, a
method name that matches nothing), so a call counts only when that function's name really occurs in the binary too. A call that
was looked at and judged harmless is accepted when the line says so: `# reviewed: why` after the advisory.
Rules for programs that are not in TOOLS-ROOT (Fedora's and the vendors' packages) are not checked, and the report says which.
"""
import json
import os
import re
import subprocess
import sys


def parse_rules(path):
    """the rules of the file: {vulnerability, location, name, version, reviewed, line}; one flat list, written by hand"""
    rules, cur = [], None
    with open(path, encoding="utf-8") as fh:
        for n, raw in enumerate(fh, 1):
            marker = re.search(r"#\s*reviewed:\s*(\S.*?)\s*$", raw)
            line = re.sub(r"\s+#.*$", "", raw.rstrip("\n"))
            m = re.match(r"\s*- (?:vulnerability:\s*(\S+)|package:\s*$)", line)
            if m:
                cur = {"vulnerability": m.group(1) or "", "reviewed": marker.group(1) if marker else None, "line": n}
                rules.append(cur)
                continue
            m = re.match(r"\s+(location|name|version|type):\s*(\S+)", line)
            if m and cur is not None:
                cur[m.group(1)] = m.group(2)
    return rules


def run_govulncheck(binary):
    """{advisory id: {"aliases": set, "calls": [(package, function)]}} for what govulncheck reports in the binary"""
    r = subprocess.run(["govulncheck", "-mode=binary", "-format", "json", binary], capture_output=True, text=True, timeout=900, check=False)
    if r.returncode != 0:
        raise RuntimeError(f"govulncheck failed on {binary}: {r.stderr.strip()[-300:]}")
    return parse_govulncheck(r.stdout)


def parse_govulncheck(text):
    """govulncheck -format json is a stream of JSON objects: osv records (ids, aliases) and findings (with frames)"""
    dec, i, found = json.JSONDecoder(), 0, {}
    while i < len(text):
        while i < len(text) and text[i].isspace():
            i += 1
        if i >= len(text):
            break
        obj, i = dec.raw_decode(text, i)
        if "osv" in obj:
            entry = found.setdefault(obj["osv"]["id"], {"aliases": set(), "calls": []})
            entry["aliases"].update(obj["osv"].get("aliases") or [])
        elif "finding" in obj:
            entry = found.setdefault(obj["finding"]["osv"], {"aliases": set(), "calls": []})
            for frame in obj["finding"].get("trace") or []:
                if frame.get("function"):
                    entry["calls"].append((frame.get("package", ""), frame["function"]))
    return found


def in_binary(blob, package, function):
    """True when the program contains this function: its name is in the symbol names of the binary as package.func, package.(*T).func or package.T.func"""
    if not function or "*" in function and "/" in function:
        return False
    pattern = re.escape(package) + r"\.(?:\(\*[A-Za-z0-9_]+\)\.|[A-Za-z0-9_]+\.)?" + re.escape(function) + r"(?![A-Za-z0-9_])"
    return re.search(pattern.encode(), blob) is not None


def check(rules, root, govulncheck=None):
    """(failures, reviewed, checked, skipped): the rules that fail, the ones that pass with a reviewed marker, how many were checked, which programs were not there"""
    govulncheck = govulncheck or run_govulncheck
    failures, reviewed, checked, skipped, cache = [], [], 0, set(), {}
    for rule in rules:
        loc = rule.get("location", "")
        if not rule["vulnerability"] or not loc.startswith("/") or "*" in loc:
            continue
        binary = os.path.join(root, loc.lstrip("/"))
        if not os.path.isfile(binary):
            skipped.add(loc)
            continue
        if binary not in cache:
            with open(binary, "rb") as fh:
                blob = fh.read()
            cache[binary] = {osv: {"aliases": e["aliases"], "calls": [c for c in e["calls"] if in_binary(blob, *c)]} for osv, e in govulncheck(binary).items()}
        checked += 1
        for osv, entry in cache[binary].items():
            if rule["vulnerability"] == osv or rule["vulnerability"] in entry["aliases"]:
                if entry["calls"]:
                    (reviewed if rule["reviewed"] else failures).append((rule, osv, entry["calls"][0]))
    return failures, reviewed, checked, sorted(skipped)


def main(policy, root, govulncheck=None):
    failures, reviewed, checked, skipped = check(parse_rules(policy), root, govulncheck)
    print(f"{checked} accepted rules checked against govulncheck on the binaries in {root}")
    for rule, osv, (pkg, fn) in reviewed:
        print(f"  reviewed: {rule['vulnerability']} in {rule['location']} calls {pkg}.{fn}: {rule['reviewed']}")
    for rule, osv, (pkg, fn) in failures:
        print(f"  FAIL {policy}:{rule['line']}: {rule['vulnerability']} in {rule['location']} is accepted, but govulncheck sees a call of {pkg}.{fn} ({osv}). "
              "Remove the rule, or look at the call and mark the line `# reviewed: why it is harmless`.")
    if skipped:
        print("  not checked (not a program of the tools stage): " + ", ".join(skipped))
    return 1 if failures else 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1], sys.argv[2]))
