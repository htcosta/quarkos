#!/bin/bash
# Did Fedora publish something new? Two questions, answered in ci-out/base-watch.env for the pipeline to act on:
#   REBUILD=1        the Fedora image this repository builds on (the FROM line of the Containerfile) is not the one the published image was built from: build again
#   NEW_RELEASE=N    a newer Fedora release than the one in the Containerfile exists: a person decides when to move (the Containerfile says how); N is its number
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
  built=$(skopeo inspect --format '{{index .Labels "org.opencontainers.image.base.digest"}}' "docker://$IMAGE:sway" 2> /dev/null || true)
  echo "Containerfile builds on  $base  $now"
  echo "published image built on ${built:-(no label: built before this check existed)}"
  if [ "$now" != "$built" ]; then echo "REBUILD=1" >> "$out"; echo "-> Fedora's image changed: a new build is due"; else echo "-> up to date"; fi
  newest=$(skopeo list-tags "docker://$repo" | jq -r '.Tags[]' | grep -E '^[0-9]+$' | sort -n | tail -1)
  echo "newest Fedora release tag: $newest (this repository: $cur)"
  if [ "$newest" -gt "$cur" ]; then echo "NEW_RELEASE=$newest" >> "$out"; echo "-> Fedora $newest exists"; fi
}
gate base-watch watch
cat "$out"
finish
