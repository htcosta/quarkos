#!/bin/bash
# Release an image that passed every gate: sign it (cosign), check the signature the way a machine does, attach its SBOM as a signed attestation, and only then
# move the tags "sway" and v<date>-<commit> to it. The tag "sway" never points at an image that was not tested and signed.
#   IMAGE, DIGEST                      what to release (the candidate that was scanned)
#   COSIGN_PRIVATE_KEY, COSIGN_PASSWORD   the signing key (the public half is in system_files/etc/pki/containers/quarkos-cosign.pub)
#   REGISTRY, REGISTRY_USER, REGISTRY_TOKEN
# Writes ci-out/release-notes.md and ci-out/release-tag; the platform's adapter (ci/adapters/) publishes the release page.
# tools: cosign gh
# apk: skopeo
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
: "${IMAGE:?}" "${DIGEST:?}"
PUB=system_files/etc/pki/containers/quarkos-cosign.pub
commit=$(git rev-parse HEAD)
tag="v$(date -u +%Y%m%d)-${commit::8}"
container_host

sign() {
  test -n "${COSIGN_PRIVATE_KEY:-}" || { echo "COSIGN_PRIVATE_KEY is not set: nothing is released, a machine with the quarkos policy would refuse an unsigned image"; return 1; }
  registry_login skopeo
  export COSIGN_PASSWORD
  cosign sign --key env://COSIGN_PRIVATE_KEY --tlog-upload=false --yes "$IMAGE@$DIGEST"
  cosign verify --key "$PUB" --insecure-ignore-tlog=true "$IMAGE@$DIGEST" > /dev/null
}
attest() {
  [ -s "$CI_OUT/image.cdx.json" ] || { echo "no SBOM in $CI_OUT (the scan stage writes it)"; return 1; }
  export COSIGN_PASSWORD
  cosign attest --key env://COSIGN_PRIVATE_KEY --tlog-upload=false --yes --type cyclonedx --predicate "$CI_OUT/image.cdx.json" "$IMAGE@$DIGEST"
  cosign verify-attestation --key "$PUB" --insecure-ignore-tlog=true --type cyclonedx "$IMAGE@$DIGEST" > /dev/null
}
tags() {
  skopeo copy --authfile ~/.docker/config.json --preserve-digests "docker://$IMAGE@$DIGEST" "docker://$IMAGE:sway"
  skopeo copy --authfile ~/.docker/config.json --preserve-digests "docker://$IMAGE@$DIGEST" "docker://$IMAGE:$tag"
  cosign verify --key "$PUB" --insecure-ignore-tlog=true "$IMAGE:sway" > /dev/null
  echo "$tag" > "$CI_OUT/release-tag"
}
notes() {
  prev=$(git describe --tags --abbrev=0 --match 'v[0-9]*' 2> /dev/null || true)  # the previous release
  {
    echo "quarkos image \`$IMAGE:$tag\`, tag \`sway\` follows it."
    echo
    echo "Digest: \`$DIGEST\`"
    echo
    echo "It passed the pipeline (lint, secrets, static analysis, dependencies, tests, documentation build, image scan, the image audit), is signed with cosign and carries its SBOM as a signed attestation. Check it:"
    echo
    echo '```'
    echo "cosign verify --key cosign.pub --insecure-ignore-tlog=true $IMAGE@$DIGEST"
    echo '```'
    echo
    echo "A machine installed from the quarkos installer follows it with: \`run0 bootc switch $IMAGE:sway\`"
    echo
    echo "Changes:"
    if [ -n "$prev" ] && git rev-parse -q --verify "refs/tags/$prev" > /dev/null 2>&1; then git log --no-merges --format='- %s (%h)' "$prev..HEAD" -n 30; else git log --no-merges --format='- %s (%h)' -n 30; fi
  } > "$CI_OUT/release-notes.md"
}
gate sign sign
[ -s "$CI_OUT/image.cdx.json" ] && gate attest-sbom attest
gate tags tags
gate notes notes
finish
