#!/bin/bash
# Is the Brave of the image that machines follow behind Brave's repository? What the image holds is
# read from its signed SBOM (the release stage attaches it), checked with the stable key. Answered
# in ci-out/brave-watch.env for the workflow to act on, empty when the image is up to date:
#   NEW_VERSION=V     the newest brave-origin of the repository
#   IMAGE_VERSION=V   the one in the image
#   IMAGE             the repository of the image, e.g. ghcr.io/htcosta/quarkos
# tools: github:sigstore/cosign github:cli/cli
# apk: python-3.14
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
: "${IMAGE:?set IMAGE, e.g. ghcr.io/htcosta/quarkos}"
out="$CI_OUT/brave-watch.env"
: > "$out"

watch() {
  # gate runs this with "set +e": every step has to stop it itself
  cosign verify-attestation --key system_files/etc/pki/containers/quarkos-cosign.pub \
    --insecure-ignore-tlog=true --type cyclonedx "$IMAGE:stable" > "$CI_OUT/brave-attestation.jsonl" || return 1
  python3 -I ci/brave-watch.py "$CI_OUT/brave-attestation.jsonl" > "$out" || return 1
}
gate brave-watch watch
# the SBOM is large and not a report: it is not uploaded with ci-out
rm -f "$CI_OUT/brave-attestation.jsonl"
cat "$out"
finish
