#!/bin/bash
# Is the base image in the Containerfile behind? A newer image of the same release is copied to
# $IMAGE-base (PUSH=1) and the Containerfile pins the copy (the workflow opens a pull request):
# quay.io removes an image soon after a newer one has its tag, a copy stays. A newer release is
# answered in ci-out/base-watch.env for the workflow to act on:
#   NEW_RELEASE=N    a newer Fedora release than the one in the Containerfile is RELEASED (Bodhi
#     says `current`; a tag that is only built from the development branch does not count): a
#     person decides when to move (the Containerfile says how); N is its number
#   IMAGE           the repository of our image, e.g. ghcr.io/htcosta/quarkos
#   PUSH=1          copy and pin (needs REGISTRY, REGISTRY_USER, REGISTRY_TOKEN)
# tools: github:jqlang/jq github:cli/cli
# apk: skopeo
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
: "${IMAGE:?set IMAGE, e.g. ghcr.io/htcosta/quarkos}"
out="$CI_OUT/base-watch.env"
: > "$out"
upstream=quay.io/fedora/fedora-bootc
copy=$IMAGE-base
AUTH=~/.docker/config.json

# the digest of the amd64 image behind a tag: one architecture is all that is built and copied
amd64_of() {
  local raw
  raw=$(skopeo inspect --raw "docker://$1") || return 1
  if [ "$(jq 'has("manifests")' <<< "$raw")" = true ]; then
    jq -r '.manifests[] | select(.platform.architecture == "amd64" and .platform.os == "linux") | .digest' <<< "$raw" | head -1
  else
    skopeo inspect --format '{{.Digest}}' "docker://$1"
  fi
}

# gate runs this with "set +e": every step has to stop it itself
pin() { # pin RELEASE
  local new tag ref got
  new=$(amd64_of "$upstream:$1") || return 1
  [[ $new =~ ^sha256:[0-9a-f]{64}$ ]] || { echo "not a digest: $new"; return 1; }
  if grep -q "^FROM $copy:.*@$new" Containerfile; then echo "the pinned copy is Fedora's newest"; return 0; fi
  echo "-> a newer image of Fedora $1: $new"
  [ "${PUSH:-0}" = 1 ] || return 0
  tag="$1-${new:7:12}"
  ref="$copy:$tag"
  container_host
  registry_login skopeo || return 1
  skopeo copy --authfile "$AUTH" --preserve-digests "docker://$upstream@$new" "docker://$ref" || return 1
  got=$(skopeo inspect --authfile "$AUTH" --format '{{.Digest}}' "docker://$ref") || return 1
  [ "$got" = "$new" ] || { echo "the copy is $got and not $new"; return 1; }
  sed -i -E "s#^FROM ($upstream|$copy):[^ ]+#FROM $ref@$new#" Containerfile || return 1
}

watch() {
  cur=$(sed -n 's/^FROM [^ @]*:\([0-9]*\)[^ ]*$/\1/p' Containerfile | tail -n 1)
  [ -n "$cur" ] || { echo "no Fedora release in the Containerfile"; return 1; }
  repo=$upstream
  echo "Containerfile builds on Fedora $cur"
  pin "$cur" || return 1
  # A tag with a higher number exists as soon as Fedora starts building the next release from its
  # development branch (fedora-bootc:46 is built daily while 45 is the current release): that is not
  # a release to move to. Fedora's release system (Bodhi) says which releases are current; only one
  # of those is reported.
  newest=$(skopeo list-tags "docker://$repo" | jq -r '.Tags[]' | grep -E '^[0-9]+$' | sort -n | tail -1)
  echo "newest Fedora tag: $newest (this repository: $cur)"
  release=""
  n=$((cur + 1))
  while [ "$n" -le "$newest" ]; do
    state=$(curl -fsS --max-time 20 -H 'Accept: application/json' "https://bodhi.fedoraproject.org/releases/F$n" | jq -r '.state // "unknown"' 2> /dev/null || echo unknown)
    state=${state:-unknown}
    echo "Fedora $n: $state"
    [ "$state" = current ] && release=$n
    n=$((n + 1))
  done
  if [ -n "$release" ]; then echo "NEW_RELEASE=$release" >> "$out"; echo "-> Fedora $release is released"; fi
}
gate base-watch watch
cat "$out"
finish
