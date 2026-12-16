#!/bin/bash
# Known vulnerabilities in a built image (grype). A critical one that has a fix fails, except the findings listed in .grype.yaml.
# What fails the gate: a Critical vulnerability with a fix anywhere in the image, and a High one with a fix in a Fedora (rpm) package. What does not: a vulnerability with
# no fix, and (until the tools move to upstream builds) the findings listed in .grype.yaml.
# usage: image-gate.sh IMAGE-REFERENCE   (registry:ghcr.io/..@sha256:..., oci-archive:file.tar, docker-archive:file.tar, ...)
# shellcheck source=lib.sh
. "$(dirname "$0")/lib.sh"
need bash git grype libstdc++
ref="${1:?usage: image-gate.sh IMAGE-REFERENCE}"
step "grype $ref"
# One scan, two reports: the SARIF goes to the repository's Security tab (every finding), the JSON is summarised below
grype "$ref" -o "sarif=${GRYPE_SARIF:-/tmp/grype.sarif}" -o "json=${GRYPE_JSON:-/tmp/grype.json}"
need python-3.14
python3 - "${GRYPE_JSON:-/tmp/grype.json}" <<'PY'
import collections, json, sys
ms = json.load(open(sys.argv[1]))["matches"]
fixed = lambda m: m["vulnerability"].get("fix", {}).get("state") == "fixed"
print("findings after .grype.yaml: %d (the Security tab shows all of them; the gate looks at the critical ones that have a fix)" % len(ms))
print("  by severity:", dict(sorted(collections.Counter(m["vulnerability"]["severity"] for m in ms).items())))
print("  with a fix / without:", sum(fixed(m) for m in ms), "/", sum(not fixed(m) for m in ms))
print("  by kind:", dict(collections.Counter(m["artifact"]["type"] for m in ms)), "(linux-kernel = NVD version-range matches of old CVEs with no fix data)")
PY
grype "$ref" --only-fixed -o table --fail-on critical
# The kernel exceptions in .grype.yaml are valid for a kernel that has the upstream fixes (the newest of them is in 6.7.12) and for blocked modules
for m in smc rose jfs; do
  grep -q "^install $m /bin/false" system_files/usr/lib/modprobe.d/quarkos-blacklist.conf \
    || { echo "the module $m is no longer blocked, and .grype.yaml accepts its kernel findings because it is: unblock it only after removing those lines"; exit 1; }
done
python3 - "${GRYPE_JSON:-/tmp/grype.json}" <<'PY'
import json, re, sys
vs = {m["artifact"]["version"] for m in json.load(open(sys.argv[1]))["matches"] if m["artifact"]["type"] == "linux-kernel"}
for v in vs:
    n = tuple(int(x) for x in re.match(r"(\d+)\.(\d+)(?:\.(\d+))?", v).groups(default="0"))
    if n < (6, 7, 12):
        print("kernel %s is older than 6.7.12: the kernel exceptions in .grype.yaml do not hold" % v)
        sys.exit(1)
print("kernel", ", ".join(sorted(vs)) or "(no kernel finding left to check)", ": newer than every fix the exceptions rely on (6.7.12)")
PY
# A High (or Critical) vulnerability that has a fix, in a Fedora package: the fix is a newer package, which the next build brings in, so it is not accepted
python3 - "${GRYPE_JSON:-/tmp/grype.json}" <<'PY'
import json, sys
bad = [m for m in json.load(open(sys.argv[1]))["matches"]
       if m["artifact"]["type"] == "rpm" and m["vulnerability"]["severity"] in ("High", "Critical")
       and m["vulnerability"].get("fix", {}).get("state") == "fixed"]
for m in bad:
    print("  %s %s in %s %s, fixed in %s" % (m["vulnerability"]["severity"], m["vulnerability"]["id"], m["artifact"]["name"], m["artifact"]["version"], ", ".join(m["vulnerability"]["fix"].get("versions") or ["?"])))
if bad:
    print("%d High or Critical vulnerabilities in Fedora packages have a fix: rebuild with the updated packages (or list a false positive in .grype.yaml with the reason)" % len(bad))
    sys.exit(1)
print("no High or Critical vulnerability with a fix in a Fedora package")
PY
echo "image-gate: ok"
