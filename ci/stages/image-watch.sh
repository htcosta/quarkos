#!/bin/bash
# Is the image that machines follow behind the repositories its packages come from? What the image
# holds is read from its signed SBOM (the release stage attaches it); the image on testing is read
# too, so that the report can say whether a candidate has the fix already. Answered in ci-out/:
#   image-watch.env   BEHIND=N when stable is behind, empty when it is up to date
#   image-watch.md    the text of the issue, when it is behind
#   IMAGE             the repository of the image, e.g. ghcr.io/htcosta/quarkos
# tools: github:sigstore/cosign github:cli/cli
# apk: python-3.14
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
: "${IMAGE:?set IMAGE, e.g. ghcr.io/htcosta/quarkos}"
out="$CI_OUT/image-watch.env"
: > "$out"
keys=system_files/etc/pki/containers

# sbom TAG KEY: the attestation of the image on TAG, checked with KEY
sbom() {
  cosign verify-attestation --key "$keys/$2" --insecure-ignore-tlog=true --type cyclonedx "$IMAGE:$1" > "$CI_OUT/attestation-$1.jsonl"
}

watch() {
  # gate runs this with "set +e": every step has to stop it itself
  release=$(sed -n 's/^FROM quay.io\/fedora\/fedora-bootc:\([0-9]*\)@.*$/\1/p' Containerfile | tail -n 1)
  [ -n "$release" ] || { echo "no Fedora release in the Containerfile"; return 1; }
  sbom stable quarkos-cosign.pub || return 1
  testing=()
  # nothing on testing is a normal state: the report then says to cut a release
  if sbom testing quarkos-cosign-testing.pub; then testing=(--testing "$CI_OUT/attestation-testing.jsonl"); fi
  python3 -I ci/image-watch.py --release "$release" --stable "$CI_OUT/attestation-stable.jsonl" ${testing[@]+"${testing[@]}"} \
    --out "$CI_OUT/image-watch.md" > "$out" || return 1
}
gate image-watch watch
# the SBOMs are large and not a report: they are not uploaded with ci-out
rm -f "$CI_OUT"/attestation-*.jsonl
cat "$out"
finish
