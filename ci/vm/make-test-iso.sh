#!/bin/bash
# The installer ISO of the virtual machine tests: installer/build-iso.sh with the payload that it is
# given, plus the way in for the harness (a serial console with a root shell on the live system,
# and the kernel console on the same port). Nothing else differs from a release.
#   bash ci/vm/make-test-iso.sh PAYLOAD_DIR WORK_DIR
# Writes WORK_DIR/iso-out/quarkos-installer-vmtest.iso and removes its scratch folder. The payload
# folder is moved into the ISO tree to save disk, so it is gone afterwards.
set -euo pipefail
payload="${1:?usage: make-test-iso.sh PAYLOAD_DIR WORK_DIR}"
big="${2:?usage: make-test-iso.sh PAYLOAD_DIR WORK_DIR}"
extra="$big/live-extra"
rm -rf "$extra"
d="$extra/usr/lib/systemd/system/serial-getty@.service.d"
mkdir -p "$d" "$extra/etc/systemd/system/getty.target.wants"
cp ci/vm/overlay/serial-autologin.conf "$d/50-vmtest.conf"
ln -s /usr/lib/systemd/system/serial-getty@.service "$extra/etc/systemd/system/getty.target.wants/serial-getty@ttyS0.service"
ISO_VERSION=vmtest PAYLOAD_MOVE=1 WORK="$big/build" OUTDIR="$big/iso-out" \
  ISO_EXTRA_CMDLINE="console=tty0 console=ttyS0,115200n8" LIVE_EXTRA_FILES="$extra" \
  installer/build-iso.sh "$payload"
test -s "$big/iso-out/quarkos-installer-vmtest.iso"
# the disk is needed for the machines
sudo rm -rf --one-file-system "$big/build" "$payload"
