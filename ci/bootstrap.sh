#!/bin/bash
# Gets a Wolfi container (or your machine) ready for a stage: the Wolfi packages that the stage
# lists in its "apk" header, mise at a pinned version, and the tools of its "tools" header at the
# versions in mise.toml, with the checksums of mise.lock. Idempotent; on a machine that has the
# tools already it does very little.
#   ci/bootstrap.sh STAGE
set -eu
cd "$(dirname "$0")/.."
stage=${1:?usage: ci/bootstrap.sh STAGE}
script=ci/stages/$stage.sh
[ -f "$script" ] || { echo "no stage $stage (ci/stages/)"; exit 2; }
header() { sed -n "s/^# $1: *//p" "$script" | head -1; }

MISE_VERSION=v2026.12.10
MISE_SHA256=9de5b9bcd0b7e06762581ec0294a6b3bca49da30833a63256287a6ef87572470  # linux-x64, from the release's SHASUMS256.txt

if command -v apk > /dev/null 2>&1; then
  # shellcheck disable=SC2046
  apk add --no-cache bash git curl ca-certificates-bundle libstdc++ libatomic $(header apk) > /dev/null
fi

if ! command -v mise > /dev/null 2>&1; then
  mkdir -p /usr/local/bin
  curl -fsSL "https://github.com/jdx/mise/releases/download/$MISE_VERSION/mise-$MISE_VERSION-linux-x64" -o /usr/local/bin/mise
  echo "$MISE_SHA256  /usr/local/bin/mise" | sha256sum -c - > /dev/null
  chmod +x /usr/local/bin/mise
fi

export MISE_YES=1 MISE_LOCKED="${MISE_LOCKED:-1}"
# Python tools (yamllint) get a virtual environment that points at the Python uv installed for it.
# That Python must live in the tool cache too: under /root it is gone in the next container, and
# the cached tool then fails with "bad interpreter".
export UV_PYTHON_INSTALL_DIR="${MISE_DATA_DIR:-/opt/mise}/uv-python"
[ -n "${GITHUB_TOKEN:-}" ] && export MISE_GITHUB_TOKEN="$GITHUB_TOKEN"
git config --global --add safe.directory "$PWD" 2> /dev/null || true
mise trust --quiet mise.toml 2> /dev/null || true
read -r -a tools <<< "$(header tools)"
if [ "${#tools[@]}" -gt 0 ]; then mise install --quiet "${tools[@]}"; fi
