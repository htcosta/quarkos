#!/bin/bash
# Says whether a change needs the image and the program tests, or is only the content of the
# documentation (the pages, their pictures and the top-level *.md files), which has nothing to build
# and nothing to run on an image. Prints image=true or image=false, for $GITHUB_OUTPUT.
#   EVENT   the event of the workflow (push, pull_request, schedule, workflow_dispatch)
#   REF     the ref (refs/tags/... is a release)
#   ci/changes.sh [BASE]   the commit that the change is measured from: the commit before a push; a
#                          pull request is measured from the first parent of its merge commit
# When it cannot tell, it says true: a missing base, an empty list, a failed git command. A skipped
# job counts as passed for the required checks, so a mistake here must only ever run too much.
# A release (a tag), the weekly run and a manual run always run everything.
set -uo pipefail
all() { echo "image=true"; exit 0; }
case "${EVENT:-push}" in schedule | workflow_dispatch) all ;; esac
case "${REF:-}" in refs/tags/*) all ;; esac
base="${1:-}"
if [ "${EVENT:-push}" = pull_request ]; then base="$(git rev-parse --verify -q 'HEAD^1' 2> /dev/null)" || all; fi
case "$base" in "" | 0000000000000000000000000000000000000000) all ;; esac
git cat-file -e "${base}^{commit}" 2> /dev/null || all
files="$(git diff --name-only "$base" HEAD 2> /dev/null)" || all
[ -n "$files" ] || all
while IFS= read -r f; do
  case "$f" in
    docs/src/content/* | docs/public/*) ;;
    */*) all ;;
    *.md) ;;
    *) all ;;
  esac
done <<< "$files"
echo "image=false"
