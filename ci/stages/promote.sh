#!/bin/bash
# Promote a candidate to the release: the image that was tried on `testing` is signed again with the
# stable key and the tag `stable` moves to it. Nothing is built: what ships is the image that was
# tried. The candidate is the image on the tag <version> (a candidate's tag, YYYYMMDD.N, made by
# ci/stages/release.sh with CHANNEL=testing) and the installer image with the same tag.
#   VERSION    the candidate to promote
#   IMAGE      the system image (ghcr.io/<owner>/<repository>); the installer is $IMAGE-installer
#   SKIP_WAIT  true skips the two days in testing, for an urgent fix; REASON must then say why, and
#     it is printed in the release notes. Nothing else can be skipped
#   MIN_HOURS  the wait (default 48)
#   COSIGN_PRIVATE_KEY, COSIGN_PASSWORD   the STABLE key (the environment release)
#   REGISTRY, REGISTRY_USER, REGISTRY_TOKEN, GH_TOKEN, GITHUB_REPOSITORY
# One gate, in this order, and the first step that fails stops the rest: everything is checked
# before the key is used, and the tag `stable` is the last thing that moves, so a refusal leaves
# everything as it was and a run that stopped after the signatures can be run again.
# tools: github:sigstore/cosign github:cli/cli
# apk: skopeo python3
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
: "${VERSION:?}" "${IMAGE:?}" "${GITHUB_REPOSITORY:?}"
STABLE_PUB=system_files/etc/pki/containers/quarkos-cosign.pub
TESTING_PUB=system_files/etc/pki/containers/quarkos-cosign-testing.pub
INSTALLER="${INSTALLER_IMAGE:-$IMAGE-installer}"
MIN_HOURS="${MIN_HOURS:-48}"
SKIP_WAIT="${SKIP_WAIT:-false}"
REASON="${REASON:-}"
AUTH=~/.docker/config.json
container_host

digest_of() { skopeo inspect --authfile "$AUTH" --format '{{.Digest}}' "docker://$1" 2> /dev/null || true; }
commit_of() { skopeo inspect --authfile "$AUTH" --format '{{index .Labels "org.opencontainers.image.revision"}}' "docker://$1" 2> /dev/null || true; }
tried() { cosign verify --key "$TESTING_PUB" --insecure-ignore-tlog=true "$1" > /dev/null; }
# sign with the stable key, unless that signature is there already (a run that is repeated)
sign_once() {
  cosign verify --key "$STABLE_PUB" --insecure-ignore-tlog=true "$1" > /dev/null 2>&1 \
    || cosign sign --key env://COSIGN_PRIVATE_KEY --tlog-upload=false --yes "$1"
  cosign verify --key "$STABLE_PUB" --insecure-ignore-tlog=true "$1" > /dev/null
}
# the SBOM that the candidate attested with the testing key, attested again with the stable key
attest() {
  if cosign verify-attestation --key "$STABLE_PUB" --insecure-ignore-tlog=true --type cyclonedx "$IMAGE@$DIGEST" > /dev/null 2>&1; then
    echo "the SBOM is attested with the stable key already"
    return 0
  fi
  cosign verify-attestation --key "$TESTING_PUB" --insecure-ignore-tlog=true --type cyclonedx "$IMAGE@$DIGEST" > "$CI_OUT/testing-attestation.json"
  python3 -I - "$CI_OUT/testing-attestation.json" "$CI_OUT/image.cdx.json" << 'PY'
import base64, json, sys
for line in open(sys.argv[1], encoding="utf-8"):
    if line.strip():
        statement = json.loads(base64.b64decode(json.loads(line)["payload"]))
        json.dump(statement["predicate"], open(sys.argv[2], "w", encoding="utf-8"))
        break
else:
    sys.exit("the candidate carries no SBOM attestation")
PY
  cosign attest --key env://COSIGN_PRIVATE_KEY --tlog-upload=false --yes --type cyclonedx --predicate "$CI_OUT/image.cdx.json" "$IMAGE@$DIGEST"
  cosign verify-attestation --key "$STABLE_PUB" --insecure-ignore-tlog=true --type cyclonedx "$IMAGE@$DIGEST" > /dev/null
}
# the notes of the candidate's page, as those of a release
notes() {
  local prev range reason=()
  prev=$(gh release list --repo "$GITHUB_REPOSITORY" --exclude-pre-releases --limit 1 --json tagName --jq '.[0].tagName // empty')
  range="$VERSION"
  if [ -n "$prev" ] && git rev-parse -q --verify "refs/tags/$prev" > /dev/null 2>&1; then range="$prev..$VERSION"; fi
  git log --no-merges --format='- %s (%h)' -n 30 "$range" > "$CI_OUT/promote-changes.txt"
  [ -z "$SKIPPED" ] || reason=(--reason "$REASON")
  gh release view "$VERSION" --repo "$GITHUB_REPOSITORY" --json body --jq .body \
    | python3 -I ci/promote-notes.py "$VERSION" "$IMAGE" "$(date -u +%F)" ${prev:+--previous "$prev"} --changes "$CI_OUT/promote-changes.txt" \
      ${reason[@]+"${reason[@]}"} > "$CI_OUT/release-notes.md"
}

promote() {
  set -e
  SKIPPED=""
  echo "==> the request"
  [[ "$VERSION" =~ ^[0-9]{8}\.[0-9]+$ ]] || { echo "the version is the tag of a candidate, YYYYMMDD.N, not '$VERSION'"; return 1; }
  if [ "$SKIP_WAIT" = true ] && [ -z "$(printf '%s' "$REASON" | tr -d '[:space:]')" ]; then
    echo "skipping the wait needs a reason, and there is none"
    return 1
  fi
  test -n "${COSIGN_PRIVATE_KEY:-}" || { echo "COSIGN_PRIVATE_KEY is not set: nothing is promoted"; return 1; }
  registry_login skopeo

  echo "==> the candidate: the images and the testing signature on exactly these"
  DIGEST=$(digest_of "$IMAGE:$VERSION")
  [ -n "$DIGEST" ] || { echo "there is no image $IMAGE:$VERSION"; return 1; }
  INSTALLER_DIGEST=$(digest_of "$INSTALLER:$VERSION")
  [ -n "$INSTALLER_DIGEST" ] || { echo "the candidate has no installer image $INSTALLER:$VERSION, and a release has one"; return 1; }
  tried "$IMAGE@$DIGEST" || { echo "$IMAGE@$DIGEST is not signed with the testing key: it is not a candidate"; return 1; }
  tried "$INSTALLER@$INSTALLER_DIGEST" || { echo "the installer image is not signed with the testing key: it is not a candidate's"; return 1; }

  echo "==> the pipeline run of the tag: it passed its gate, and made both images"
  run=$(gh run list --repo "$GITHUB_REPOSITORY" --workflow pipeline.yml --branch "$VERSION" --event push --limit 1 --json databaseId --jq '.[0].databaseId // empty')
  [ -n "$run" ] || { echo "there is no run of the pipeline for the tag $VERSION"; return 1; }
  jobs=$(gh run view "$run" --repo "$GITHUB_REPOSITORY" --json jobs --jq '.jobs[] | "\(.name)=\(.conclusion)"')
  for j in gate candidate candidate-iso; do
    printf '%s\n' "$jobs" | grep -qx "$j=success" || { echo "run $run of $VERSION: the job $j did not succeed"; return 1; }
  done

  echo "==> the wait"
  read -r pre published < <(gh release view "$VERSION" --repo "$GITHUB_REPOSITORY" --json isPrerelease,publishedAt --jq '"\(.isPrerelease) \(.publishedAt)"')
  [ "$pre" = true ] || { echo "$VERSION is not a pre-release: it is a release already, or it was never a candidate"; return 1; }
  hours=$(python3 -I -c 'import sys, datetime as d; t = d.datetime.fromisoformat(sys.argv[1].replace("Z", "+00:00")); print(int((d.datetime.now(d.timezone.utc) - t).total_seconds() // 3600))' "$published")
  if [ "$hours" -lt "$MIN_HOURS" ]; then
    if [ "$SKIP_WAIT" = true ]; then
      SKIPPED=1
      echo "THE WAIT IS SKIPPED: $hours of $MIN_HOURS hours in testing. Reason: $REASON"
    else
      echo "the candidate has been in testing for $hours hours and $MIN_HOURS are needed (an urgent fix may skip the wait, with a reason)"
      return 1
    fi
  fi

  echo "==> never backwards: the candidate is newer than the image on stable"
  current=$(commit_of "$IMAGE:stable")
  mine=$(commit_of "$IMAGE@$DIGEST")
  if [ -n "$current" ] && [ -n "$mine" ] && [ "$current" != "$mine" ]; then
    git merge-base --is-ancestor "$current" "$mine" 2> /dev/null \
      || { echo "the candidate (${mine:0:7}) is not newer than the image on stable (${current:0:7}): a release never goes back"; return 1; }
  fi

  # two releases of one commit differ in their packages only: the version says which is newer
  if [ -n "$current" ] && [ "$current" = "$mine" ]; then
    have=$(skopeo inspect --authfile ~/.docker/config.json --format '{{index .Labels "org.opencontainers.image.version"}}' "docker://$IMAGE:stable")
    if [[ "$have" =~ ^[0-9]{8}\.[0-9]+$ ]] && [ "$(printf '%s\n%s\n' "$have" "$VERSION" | sort -V | tail -n 1)" != "$VERSION" ]; then
      echo "stable has $have, newer than $VERSION: a release never goes back"
      return 1
    fi
  fi

  echo "==> advisories for the fetched programs of the candidate"
  # the lock as the candidate's commit had it: what the candidate was built with
  if git show "$mine:build_files/tools.lock.toml" > "$CI_OUT/candidate-tools.lock.toml" 2> /dev/null; then
    python3 -I ci/advisories.py --lock "$CI_OUT/candidate-tools.lock.toml" || return 1
  else
    echo "the commit of the candidate has no lock of fetched programs: not checked"
  fi

  echo "==> blocked versions"
  # a version can be blocked after the candidate was built
  if grep -q '^"' build_files/blocked.toml; then
    cosign verify-attestation --key "$TESTING_PUB" --insecure-ignore-tlog=true --type cyclonedx "$IMAGE@$DIGEST" > "$CI_OUT/blocked-attestation.jsonl"
    lock=()
    [ ! -s "$CI_OUT/candidate-tools.lock.toml" ] || lock=(--lock "$CI_OUT/candidate-tools.lock.toml")
    python3 -I ci/blocked.py --sbom "$CI_OUT/blocked-attestation.jsonl" ${lock[@]+"${lock[@]}"} || return 1
    rm -f "$CI_OUT/blocked-attestation.jsonl"
  fi

  echo "==> sign with the stable key, the image, its SBOM and the installer"
  export COSIGN_PASSWORD
  sign_once "$IMAGE@$DIGEST"
  attest
  sign_once "$INSTALLER@$INSTALLER_DIGEST"

  echo "==> the tags: stable is what moves last"
  cosign verify --key "$STABLE_PUB" --insecure-ignore-tlog=true "$IMAGE@$DIGEST" > /dev/null \
    || { echo "the image is not signed with the stable key: no tag is moved"; return 1; }
  skopeo copy --authfile "$AUTH" --preserve-digests "docker://$IMAGE@$DIGEST" "docker://$IMAGE:stable"
  cosign verify --key "$STABLE_PUB" --insecure-ignore-tlog=true "$IMAGE:stable" > /dev/null
  skopeo copy --authfile "$AUTH" --preserve-digests "docker://$INSTALLER@$INSTALLER_DIGEST" "docker://$INSTALLER:stable"
  cosign verify --key "$STABLE_PUB" --insecure-ignore-tlog=true "$INSTALLER:stable" > /dev/null

  echo "==> the release page"
  notes
  gh release edit "$VERSION" --repo "$GITHUB_REPOSITORY" --notes-file "$CI_OUT/release-notes.md" --prerelease=false --latest
  summary "Promoted $VERSION: $IMAGE@$DIGEST is on stable${SKIPPED:+ (the wait was skipped: $REASON)}"
}
gate promote promote
finish
