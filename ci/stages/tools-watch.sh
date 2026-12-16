#!/bin/bash
# Are the tools of the pipeline (mise.toml) behind? Writes the list to ci-out/tools-outdated.md (empty when everything is current). The pipeline's tools are pinned
# on purpose, so an update is a decision: change the version in mise.toml, run `mise lock`, run `mise run verify`, commit both files.
# tools: gh jq
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
check() {
  mise outdated --bump --json 2> /dev/null > "$CI_OUT/tools-outdated.json" || true
  jq -r 'to_entries[] | select(.value.latest != null and .value.latest != .value.requested) | "- `\(.key)` \(.value.requested) -> \(.value.latest)"' "$CI_OUT/tools-outdated.json" | tee "$CI_OUT/tools-outdated.md"
  echo "$(wc -l < "$CI_OUT/tools-outdated.md") tool(s) behind"
}
report tools-outdated check
finish
