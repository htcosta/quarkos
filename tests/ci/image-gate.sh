#!/bin/bash
# Known vulnerabilities in a built image (grype). A critical one that has a fix fails, except the findings listed in .grype.yaml.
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
echo "image-gate: ok"
