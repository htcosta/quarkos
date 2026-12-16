#!/bin/bash
# Build the image from a clean checkout of your tracked files, as the pipeline does, then scan it: the build's own audit (quarkos-audit --static runs at the end of
# the build and fails it), grype with .grype.yaml (a critical vulnerability that has a fix fails) and cnspec (reported, not a gate).
#
#   mise run verify:image
#
# PODMAN   the podman command (this machine: PODMAN="sudo podman --root /mnt/ublue-store/storage --runroot /tmp/ublue-runroot")
# QUARKOS_CI_TMP   a folder with 10 GB free for the clean checkout and the image archive (default ~/.cache/quarkos-ci; /tmp is often a small tmpfs)
# NO_CACHE=0   build with the layer cache (faster, and it can hide a change that only a clean build shows)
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
echo "==> build (the build runs the image audit and fails if a promised setting is missing)"
flags=()
[ "${NO_CACHE:-1}" = 1 ] && flags+=(--no-cache)
# shellcheck disable=SC2086
$podman build "${flags[@]}" -t localhost/quarkos:verify -f "$tmp/work/Containerfile" "$tmp/work"
# shellcheck disable=SC2086
$podman save --format docker-archive -o "$tmp/image.tar" localhost/quarkos:verify
[ -n "${PODMAN_CHOWN:-}" ] || sudo -n chown "$(id -u)" "$tmp/image.tar" 2> /dev/null || true
echo "==> grype on the image (.grype.yaml lists the accepted findings)"
GRYPE_SARIF="$tmp/grype.sarif" bash "$here/tests/ci/image-gate.sh" "docker-archive:$tmp/image.tar"
echo "==> cnspec on the image (a report: its default policy has checks that do not apply to this image)"
if out=$(cnspec scan container tar "$tmp/image.tar" --incognito 2>&1); then
  printf '%s\n' "$out" | tail -25
else
  # cnspec reads /etc/os-release and has policies for the distributions it knows; ID=quarkos is not one of them, so it finds no asset to assess
  printf 'cnspec could not assess the image (it does not know the distribution "quarkos"): %s\n' "$(printf '%s' "$out" | tail -1)"
fi
echo "verify:image: ok"
