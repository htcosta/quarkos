#!/bin/bash
# Which published images are old (ci/cleanup.py, ci/policy/cleanup.toml)? Lists them, and removes
# them only with DELETE=true. The list is in ci-out/cleanup.md and the job summary.
#   DELETE                        true removes; anything else only lists
#   GH_TOKEN, GITHUB_REPOSITORY
# tools: github:cli/cli
# apk: python-3.14
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
: "${GITHUB_REPOSITORY:?}"
clean() {
  local args=()
  [ "${DELETE:-}" != true ] || args=(--delete)
  python3 -I ci/cleanup.py ${args[@]+"${args[@]}"} > "$CI_OUT/cleanup.md"
}
gate cleanup clean
[ ! -s "$CI_OUT/cleanup.md" ] || summary "$(cat "$CI_OUT/cleanup.md")"
finish
