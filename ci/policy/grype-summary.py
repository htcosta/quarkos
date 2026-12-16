"""What grype found, in a few lines (grype.json is grype's own report)."""
import collections
import json
import sys

ms = json.load(open(sys.argv[1]))["matches"]
fixed = lambda m: m["vulnerability"].get("fix", {}).get("state") == "fixed"
print("findings after ci/policy/grype.yaml: %d (the Security tab shows all of them; the gates look at the ones that have a fix)" % len(ms))
print("  by severity:", dict(sorted(collections.Counter(m["vulnerability"]["severity"] for m in ms).items())))
print("  with a fix / without:", sum(fixed(m) for m in ms), "/", sum(not fixed(m) for m in ms))
print("  by kind:", dict(collections.Counter(m["artifact"]["type"] for m in ms)), "(linux-kernel = NVD version-range matches of old CVEs with no fix data)")
