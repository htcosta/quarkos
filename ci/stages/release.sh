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
#   CHANNEL   stable (the default: the tag "stable") or testing: a candidate, signed with the
#     testing key (quarkos-cosign-testing.pub) and put on the tag "testing" and not on "stable";
#     the stable key later signs the same image when it is promoted
#   REGISTRY, REGISTRY_USER, REGISTRY_TOKEN
# Writes ci-out/release-notes.md and ci-out/release-tag; the platform's adapter (ci/adapters/)
# publishes the release page.
# tools: github:sigstore/cosign github:cli/cli
# apk: skopeo
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
: "${IMAGE:?}" "${DIGEST:?}" "${VERSION:?}"
CHANNEL="${CHANNEL:-stable}"
case "$CHANNEL" in
  stable) PUB=system_files/etc/pki/containers/quarkos-cosign.pub ;;
  testing) PUB=system_files/etc/pki/containers/quarkos-cosign-testing.pub ;;
  *) echo "CHANNEL is stable or testing, not '$CHANNEL'"; exit 1 ;;
esac
tag="$VERSION"
container_host

# Before the key is touched: the commit that was tagged is on main, and is newer than the last
# release. A tag on a commit of another branch, or on an old commit of main, is refused here and
# not after the image was signed.
verify_commit() {
  git fetch -q origin main 2> /dev/null || true
  if ! git merge-base --is-ancestor "$(git rev-parse HEAD)" origin/main; then
    echo "the commit of tag $tag is not on main: only main is released"
    return 1
  fi
  # never backwards: the commit is not behind another release. The same commit may be released
  # again, to take up newer packages, but only under a higher version, so that running an old
  # release's job again cannot move the channel back
  head=$(git rev-parse HEAD)
  for t in $(git tag --list '[0-9]*'); do
    [ "$t" = "$tag" ] && continue
    if [ "$(git rev-parse "refs/tags/$t^{commit}")" = "$head" ]; then
      if [ "$(printf '%s\n%s\n' "$t" "$tag" | sort -V | tail -n 1)" != "$tag" ]; then
        echo "the release $t of this commit is newer than $tag: a release never goes back"
        return 1
      fi
    elif git merge-base --is-ancestor "$head" "refs/tags/$t"; then
      echo "the commit of tag $tag is not newer than the release $t: a release never goes back"
      return 1
    fi
  done
}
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
  # a version that exists is never replaced; the same image under the same version is accepted, so
  # a release that stopped before "stable" moved can be run again
  # (only "there is no such manifest" means the version is free: a registry that cannot be reached
  # or refuses the login says nothing about it, and the copy below would replace a version that
  # exists)
  if have=$(skopeo inspect --authfile ~/.docker/config.json --format '{{.Digest}}' "docker://$IMAGE:$tag" 2>&1); then :
  else
    case "$have" in
      *"manifest unknown"* | *"name unknown"* | *"not found"* | *"404"*) have="" ;;
      *) echo "cannot tell whether version $tag exists, no tag is set: $have"; return 1 ;;
    esac
  fi
  if [ -z "$have" ]; then
    skopeo copy --authfile ~/.docker/config.json --preserve-digests "docker://$IMAGE@$DIGEST" "docker://$IMAGE:$tag"
  elif [ "$have" = "$DIGEST" ]; then
    echo "version $tag is already this image"
  else
    echo "version $tag already exists: a release is never replaced (a second release of the day gets the next number)"
    return 1
  fi
  skopeo copy --authfile ~/.docker/config.json --preserve-digests "docker://$IMAGE@$DIGEST" "docker://$IMAGE:$CHANNEL"
  cosign verify --key "$PUB" --insecure-ignore-tlog=true "$IMAGE:$CHANNEL" > /dev/null
  echo "$tag" > "$CI_OUT/release-tag"
}
notes() {
  # the previous release
  prev=$(git describe --tags --abbrev=0 --match '[0-9]*' --exclude "$tag" "$tag" 2> /dev/null || true)
  {
    if [ "$CHANNEL" = testing ]; then
      echo "quarkos \`$tag\`, a candidate: image \`$IMAGE:$tag\`, on the tag \`testing\`, not on \`stable\` until it is promoted after two days of use."
    else
      echo "quarkos \`$tag\`: image \`$IMAGE:$tag\`, the tag \`stable\` follows it."
    fi
    echo
    echo "Digest: \`$DIGEST\`"
    echo
    echo "It passed the pipeline (lint, secrets, static analysis, dependencies, tests, documentation build, image scan, the image audit), is signed with cosign and carries its SBOM as a signed attestation. Check it:"
    echo
    echo '```'
    echo "cosign verify --key cosign.pub --insecure-ignore-tlog=true $IMAGE@$DIGEST"
    echo '```'
    echo
    echo "A machine installed from the quarkos installer follows it with: \`run0 bootc switch $IMAGE:$CHANNEL\`"
    echo
    echo "Changes:"
    if [ -n "$prev" ] && [ "$(git rev-parse "refs/tags/$prev^{commit}")" = "$(git rev-parse HEAD)" ]; then
      echo "- no change in the repository: rebuilt with the current packages"
    elif [ -n "$prev" ] && git rev-parse -q --verify "refs/tags/$prev" > /dev/null 2>&1; then git log --no-merges --format='- %s (%h)' "$prev..HEAD" -n 30; else git log --no-merges --format='- %s (%h)' -n 30; fi
  } > "$CI_OUT/release-notes.md"
}
# One gate, in this order, and the first step that fails stops the rest: the tags are the last thing
# that is set, so a failure before them leaves "stable" where it was, and a run that stopped after
# the signature can be run again (tags accepts the same image under the same version).
release() {
  set -e
  echo "==> the commit"
  verify_commit
  echo "==> sign"
  sign
  echo "==> the SBOM attestation (required)"
  attest
  echo "==> the release notes"
  notes
  echo "==> the tags"
  tags
}
gate release release
finish
