#!/bin/bash
# The image: its SBOM (syft), its known vulnerabilities (grype, reading that SBOM, with
# ci/policy/grype.yaml), its licences (grant).
#   ci/run.sh scan IMAGE-REFERENCE     (registry:ghcr.io/..@sha256:..., oci-archive:file.tar,
#     docker-archive:file.tar, ...)
# What fails: a Critical vulnerability with a fix anywhere in the image, and a High one with a fix
# in a Fedora (rpm) package. What does not: a vulnerability with no fix, and the findings listed
# (with the reason) in ci/policy/grype.yaml.
# tools: syft grype github:anchore/grant jq
# apk: python-3.14
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
ref="${1:?usage: ci/run.sh scan IMAGE-REFERENCE}"
SBOM="$CI_OUT/image.syft.json"
export GRYPE_DB_CACHE_DIR="${GRYPE_DB_CACHE_DIR:-$HOME/.cache/grype}"

sbom() {
  syft "$ref" -o "syft-json=$SBOM" -o "cyclonedx-json=$CI_OUT/image.cdx.json" -q
  jq -r '"packages: \(.artifacts | length)  by type: \(.artifacts | group_by(.type) | map({(.[0].type): length}) | add)"' "$SBOM"
}
# one scan, two reports: the SARIF is for the repository's Security tab (every finding), the JSON is
# read by the gates below
vulns() {
  grype "sbom:$SBOM" -c ci/policy/grype.yaml -o "sarif=$CI_OUT/grype.sarif" -o "json=$CI_OUT/grype.json" -q
  python3 ci/policy/grype-summary.py "$CI_OUT/grype.json"
}
gate sbom sbom
gate grype-scan vulns
gate grype-critical-with-fix grype "sbom:$SBOM" -c ci/policy/grype.yaml --only-fixed --fail-on critical -o table -q
gate grype-rules python3 ci/policy/grype-gate.py "$CI_OUT/grype.json" system_files/usr/lib/modprobe.d/quarkos-blacklist.conf
# the list of packages with a licence the default policy denies is long: it goes to
# ci-out/grant-image.txt, the log gets the end of it
licences() { grant check "$CI_OUT/image.cdx.json" > "$CI_OUT/grant-image.txt" 2>&1 || true; tail -n 12 "$CI_OUT/grant-image.txt"; }
report licences licences
# lines of ci/policy/grype.yaml that match nothing any more (a package was updated): listed, never a
# failure
report grype-stale-rules python3 ci/policy/grype-stale.py "$CI_OUT/grype.json" ci/policy/grype.yaml
finish
