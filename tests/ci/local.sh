#!/bin/bash
# Run one pipeline stage on your machine, in the same Wolfi container the GitHub pipeline uses, on a clean checkout of your tracked files.
#
#   tests/ci/local.sh lint.sh           (also: test-go.sh test-scripts.sh docs.sh deps.sh, and image-gate.sh IMAGE-REFERENCE)
#
# "Clean checkout" means: a clone of HEAD with your uncommitted edits to tracked files laid over it. A file you created and did not `git add` is NOT there, which is
# how the GitHub pipeline sees the repository, so a forgotten file (or an empty directory, which git does not keep) shows here and not only after a push.
# PODMAN overrides the podman command (this machine: PODMAN="sudo podman --root ... --runroot ...").
set -eu
here=$(cd "$(dirname "$0")/../.." && pwd)
script="${1:?usage: tests/ci/local.sh SCRIPT [args]}"
shift
podman="${PODMAN:-podman}"
base="${QUARKOS_CI_TMP:-${XDG_CACHE_HOME:-$HOME/.cache}/quarkos-ci}"  # not /tmp: it is often a small tmpfs, and the docs build alone needs 200 MB
mkdir -p "$base"
tmp=$(mktemp -d "$base/run.XXXXXX")
trap 'rm -rf "$tmp"' EXIT
git clone -q --local --no-hardlinks "$here" "$tmp/work"
(cd "$here" && git ls-files -z --cached | tar --null -T - -cf - --ignore-failed-read 2> /dev/null) | tar -xf - -C "$tmp/work"
# shellcheck disable=SC2086,SC2016
$podman run --rm -v "$tmp/work:/work:Z" -w /work -e LC_ALL=C.UTF-8 "${WOLFI:-$(cat "$here/tests/ci/wolfi-image")}" \
    sh -c 'apk add --no-cache bash git libstdc++ > /dev/null && git config --global --add safe.directory /work && bash "tests/ci/$0" "$@"' "$script" "$@"
