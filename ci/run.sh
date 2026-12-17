#!/bin/bash
# The one way to run a stage, the same on GitHub, on GitLab and on your machine:
#   ci/run.sh STAGE [ARGS]       (mise run ci:STAGE does the same)
# The stages are ci/stages/*.sh; each says at its top which Wolfi packages ("# apk:") and which mise
# tools ("# tools:") it needs.
set -eu
cd "$(dirname "$0")/.."
stage=${1:?usage: ci/run.sh STAGE [ARGS]}
shift
bash ci/bootstrap.sh "$stage"
eval "$(mise env -s bash 2> /dev/null)"
export LC_ALL=C.UTF-8
exec bash "ci/stages/$stage.sh" "$@"
