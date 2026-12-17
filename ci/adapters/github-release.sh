#!/bin/bash
# The GitHub part of a release: the release page. (GitLab would have its own file here, with `glab
# release create`.)
#   GH_TOKEN, GITHUB_REPOSITORY, GITHUB_SHA   set by GitHub Actions
# tools: gh
set -eu
cd "$(dirname "$0")/../.."
tag=$(cat "${CI_OUT:-ci-out}/release-tag")
gh release create "$tag" --repo "$GITHUB_REPOSITORY" --target "$GITHUB_SHA" --title "quarkos $tag" --notes-file "${CI_OUT:-ci-out}/release-notes.md"
