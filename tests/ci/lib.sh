#!/bin/bash
# Shared by the pipeline scripts in this folder. They run the same way in the GitHub pipeline and on your machine (tests/ci/local.sh runs one in the same Wolfi
# container that the pipeline uses), so a stage that passes here passes there. Source it: . tests/ci/lib.sh
set -eu
cd "$(dirname "$0")/../.."
# Wolfi packages for a stage. Idempotent; does nothing where there is no apk (a machine that already has the tools).
need() {
  if command -v apk > /dev/null 2>&1; then apk add --no-cache "$@" > /dev/null; fi
}
step() { printf '\n==> %s\n' "$*"; }
