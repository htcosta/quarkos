#!/bin/bash
# Is the base image in the Containerfile behind? A newer image of the same release goes into the
# Containerfile (the workflow opens a pull request for it). A newer release is answered in
# ci-out/base-watch.env for the workflow to act on:
#   NEW_RELEASE=N    a newer Fedora release than the one in the Containerfile is RELEASED (Bodhi
#     says `current`; a tag that is only built from the development branch does not count): a
#     person decides when to move (the Containerfile says how); N is its number
# tools: github:jqlang/jq github:cli/cli
# apk: skopeo
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
out="$CI_OUT/base-watch.env"
: > "$out"

watch() {
  pinned=$(sed -n 's/^FROM \(quay.io\/fedora\/fedora-bootc:[0-9]*@sha256:[0-9a-f]*\)$/\1/p' Containerfile | tail -n 1)
  [ -n "$pinned" ] || { echo "the base image in the Containerfile is not pinned by digest"; return 1; }
  base=${pinned%@*}
  old=${pinned#*@}
  repo=${base%:*}
  cur=${base##*:}
  echo "Containerfile builds on  $base at $old"
  # gate runs this with "set +e": every step has to stop it itself
  new=$(skopeo inspect --format '{{.Digest}}' "docker://$base") || return 1
  [[ $new =~ ^sha256:[0-9a-f]{64}$ ]] || { echo "not a digest: $new"; return 1; }
  if [ "$new" != "$old" ]; then
    sed -i "s|^\(FROM $base@\)sha256:[0-9a-f]*|\1$new|" Containerfile || return 1
    echo "-> a newer image of Fedora $cur: $new"
  fi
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
