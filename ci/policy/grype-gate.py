"""The rules on top of grype's own --fail-on (which ci/stages/scan.sh also runs).
usage: grype-gate.py grype.json quarkos-blacklist.conf
  1. The kernel exceptions in ci/policy/grype.yaml hold for a kernel that has the upstream fixes (the newest of them is in 6.7.12) and for blocked modules.
  2. A High or Critical vulnerability that has a fix, in a Fedora (rpm) package, fails: the fix is a newer package, which the next build brings in.
"""
import json
import re
import sys

report, blacklist = sys.argv[1], sys.argv[2]
ms = json.load(open(report))["matches"]
failed = False

for m in ("smc", "rose", "jfs"):
    if not re.search(r"^install %s /bin/false" % m, open(blacklist).read(), re.M):
        print("the module %s is no longer blocked, and ci/policy/grype.yaml accepts its kernel findings because it is: unblock it only after removing those lines" % m)
        failed = True

versions = {m["artifact"]["version"] for m in ms if m["artifact"]["type"] == "linux-kernel"}
for v in versions:
    n = tuple(int(x) for x in re.match(r"(\d+)\.(\d+)(?:\.(\d+))?", v).groups(default="0"))
    if n < (6, 7, 12):
        print("kernel %s is older than 6.7.12: the kernel exceptions in ci/policy/grype.yaml do not hold" % v)
        failed = True
print("kernel", ", ".join(sorted(versions)) or "(no kernel finding left to check)", ": the exceptions rely on fixes up to 6.7.12")

bad = [m for m in ms if m["artifact"]["type"] == "rpm" and m["vulnerability"]["severity"] in ("High", "Critical") and m["vulnerability"].get("fix", {}).get("state") == "fixed"]
for m in bad:
    print("  %s %s in %s %s, fixed in %s" % (m["vulnerability"]["severity"], m["vulnerability"]["id"], m["artifact"]["name"], m["artifact"]["version"], ", ".join(m["vulnerability"]["fix"].get("versions") or ["?"])))
if bad:
    print("%d High or Critical vulnerabilities in Fedora packages have a fix: rebuild with the updated packages (or list a false positive in ci/policy/grype.yaml with the reason)" % len(bad))
    failed = True
else:
    print("no High or Critical vulnerability with a fix in a Fedora package")
sys.exit(1 if failed else 0)
