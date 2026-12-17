#!/bin/bash
# The security settings of the repository itself (branch protection, secret scanning, who can push,
# the workflows' permissions...), assessed by cnspec.
# A report for now: read the first results, then decide which of them become gates. Needs
# GITHUB_TOKEN (the pipeline's own token reads little; a token with repository administration read
# access shows more).
# tools: github:mondoohq/cnspec
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
repo="${GITHUB_REPOSITORY:-$(git config --get remote.origin.url | sed -E 's#.*github.com[:/]([^/]+/[^/.]+)(\.git)?#\1#')}"
posture() {
  cnspec scan github repo "$repo" --token "${GITHUB_TOKEN:?GITHUB_TOKEN is not set}" --incognito -o full 2>&1 | tee "$CI_OUT/cnspec-repo.txt" | tail -60
}
report cnspec-repository posture
finish
