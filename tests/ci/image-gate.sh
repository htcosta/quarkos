#!/bin/bash
# Known vulnerabilities in a built image (grype). A critical one that has a fix fails, except the findings listed in .grype.yaml.
# usage: image-gate.sh IMAGE-REFERENCE   (registry:ghcr.io/..@sha256:..., oci-archive:file.tar, docker-archive:file.tar, ...)
# shellcheck source=lib.sh
. "$(dirname "$0")/lib.sh"
need bash git grype libstdc++
ref="${1:?usage: image-gate.sh IMAGE-REFERENCE}"
step "grype $ref"
grype "$ref" -o sarif --file "${GRYPE_SARIF:-/tmp/grype.sarif}"
grype "$ref" --only-fixed -o table --fail-on critical
echo "image-gate: ok"
