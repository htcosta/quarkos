#!/bin/bash
# Static analysis on this machine (the tools come from mise: xgrep, hadolint): xgrep (a Semgrep-compatible scanner, its built-in rules, no account, no upload)
# over the tracked files, failing on a CRITICAL or ERROR finding, and hadolint on the Containerfile. Lower findings are counted; `xgrep scan --no-dep-scan .` lists
# them. A false positive gets an inline `# nosemgrep: <rule> (why)` comment where it is.
set -eu
cd "$(dirname "$0")/../.."
echo "==> xgrep (the code; the dependencies are osv-scanner's job, verify:deps)"
xgrep scan --no-dep-scan --no-telemetry --quiet --json -o /tmp/xgrep.json . > /dev/null || true
python3 - <<'PY'
import collections, json, sys
d = json.load(open("/tmp/xgrep.json"))
res = [r for r in (d.get("results") or []) if not r.get("extra", {}).get("is_ignored")]  # a finding with an inline nosemgrep comment is marked is_ignored
sev = lambda r: r.get("extra", {}).get("severity") or r.get("severity")
print("findings by severity:", dict(collections.Counter(sev(r) for r in res)))
bad = [r for r in res if sev(r) in ("CRITICAL", "ERROR", "HIGH")]
for r in bad:
    print("  %s %s:%s %s" % (sev(r), r.get("path"), r.get("start", {}).get("line"), r.get("check_id")))
sys.exit(1 if bad else 0)
PY
echo "==> hadolint (the Containerfile)"
hadolint --failure-threshold error Containerfile
echo "code-scan: ok"
