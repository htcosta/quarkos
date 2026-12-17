#!/bin/bash
# Did Fedora publish something new? Two questions, answered in ci-out/base-watch.env for the
# pipeline to act on:
#   REBUILD=1        the Fedora image this repository builds on (the FROM line of the Containerfile)
#     is not the one the published image was built from: build again
#   NEW_RELEASE=N    a newer Fedora release than the one in the Containerfile is RELEASED (Bodhi
#     says `current`; a tag that is only built from the development branch does not count): a person
#     decides when to move (the Containerfile says how); N is its number
#   IMAGE            the published repository, e.g. ghcr.io/htcosta/quarkos-tst
# tools: jq gh
# apk: skopeo
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
: "${IMAGE:?set IMAGE}"
out="$CI_OUT/base-watch.env"
: > "$out"

watch() {
  base=$(sed -n 's/^FROM \(quay.io\/fedora\/fedora-bootc:[^ ]*\).*/\1/p' Containerfile | head -1)
  repo=${base%:*}
  cur=${base##*:}
  now=$(skopeo inspect --format '{{.Digest}}' "docker://$base")
  built=$(skopeo inspect --format '{{index .Labels "org.opencontainers.image.base.digest"}}' "docker://$IMAGE:latest" 2> /dev/null || true)
  echo "Containerfile builds on  $base  $now"
  echo "published image built on ${built:-(no label: built before this check existed)}"
  if [ "$now" != "$built" ]; then echo "REBUILD=1" >> "$out"; echo "-> Fedora's image changed: a new build is due"; else echo "-> up to date"; fi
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
