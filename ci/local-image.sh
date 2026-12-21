#!/bin/bash
# Build the image from a clean checkout of your tracked files, as the pipeline does, then scan it:
# the build's own audit (quarkos check audit --static runs at the end of the build and fails it),
# syft, grype (with ci/policy/grype.yaml: a critical vulnerability that has a fix fails) and grant,
# through `ci/run.sh scan`.
#
#   mise run verify:image
#
# PODMAN   the podman command, for a store on a bigger disk than the default one, for example
#   PODMAN="sudo podman --root /path/to/storage --runroot /tmp/runroot"
# QUARKOS_CI_TMP   a folder with 10 GB free for the clean checkout and the image archive (default
#   ~/.cache/quarkos-ci; /tmp is often a small tmpfs)
# NO_CACHE=0   build with the layer cache (faster, and it can hide a change that only a clean build
#   shows)
set -eu
here=$(cd "$(dirname "$0")/../.." && pwd)
podman="${PODMAN:-podman}"
base="${QUARKOS_CI_TMP:-${XDG_CACHE_HOME:-$HOME/.cache}/quarkos-ci}"
mkdir -p "$base"
tmp=$(mktemp -d "$base/image.XXXXXX")
trap 'rm -rf "$tmp"' EXIT
# the scanners unpack the image's layers into TMPDIR: 4 GB, which /tmp often cannot hold
export TMPDIR="$tmp"
echo "==> a clean checkout of the tracked files"
git clone -q --local --no-hardlinks "$here" "$tmp/work"
(cd "$here" && git ls-files -z --cached | tar --null -T - -cf - --ignore-failed-read 2> /dev/null) | tar -xf - -C "$tmp/work"
echo "==> the tools of the image (newest release of each project, verified): needs network; GITHUB_TOKEN avoids GitHub's 60 requests an hour"
COPY_BACK=tools-out "$here/ci/local.sh" tools
rm -rf "$tmp/work/tools-out" && cp -a "$here/tools-out" "$tmp/work/tools-out"
echo "==> build (the build runs the image audit and fails if a promised setting is missing)"
flags=()
[ "${NO_CACHE:-1}" = 1 ] && flags+=(--no-cache)
# shellcheck disable=SC2086
$podman build "${flags[@]}" --build-arg "IMAGE_VERSION=dev-$(git -C "$here" rev-parse --short=8 HEAD)" -t localhost/quarkos:verify -f "$tmp/work/Containerfile" "$tmp/work"
# shellcheck disable=SC2086
$podman save --format docker-archive -o "$tmp/image.tar" localhost/quarkos:verify
[ -n "${PODMAN_CHOWN:-}" ] || sudo -n chown "$(id -u)" "$tmp/image.tar" 2> /dev/null || true
echo "==> scan the image (ci/policy/grype.yaml lists the accepted findings)"
CI_OUT="$tmp/ci-out" bash "$here/ci/run.sh" scan "docker-archive:$tmp/image.tar"
echo "verify:image: ok"
