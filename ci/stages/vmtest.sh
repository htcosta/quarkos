#!/bin/bash
# The image in a virtual machine: installed to a disk, booted with Secure Boot on, measured, and
# photographed. Phase 1 of docs build/testing: an unencrypted disk made by `bootc install`, no TPM
# yet.
#   IMAGE_REF   the image to test, as a digest reference: ghcr.io/htcosta/quarkos@sha256:...
#   VM_WORK     where the disk goes (40 GB, sparse), default ./vm-work; VM_OUT the results, ./vm-out
# Not run in a Wolfi container like the other stages: it needs KVM, root, and (from phase 2) swtpm,
# which Wolfi does not have, so it runs on the runner's own system with these installed:
# qemu-system-x86, ovmf, podman, and /dev/kvm that the user may open. It holds no secret.
# The image is tested as it was built, plus the test overlay in ci/vm/overlay (a serial console
# with a root shell, nothing else).
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
: "${IMAGE_REF:?usage: IMAGE_REF=ghcr.io/htcosta/quarkos@sha256:... bash ci/stages/vmtest.sh}"
WORK="${VM_WORK:-$PWD/vm-work}"
OUT="${VM_OUT:-$PWD/vm-out}"
CODE="${OVMF_CODE:-/usr/share/OVMF/OVMF_CODE_4M.secboot.fd}"
VARS="${OVMF_VARS:-/usr/share/OVMF/OVMF_VARS_4M.ms.fd}"
IMG=localhost/quarkos-vmtest:latest
mkdir -p "$WORK" "$OUT"

host() {
  local missing=0
  { [ -r /dev/kvm ] && [ -w /dev/kvm ]; } || { echo "no /dev/kvm that this user may open"; missing=1; }
  for t in qemu-system-x86_64 podman sudo python3; do
    command -v "$t" > /dev/null || { echo "missing: $t"; missing=1; }
  done
  for f in "$CODE" "$VARS"; do [ -f "$f" ] || { echo "missing firmware file: $f"; missing=1; }; done
  return "$missing"
}
# the image, and on top of it the overlay of the harness
overlay() {
  sudo podman pull "$IMAGE_REF"
  sudo podman build --build-arg BASE="$IMAGE_REF" -t "$IMG" ci/vm/overlay
}
# the disk, made the way docs build/testing describes: bootc inside the image, on a loop device.
# The image has no default root file system (the installer lays the disk out itself), and its
# root is btrfs
disk() {
  rm -f "$WORK/disk.img"
  truncate -s 40G "$WORK/disk.img"
  sudo podman run --rm --privileged --pid=host --security-opt label=disable \
    -v /dev:/dev -v /var/lib/containers:/var/lib/containers -v "$WORK":/data \
    "$IMG" bootc install to-disk --via-loopback --generic-image --filesystem btrfs /data/disk.img
}
boot() {
  python3 ci/vm/run_boot.py --disk "$WORK/disk.img" --out "$OUT" --code "$CODE" --vars "$VARS" --image "$IMAGE_REF" --update-checks "$IMAGE_REF"
}

gate host host
gate overlay overlay
# a recipe installed on the image, and the same after a reboot: on a copy of the disk, because it
# changes it
recipes() {
  sudo cp --sparse=always "$WORK/disk.img" "$WORK/addons.img"
  sudo chmod 0666 "$WORK/addons.img"
  python3 ci/vm/run_addons.py --disk "$WORK/addons.img" --out "$OUT" --code "$CODE" --vars "$VARS"
}

gate disk disk
gate recipes recipes
gate boot boot
if [ -f "$OUT/addons.md" ] && [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
  cat "$OUT/addons.md" >> "$GITHUB_STEP_SUMMARY"
fi
if [ -f "$OUT/report.md" ] && [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
  cat "$OUT/report.md" >> "$GITHUB_STEP_SUMMARY"
fi
finish
