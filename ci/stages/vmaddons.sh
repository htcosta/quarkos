#!/bin/bash
# The add-ons on booted machines (ci/vm/run_addons.py describes the three plans). ADDONS_PLAN:
#   all              every add-on on the image under test: install, use, reboot, update, remove
#   package          the signed add-ons package, signed with throwaway keys, from a local registry
#   upgrade-stable   the release on the tag stable with add-ons installed, upgraded to the image
#   upgrade-testing  under test and rolled back; the same from the tag testing
#   IMAGE_REF   the image to test, as a digest reference: ghcr.io/htcosta/quarkos@sha256:...
#   VM_WORK     where the big files go (default /mnt/vmwork), VM_OUT the results, ./vm-out-addons
# Like vmtest.sh it runs on the runner's own system and holds no secret. The add-ons are fetched
# from their vendors; a server that does not answer is a note.
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
# shellcheck source=../vm/registry.sh
. "$(dirname "$0")/../vm/registry.sh"
: "${IMAGE_REF:?usage: IMAGE_REF=ghcr.io/htcosta/quarkos@sha256:... ADDONS_PLAN=all bash ci/stages/vmaddons.sh}"
PLAN="${ADDONS_PLAN:-all}"
BIG="${VM_WORK:-/mnt/vmwork}"
OUT="${VM_OUT:-$PWD/vm-out-addons}"
CODE="${OVMF_CODE:-/usr/share/OVMF/OVMF_CODE_4M.secboot.fd}"
VARS="${OVMF_VARS:-/usr/share/OVMF/OVMF_VARS_4M.ms.fd}"
IMG=localhost/quarkos-vmtest:latest
OLD=localhost/quarkos-vmtest:release
PACKAGES="$NAME:5000/quarkos-addons"

host() {
  local missing=0
  { [ -r /dev/kvm ] && [ -w /dev/kvm ]; } || { echo "no /dev/kvm that this user may open"; missing=1; }
  for t in qemu-system-x86_64 podman skopeo sudo python3 curl; do
    command -v "$t" > /dev/null || { echo "missing: $t"; missing=1; }
  done
  for f in "$CODE" "$VARS"; do [ -f "$f" ] || { echo "missing firmware file: $f"; missing=1; }; done
  [ "$missing" = 0 ] || return 1
  sudo mkdir -p "$BIG" && sudo chown "$(id -u):$(id -g)" "$BIG" && mkdir -p "$OUT"
}
overlay() { # overlay BASE TAG MARK
  sudo podman pull "$1" || return 1
  sudo podman build --build-arg BASE="$1" --build-arg MARK="$3" -t "$2" ci/vm/overlay
}
disk() { # disk IMAGE
  rm -f "$BIG/disk.img"
  truncate -s 40G "$BIG/disk.img"
  sudo podman run --rm --privileged --pid=host --security-opt label=disable \
    -v /dev:/dev -v /var/lib/containers:/var/lib/containers -v "$BIG":/data \
    "$1" bootc install to-disk --via-loopback --generic-image --filesystem btrfs /data/disk.img || return 1
  sudo chown "$(id -u):$(id -g)" "$BIG/disk.img"
}
# the packages: see ci/vm/make_addon_packages.py. All are signed with the good key, except u11
# (not signed) and w12 (signed with a key that the machine does not hold)
packages() {
  set -e
  rm -rf "$BIG/packages"
  python3 ci/vm/make_addon_packages.py --addons system_files/usr/share/quarkos/addons --out "$BIG/packages"
  local tag key digest
  for tag in s10 u11 w12 o9 s13 s14; do
    skopeo copy --preserve-digests --dest-tls-verify=false "oci:$BIG/packages/$tag" "docker://$PACKAGES:$tag"
    case "$tag" in u11) continue ;; w12) key=bad ;; *) key=good ;; esac
    digest=$(skopeo inspect --tls-verify=false --format '{{.Digest}}' "docker://$PACKAGES:$tag")
    sign "$key" "$PACKAGES@$digest"
  done
}
push_candidate() {
  sudo skopeo copy --dest-tls-verify=false "containers-storage:$IMG" "docker://$NAME:5000/quarkos-vmtest:next"
}
run() { # run PLAN [ARG...]
  python3 ci/vm/run_addons.py --plan "$1" --disk "$BIG/disk.img" --out "$OUT" --code "$CODE" --vars "$VARS" "${@:2}"
}

# each step needs the one before: stop at the first that fails
steps() {
  local step
  for step in "$@"; do
    # shellcheck disable=SC2086 # a step is a function and its arguments
    gate "${step%% *}" ${step}
    case "${RESULTS[-1]}" in *FAILED) return 1 ;; esac
  done
}
case "$PLAN" in
  all) steps host "overlay $IMAGE_REF $IMG next" "disk $IMG" "run all" ;;
  package)
    steps host registry "keypairs good bad" packages "overlay $IMAGE_REF $IMG next" "disk $IMG" \
      "run package --pub $BIG/keys/good/cosign.pub"
    ;;
  upgrade-stable | upgrade-testing)
    steps host registry "overlay $IMAGE_REF $IMG next" push_candidate \
      "overlay ghcr.io/htcosta/quarkos:${PLAN#upgrade-} $OLD plain" "disk $OLD" "run upgrade"
    ;;
  *) echo "ADDONS_PLAN is '$PLAN': all, package, upgrade-stable or upgrade-testing"; exit 2 ;;
esac
for report in "$OUT"/addons-*.md; do
  if [ -f "$report" ] && [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then cat "$report" >> "$GITHUB_STEP_SUMMARY"; fi
done
finish
