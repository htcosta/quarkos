#!/bin/bash
# Release an image that passed every gate: sign it (cosign), check the signature the way a machine
# does, attach its SBOM as a signed attestation, and only then set the tags <version> (YYYYMMDD.N,
# the name of the git tag that cut the release) and "stable" on it. The tag "stable" is what
# machines follow and never points at an image that was not tested and signed; a version tag is
# never moved (a release that exists is not released again). Only a commit of main is released.
#   IMAGE, DIGEST, VERSION             what to release (the candidate that was scanned) and the
#     version the build gave it
#   COSIGN_PRIVATE_KEY, COSIGN_PASSWORD   the signing key (the public half is in
#     system_files/etc/pki/containers/quarkos-cosign.pub)
#   REGISTRY, REGISTRY_USER, REGISTRY_TOKEN
# Writes ci-out/release-notes.md and ci-out/release-tag; the platform's adapter (ci/adapters/)
# publishes the release page.
# tools: cosign gh
# apk: skopeo
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
: "${IMAGE:?}" "${DIGEST:?}" "${VERSION:?}"
PUB=system_files/etc/pki/containers/quarkos-cosign.pub
tag="$VERSION"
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
  # the signature first: a tag that is set on an image that is not signed would be followed by every
  # machine (gates run one after the other even when one failed, so this cannot rely on sign())
  cosign verify --key "$PUB" --insecure-ignore-tlog=true "$IMAGE@$DIGEST" > /dev/null \
    || { echo "the image is not signed with the quarkos key: no tag is set"; return 1; }
  if ! git merge-base --is-ancestor "$(git rev-parse HEAD)" origin/main; then
    echo "the commit of tag $tag is not on main: only main is released"
    return 1
  fi
  if skopeo inspect --authfile ~/.docker/config.json "docker://$IMAGE:$tag" > /dev/null 2>&1; then echo "version $tag already exists: a release is never replaced (a second release of the day gets the next number)"; return 1; fi
  skopeo copy --authfile ~/.docker/config.json --preserve-digests "docker://$IMAGE@$DIGEST" "docker://$IMAGE:$tag"
  skopeo copy --authfile ~/.docker/config.json --preserve-digests "docker://$IMAGE@$DIGEST" "docker://$IMAGE:stable"
  cosign verify --key "$PUB" --insecure-ignore-tlog=true "$IMAGE:stable" > /dev/null
  echo "$tag" > "$CI_OUT/release-tag"
}
notes() {
  # the previous release
  prev=$(git describe --tags --abbrev=0 --match '[0-9]*' "$tag^" 2> /dev/null || true)
  {
    echo "quarkos \`$tag\`: image \`$IMAGE:$tag\`, the tag \`stable\` follows it."
    echo
    echo "Digest: \`$DIGEST\`"
    echo
    echo "It passed the pipeline (lint, secrets, static analysis, dependencies, tests, documentation build, image scan, the image audit), is signed with cosign and carries its SBOM as a signed attestation. Check it:"
    echo
    echo '```'
    echo "cosign verify --key cosign.pub --insecure-ignore-tlog=true $IMAGE@$DIGEST"
    echo '```'
    echo
    echo "A machine installed from the quarkos installer follows it with: \`run0 bootc switch $IMAGE:stable\`"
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
