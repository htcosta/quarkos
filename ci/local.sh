#!/bin/bash
# Run one pipeline stage on your machine, in the same Wolfi container the pipeline uses, on a clean
# checkout of your tracked files.
#
#   ci/local.sh lint            (the stages are ci/stages/*.sh; `mise run verify` runs the quick
#     ones one after the other)
#
# "Clean checkout" means: a clone of HEAD with your uncommitted edits to tracked files laid over it.
# A file you created and did not `git add` is NOT there, which is how the pipeline sees the
# repository, and one you did add is tracked there, so a forgotten file (or an empty directory,
# which git does not keep) shows here and not only after a push.
# The tools are installed into a cache folder that stays between runs (the pipeline caches the same
# way), so only the first run downloads them.
# PODMAN overrides the podman command (this machine: PODMAN="sudo podman --root ... --runroot ...").
set -eu
here=$(cd "$(dirname "$0")/.." && pwd)
stage="${1:?usage: ci/local.sh STAGE [args]}"
shift
podman="${PODMAN:-podman}"
# not /tmp: it is often a small tmpfs, and the docs build alone needs 200 MB
base="${QUARKOS_CI_TMP:-${XDG_CACHE_HOME:-$HOME/.cache}/quarkos-ci}"
mkdir -p "$base/mise" "$base/out"
tmp=$(mktemp -d "$base/run.XXXXXX")
trap 'rm -rf "$tmp"' EXIT
# paths of the clean checkout to copy into your working folder afterwards (the tools stage writes
# tools-out/ for the image build)
copy_back="${COPY_BACK:-}"
git clone -q --local --no-hardlinks "$here" "$tmp/work"
(cd "$here" && git ls-files -z --cached | tar --null -T - -cf - --ignore-failed-read 2> /dev/null) | tar -xf - -C "$tmp/work"
# the tree as a pull request would have it: a new file is tracked (the gates that read `git
# ls-files` must see it) and a deleted one is gone
(cd "$here" && git diff --name-only --diff-filter=D -z HEAD) | xargs -0 -r -I{} rm -f "$tmp/work/{}"
git -C "$tmp/work" add -A
image=${WOLFI:-$(cat "$here/ci/wolfi-image")}
# PODMAN is the command of the person who runs this on their own machine (it may be several words),
# so it is not quoted
# shellcheck disable=SC2086
rc=0
$podman run --rm -v "$tmp/work:/work:Z" -v "$base/mise:/opt/mise:Z" -w /work -e MISE_DATA_DIR=/opt/mise -e LC_ALL=C.UTF-8 -e GITHUB_TOKEN "$image" sh -c 'apk add --no-cache bash > /dev/null && exec bash ci/run.sh "$@"' _ "$stage" "$@" || rc=$?  # nosemgrep: bash-untrusted-command-execution
for p in $copy_back; do rm -rf "${here:?}/$p"; [ -e "$tmp/work/$p" ] && cp -a "$tmp/work/$p" "$here/$p"; done
exit $rc
