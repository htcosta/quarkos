#!/bin/bash
# The image installed the way a person installs it, in a virtual machine: the installer ISO is
# built from the candidate, booted with Secure Boot on, and its quarkos-install installs the image
# to an empty disk from an answers file. The installed disk is then booted without the ISO and
# measured, as in ci/stages/vmtest.sh. Phase 2 of docs build/testing.
#   IMAGE_REF   the image to test, as a digest reference: ghcr.io/htcosta/quarkos@sha256:...
#   UNLOCK      how the installed disk unlocks: passphrase (default), tpm, tpm-pin
#   SOAK_MINUTES  use the session at random this long after the session test (default 0: no soak)
#   SOAK_SEED   the seed of the random actions (default: the run's number, so it can be replayed)
#   INTERACTIVE any value: install through the pages of the interface, typed on the keyboard
#   SESSION     any value: after the boot, log in at the greeter and press the sway config's keys
#   SECURE_BOOT on (default) or off: a machine without Secure Boot. A TPM way must then be refused
#   VM_WORK     where the big files go (default /mnt/vmwork, the big volume of a runner)
#   VM_OUT      the results, default ./vm-out-install
# Like vmtest.sh it runs on the runner's own system and not in a Wolfi container: KVM, root, swtpm.
# It holds no secret. The ISO is not the released one: its payload is the candidate with the test
# overlay of ci/vm/overlay (a serial console with a root shell, so it is not the signed image), and
# its live system has the same serial console (ci/vm/overlay/serial-autologin.conf). Nothing else
# differs from installer/build-iso.sh.
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
: "${IMAGE_REF:?usage: IMAGE_REF=ghcr.io/htcosta/quarkos@sha256:... bash ci/stages/vminstall.sh}"
UNLOCK="${UNLOCK:-passphrase}"
SECURE_BOOT="${SECURE_BOOT:-on}"
SESSION="${SESSION:-}"
INTERACTIVE="${INTERACTIVE:-}"
SOAK_MINUTES="${SOAK_MINUTES:-0}"
SOAK_SEED="${SOAK_SEED:-${GITHUB_RUN_ID:-$RANDOM}}"
BIG="${VM_WORK:-/mnt/vmwork}"
OUT="${VM_OUT:-$PWD/vm-out-install}"
CODE="${OVMF_CODE:-/usr/share/OVMF/OVMF_CODE_4M.secboot.fd}"
VARS="${OVMF_VARS:-/usr/share/OVMF/OVMF_VARS_4M.ms.fd}"
IMG=localhost/quarkos-vmtest:latest
ISO="$BIG/iso-out/quarkos-installer-vmtest.iso"

host() {
  local missing=0
  { [ -r /dev/kvm ] && [ -w /dev/kvm ]; } || { echo "no /dev/kvm that this user may open"; missing=1; }
  for t in qemu-system-x86_64 podman skopeo sudo python3 go swtpm; do
    command -v "$t" > /dev/null || { echo "missing: $t"; missing=1; }
  done
  for f in "$CODE" "$VARS" /usr/share/OVMF/OVMF_CODE_4M.fd /usr/share/OVMF/OVMF_VARS_4M.fd; do [ -f "$f" ] || { echo "missing firmware file: $f"; missing=1; }; done
  [ "$missing" = 0 ] || return 1
  sudo mkdir -p "$BIG" && sudo chown "$(id -u):$(id -g)" "$BIG" && mkdir -p "$OUT"
}
# the payload of the ISO: the image with the overlay of the harness, as an OCI folder
payload() {
  sudo podman pull "$IMAGE_REF"
  sudo podman build --build-arg BASE="$IMAGE_REF" -t "$IMG" ci/vm/overlay
  rm -rf "$BIG/payload"
  sudo skopeo copy "containers-storage:$IMG" "oci:$BIG/payload"
  sudo chown -R "$(id -u):$(id -g)" "$BIG/payload"
}
# the live system gets the serial login of the overlay and the kernel console on the same port
iso() {
  local extra="$BIG/live-extra" d
  rm -rf "$extra"
  d="$extra/usr/lib/systemd/system/serial-getty@.service.d"
  mkdir -p "$d" "$extra/etc/systemd/system/getty.target.wants"
  cp ci/vm/overlay/serial-autologin.conf "$d/50-vmtest.conf"
  ln -s /usr/lib/systemd/system/serial-getty@.service "$extra/etc/systemd/system/getty.target.wants/serial-getty@ttyS0.service"
  ISO_VERSION=vmtest PAYLOAD_MOVE=1 WORK="$BIG/build" OUTDIR="$BIG/iso-out" \
    ISO_EXTRA_CMDLINE="console=tty0 console=ttyS0,115200n8" LIVE_EXTRA_FILES="$extra" \
    installer/build-iso.sh "$BIG/payload"
  test -s "$ISO"
  # the disk is needed for the machines
  sudo rm -rf --one-file-system "$BIG/build" "$BIG/payload"
}
install() {
  rm -f "$BIG/disk.img"
  truncate -s 40G "$BIG/disk.img"
  python3 ci/vm/run_install.py --iso "$ISO" --disk "$BIG/disk.img" --out "$OUT" --code "$CODE" --vars "$VARS" \
    --image "$IMAGE_REF" --unlock "$UNLOCK" --secure-boot "$SECURE_BOOT" ${SESSION:+--session} ${INTERACTIVE:+--interactive} --soak-minutes "$SOAK_MINUTES" --soak-seed "$SOAK_SEED" --workdir "$(mktemp -d /tmp/vs.XXXXXX)"
}

gate host host
gate payload payload
gate iso iso
gate install install
if [ -f "$OUT/report.md" ] && [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
  cat "$OUT/report.md" >> "$GITHUB_STEP_SUMMARY"
fi
finish
