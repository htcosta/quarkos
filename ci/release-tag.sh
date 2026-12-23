#!/bin/bash
# Cuts a release: the git tag YYYYMMDD.N on the head of main. Pushing the tag starts the pipeline on
# it, which builds the image with that version, tests it, signs it and sets the tags <version> and
# "stable" on it (ci/stages/release.sh). Nothing else releases: a push to main never does.
#   ci/release-tag.sh           show the version and what it would contain
#   ci/release-tag.sh --push    cut the tag and push it
# N counts from 0 for the releases of the same UTC day (a second one the same day is a fix that
# could not wait for the weekly one).
set -euo pipefail
cd "$(dirname "$0")/.."
die() { echo "release-tag: $*" >&2; exit 1; }

git fetch -q origin main --tags
[ "$(git rev-parse --abbrev-ref HEAD)" = main ] || die "not on main"
[ -z "$(git status --porcelain --untracked-files=no)" ] || die "uncommitted changes"
[ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ] || die "main differs from origin/main: push or pull first"

day=$(date -u +%Y%m%d)
last=$(git tag -l "$day.*" | sed "s/^$day\.//" | sort -n | tail -n 1)
version="$day.$((${last:--1} + 1))"
prev=$(git describe --tags --abbrev=0 --match '[0-9]*' 2> /dev/null || true)

echo "release $version on main at $(git rev-parse --short HEAD)"
echo "previous release: ${prev:-none}"
echo "changes:"
# --max-count, not a pipe into head: head closing the pipe would kill this script (pipefail)
git log --no-merges --max-count=30 --format='  %s (%h)' ${prev:+"$prev..HEAD"}
if [ "${1:-}" != --push ]; then
  echo
  echo "Cut it with: ci/release-tag.sh --push   (mise run release -- --push)"
  echo "Check first that the pipeline of this commit on main is green."
  exit 0
fi
git tag -a "$version" -m "quarkos $version"
git push origin "$version"
echo "tag $version pushed: the pipeline builds and tests it, then signs it: a release on stable, or, when the variable CHANNELS is true, a candidate on testing"
