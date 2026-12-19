"""Lines of ci/policy/grype.yaml that no longer ignore anything.
usage: grype-stale.py grype.json ci/policy/grype.yaml
An accepted finding is a promise to look again when the fix arrives. When the package is updated (Fedora's, or a tool's next upstream release) the line stops
matching and is dead weight that hides the next real finding at the same place. grype's report lists, for every match it ignored, the rule that did it
(ignoredMatches[].appliedIgnoreRules): a rule of the file that is in none of them matched nothing in this image. This only reports; it never fails.
"""
import json
import re
import sys

report, policy = sys.argv[1], sys.argv[2]
used = set()
for m in json.load(open(report)).get("ignoredMatches") or []:
    for r in m.get("appliedIgnoreRules") or []:
        p = r.get("package") or {}
        used.add((r.get("vulnerability", ""), p.get("location", ""), p.get("name", ""), p.get("version", ""), p.get("type", "")))

# the file is one flat list of {vulnerability, package: {location, name, version, type}}, written by
# hand: no YAML library needed. A rule that starts with "package:" has no vulnerability (it ignores
# everything at a place, like /sysroot/**).
rules, cur = [], None
for line in open(policy):
    line = re.sub(r"\s+#.*$", "", line.rstrip("\n"))
    m = re.match(r"\s*- (?:vulnerability:\s*(\S+)|package:\s*$)", line)
    if m:
        cur = {"vulnerability": m.group(1) or ""}
        rules.append(cur)
        continue
    m = re.match(r"\s+(location|name|version|type):\s*(\S+)", line)
    if m and cur is not None:
        cur[m.group(1)] = m.group(2)

stale = [r for r in rules if (r["vulnerability"], r.get("location", ""), r.get("name", ""), r.get("version", ""), r.get("type", "")) not in used]
print("%d rules in %s, %d matched something in this image" % (len(rules), policy, len(rules) - len(stale)))
for r in stale:
    print("  no longer matches: %s %s" % (r["vulnerability"], " ".join(r[k] for k in ("location", "name", "version", "type") if k in r)))
if stale:
    print("delete these lines (the package was updated, or the finding is gone); if the package is still there, the line is wrong")
