#!/bin/bash
# The GitHub part of a release: the release page, with release-notes.md also attached as a file,
# which quarkos-os-status downloads for quarkos-control (Updates, "what is new"). (GitLab would have
# its own file here, with `glab release create`.)
#   GH_TOKEN, GITHUB_REPOSITORY, GITHUB_SHA   set by GitHub Actions
# tools: gh
set -eu
cd "$(dirname "$0")/../.."
tag=$(cat "${CI_OUT:-ci-out}/release-tag")
gh release create "$tag" --repo "$GITHUB_REPOSITORY" --verify-tag --title "quarkos $tag" --notes-file "${CI_OUT:-ci-out}/release-notes.md" "${CI_OUT:-ci-out}/release-notes.md"
