#!/bin/bash
# The GitHub part of the installer: the checksum of the ISO as a release file, and what the release
# page says about the installer image.
#   GH_TOKEN, GITHUB_REPOSITORY   set by GitHub Actions
#   VERSION                       the release (the name of its tag)
# tools: gh
set -eu
cd "$(dirname "$0")/../.."
tag="${VERSION:?}"
gh release upload "$tag" "iso-out/quarkos-installer-$tag.iso.sha256" --repo "$GITHUB_REPOSITORY" --clobber
body=$(gh release view "$tag" --repo "$GITHUB_REPOSITORY" --json body --jq .body)
printf '%s\n\n%s\n' "$body" "$(cat "${CI_OUT:-ci-out}/installer-notes.md")" | gh release edit "$tag" --repo "$GITHUB_REPOSITORY" --notes-file -
