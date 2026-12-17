#!/bin/bash
# Are the tools of the pipeline (mise.toml) behind? Writes the list to ci-out/tools-outdated.md
# (empty when everything is current). The pipeline's tools are pinned on purpose, so an update is a
# decision: change the version in mise.toml, run `mise lock`, run `mise run verify`, commit both
# files.
# tools: gh jq
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
# Pinned below the newest on purpose, with the reason in mise.toml: not reported. Remove a name here
# when its reason is gone.
#   cosign: 3.x writes the signature in a form that podman and bootc (containers/image) do not read
PINNED_ON_PURPOSE='["cosign"]'
check() {
  mise outdated --bump --json 2> /dev/null > "$CI_OUT/tools-outdated.json" || true
  jq -r --argjson skip "$PINNED_ON_PURPOSE" 'to_entries[] | select(.value.latest != null and .value.latest != .value.requested and ([.key] | inside($skip) | not)) | "- `\(.key)` \(.value.requested) -> \(.value.latest)"' "$CI_OUT/tools-outdated.json" | tee "$CI_OUT/tools-outdated.md"
  echo "$(wc -l < "$CI_OUT/tools-outdated.md") tool(s) behind"
}
report tools-outdated check
finish
