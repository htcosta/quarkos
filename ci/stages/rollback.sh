#!/bin/bash
# Move `stable` back to an earlier release: the answer to a bad release while a fixed one is made.
# Nothing is built or signed: the tag moves to an image that was a release before.
#   VERSION   the release to go back to, YYYYMMDD.N
#   REASON    why; it is printed in the summary of the run
#   IMAGE     the system image; the installer is $IMAGE-installer
#   REGISTRY, REGISTRY_USER, REGISTRY_TOKEN, GH_TOKEN, GITHUB_REPOSITORY
# tools: github:sigstore/cosign github:cli/cli
# apk: skopeo python3
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
: "${VERSION:?}" "${IMAGE:?}" "${GITHUB_REPOSITORY:?}"
STABLE_PUB=system_files/etc/pki/containers/quarkos-cosign.pub
INSTALLER="${INSTALLER_IMAGE:-$IMAGE-installer}"
REASON="${REASON:-}"
AUTH=~/.docker/config.json
container_host

digest_of() { skopeo inspect --authfile "$AUTH" --format '{{.Digest}}' "docker://$1" 2> /dev/null || true; }
version_of() { skopeo inspect --authfile "$AUTH" --format '{{index .Labels "org.opencontainers.image.version"}}' "docker://$1" 2> /dev/null || true; }
released() { cosign verify --key "$STABLE_PUB" --insecure-ignore-tlog=true "$1" > /dev/null; }

rollback() {
  set -e
  echo "==> the request"
  [[ "$VERSION" =~ ^[0-9]{8}\.[0-9]+$ ]] || { echo "the version is a release, YYYYMMDD.N, not '$VERSION'"; return 1; }
  [ -n "$(printf '%s' "$REASON" | tr -d '[:space:]')" ] || { echo "a rollback needs a reason, and there is none"; return 1; }
  registry_login skopeo

  echo "==> the release to go back to"
  DIGEST=$(digest_of "$IMAGE:$VERSION")
  [ -n "$DIGEST" ] || { echo "there is no image $IMAGE:$VERSION"; return 1; }
  INSTALLER_DIGEST=$(digest_of "$INSTALLER:$VERSION")
  [ -n "$INSTALLER_DIGEST" ] || { echo "there is no installer image $INSTALLER:$VERSION"; return 1; }
  released "$IMAGE@$DIGEST" || { echo "$IMAGE@$DIGEST is not signed with the stable key: it was never a release"; return 1; }
  released "$INSTALLER@$INSTALLER_DIGEST" || { echo "the installer image is not signed with the stable key"; return 1; }
  pre=$(gh release view "$VERSION" --repo "$GITHUB_REPOSITORY" --json isPrerelease --jq .isPrerelease)
  [ "$pre" = false ] || { echo "$VERSION is not a release"; return 1; }
  current=$(version_of "$IMAGE:stable")
  [ -n "$current" ] || { echo "the version of the image on stable cannot be read"; return 1; }
  if [ "$current" = "$VERSION" ] || [ "$(printf '%s\n%s\n' "$VERSION" "$current" | sort -V | tail -n 1)" != "$current" ]; then
    echo "$VERSION is not older than $current, which is on stable: a newer version gets there by a release or a promotion"
    return 1
  fi

  echo "==> it holds no blocked version"
  cosign verify-attestation --key "$STABLE_PUB" --insecure-ignore-tlog=true --type cyclonedx "$IMAGE@$DIGEST" > "$CI_OUT/rollback-attestation.jsonl"
  lock=()
  commit=$(skopeo inspect --authfile "$AUTH" --format '{{index .Labels "org.opencontainers.image.revision"}}' "docker://$IMAGE@$DIGEST")
  if git show "$commit:build_files/tools.lock.toml" > "$CI_OUT/rollback-tools.lock.toml" 2> /dev/null; then lock=(--lock "$CI_OUT/rollback-tools.lock.toml"); fi
  python3 -I ci/blocked.py --sbom "$CI_OUT/rollback-attestation.jsonl" ${lock[@]+"${lock[@]}"} || return 1
  rm -f "$CI_OUT/rollback-attestation.jsonl"

  echo "==> the tags"
  skopeo copy --authfile "$AUTH" --preserve-digests "docker://$IMAGE@$DIGEST" "docker://$IMAGE:stable"
  released "$IMAGE:stable"
  skopeo copy --authfile "$AUTH" --preserve-digests "docker://$INSTALLER@$INSTALLER_DIGEST" "docker://$INSTALLER:stable"
  released "$INSTALLER:stable"
  gh release edit "$VERSION" --repo "$GITHUB_REPOSITORY" --latest
  summary "Rolled back: stable is $VERSION again (was $current). Reason: $REASON"
}
gate rollback rollback
finish
