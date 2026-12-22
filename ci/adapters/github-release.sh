#!/bin/bash
# The GitHub part of a release: the release page, with release-notes.md also attached as a file,
# which quarkos-os-status downloads for quarkos-control (Updates, "what is new"). (GitLab would have
# its own file here, with `glab release create`.)
#   GH_TOKEN, GITHUB_REPOSITORY, GITHUB_SHA   set by GitHub Actions
# tools: gh
set -eu
cd "$(dirname "$0")/../.."
tag=$(cat "${CI_OUT:-ci-out}/release-tag")
# Also attached when the pipeline made them: the report that was read before the approval, and the
# numbers of the boot test, which the report of the next release compares with
assets=("${CI_OUT:-ci-out}/release-notes.md")
[ -f release-report/release-report.md ] && assets+=(release-report/release-report.md)
if [ -f vmtest-out/metrics.json ]; then
  cp vmtest-out/metrics.json "${CI_OUT:-ci-out}/vmtest-metrics.json"
  assets+=("${CI_OUT:-ci-out}/vmtest-metrics.json")
fi
gh release create "$tag" --repo "$GITHUB_REPOSITORY" --verify-tag --title "quarkos $tag" --notes-file "${CI_OUT:-ci-out}/release-notes.md" "${assets[@]}"
