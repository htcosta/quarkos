#!/bin/bash
# The image: its SBOM (syft), its known vulnerabilities (grype, reading that SBOM, with
# ci/policy/grype.yaml), its licences (grant).
#   ci/run.sh scan IMAGE-REFERENCE     (registry:ghcr.io/..@sha256:..., oci-archive:file.tar,
#     docker-archive:file.tar, ...)
# What fails: a Critical vulnerability with a fix anywhere in the image, and a High one with a fix
# in a Fedora (rpm) package, and an accepted Go finding in a program that comes from its developer
# whose vulnerable function govulncheck finds in that very binary (ci/policy/grype-evidence.py).
# Also a High or Critical one with a fix in a library that niri is compiled with.
# What does not fail: a vulnerability with no fix, and the findings listed (with the reason) in
# ci/policy/grype.yaml.
# tools: github:google/osv-scanner github:anchore/syft github:anchore/grype github:anchore/grant go:golang.org/x/vuln/cmd/govulncheck go github:jqlang/jq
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
gate govulncheck-pin python3 ci/policy/tool-pins.py check go:golang.org/x/vuln/cmd/govulncheck
gate sbom sbom
gate grype-scan vulns
gate grype-critical-with-fix grype "sbom:$SBOM" -c ci/policy/grype.yaml --only-fixed --fail-on critical -o table -q
gate grype-rules python3 ci/policy/grype-gate.py "$CI_OUT/grype.json" system_files/usr/lib/modprobe.d/quarkos-blacklist.conf
# The accepted Go findings of the programs that come from their developers, against govulncheck on
# those very binaries: the tree that the tools stage made, which the pipeline hands over as
# tools-in/tools-out.tar. Without it on a developer's machine the check says so and passes; on
# GitHub a missing file fails it.
evidence() {
  local tarball="${TOOLS_TAR:-tools-in/tools-out.tar}" dir
  if [ ! -f "$tarball" ]; then
    echo "no $tarball: the accepted Go findings are not checked against the binaries"
    if on_github; then return 1; fi
    return 0
  fi
  dir="$(mktemp -d)"
  tar -C "$dir" -xf "$tarball"
  python3 ci/policy/grype-evidence.py ci/policy/grype.yaml "$dir"
}
gate grype-evidence evidence
# niri is compiled here and its program names none of the libraries in it, so the SBOM has only the
# package. They are read from the Cargo.lock of the source that the tools stage fetched. Also those
# that our build leaves out are in it (X11, D-Bus, PipeWire).
niri_libraries() {
  local tarball="${TOOLS_TAR:-tools-in/tools-out.tar}" dir name
  if [ ! -f "$tarball" ]; then
    echo "no $tarball: the libraries of niri are not checked"
    if on_github; then return 1; fi
    return 0
  fi
  dir="$(mktemp -d)"
  tar -C "$dir" -xf "$tarball" ./src/niri.tar.gz || return 1
  mkdir "$dir/lock"
  # (the tar of the container takes no patterns, so the name is looked up first)
  name="$(tar -tzf "$dir/src/niri.tar.gz" | grep -x 'niri-[^/]*/Cargo.lock')" || return 1
  tar -xzOf "$dir/src/niri.tar.gz" "$name" > "$dir/lock/Cargo.lock" || return 1
  echo "crates in the Cargo.lock: $(grep -c '^name = ' "$dir/lock/Cargo.lock")"
  # osv-scanner and not grype: grype's database lacks the advisories that only RustSec has. Those
  # without a rating are listed and do not fail (ci/policy/osv-gate.py).
  osv-scanner scan source --lockfile "$dir/lock/Cargo.lock" || true
  osv-scanner scan source --lockfile "$dir/lock/Cargo.lock" --format json > "$CI_OUT/osv-niri.json" || true
  python3 ci/policy/osv-gate.py "$CI_OUT/osv-niri.json"
}
gate niri-libraries niri_libraries
# the list of packages with a licence the default policy denies is long: it goes to
# ci-out/grant-image.txt, the log gets the end of it
licences() { grant check "$CI_OUT/image.cdx.json" > "$CI_OUT/grant-image.txt" 2>&1 || true; tail -n 12 "$CI_OUT/grant-image.txt"; }
report licences licences
# lines of ci/policy/grype.yaml that match nothing any more (a package was updated): listed, never a
# failure
report grype-stale-rules python3 ci/policy/grype-stale.py "$CI_OUT/grype.json" ci/policy/grype.yaml
finish
