#!/bin/bash
# installer/build-iso.sh: builds the quarkos installer ISO: a small live environment
# (live/Containerfile) with quarkos-install, and the quarkos image carried unpacked on the medium as
# the payload that is installed.
#   installer/build-iso.sh <quarkos-VERSION.oci.tar | OCI-FOLDER> [output.iso]
# Env: PODMAN (default "sudo podman", "podman" as root), SUDO (default "sudo -n", empty as root),
# WORK (scratch, default /var/tmp/quarkos-isowork), OUTDIR (where the ISO is written, default the
# current folder). For the pipeline: INSTALLER_BIN (a quarkos-install that is already built),
# ISO_VERSION (the version in the file name when the payload is a folder), PAYLOAD_MOVE=1 (move the
# payload folder into the ISO tree instead of copying it, to save disk). For the virtual machine
# test (ci/stages/vminstall.sh): ISO_EXTRA_CMDLINE (more kernel arguments for the live system) and
# LIVE_EXTRA_FILES (a folder that is copied over the root of the live system). A release sets
# neither.
# Boots on UEFI only, with Secure Boot: Fedora's signed shim and GRUB, and the signed Fedora kernel
# of the live root. Written to a stick with dd it boots too (the ISO carries a GPT with the EFI
# partition).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ARCHIVE="$(readlink -f "${1:?usage: build-iso.sh <image.oci.tar> [output.iso]}")"
# as root (the pipeline's container) there is no sudo
if [ "$(id -u)" = 0 ]; then SUDO="${SUDO-}"; PODMAN="${PODMAN:-podman}"; else SUDO="${SUDO-sudo -n}"; PODMAN="${PODMAN:-sudo podman}"; fi
WORK="${WORK:-/var/tmp/quarkos-isowork}"
OUTDIR="${OUTDIR:-$PWD}"
LABEL=QUARKOS_LIVE
[ -n "$WORK" ] && [ "$WORK" != "/" ] || { echo "refusing to work in '$WORK'" >&2; exit 1; }
mkdir -p "$WORK" "$OUTDIR"

echo "== the installer program"
if [ -n "${INSTALLER_BIN:-}" ]; then
  cp "$INSTALLER_BIN" "$HERE/live/quarkos-install"
else
  (cd "$HERE" && CGO_ENABLED=0 go build -trimpath -ldflags "-X main.version=$(date -u +%Y%m%d)" -o live/quarkos-install .)
fi

echo "== the live environment"
$PODMAN build -t localhost/quarkos-live:45 -f "$HERE/live/Containerfile" "$HERE/live"
$PODMAN image exists localhost/isotools:45 || $PODMAN build -t localhost/isotools:45 -f "$HERE/live/Containerfile.tools" "$HERE/live"

echo "== unpacking it"
$SUDO rm -rf --one-file-system "$WORK/livefs" "$WORK/stage"
mkdir -p "$WORK/livefs" "$WORK/stage/boot" "$WORK/stage/LiveOS" "$WORK/stage/quarkos-oci" "$WORK/efi/EFI/BOOT"
cid="$($PODMAN create localhost/quarkos-live:45 /bin/true)"
$PODMAN export "$cid" | $SUDO tar -x -C "$WORK/livefs"
$PODMAN rm "$cid" > /dev/null
if [ -n "${LIVE_EXTRA_FILES:-}" ]; then $SUDO cp -a "$LIVE_EXTRA_FILES"/. "$WORK/livefs/"; fi
kver="$(ls "$WORK/livefs/usr/lib/modules" | head -1)"
$SUDO cp "$WORK/livefs/boot/vmlinuz-$kver" "$WORK/stage/boot/vmlinuz"
$SUDO cp "$WORK/livefs/boot/initramfs-live.img" "$WORK/stage/boot/initrd.img"
$SUDO chmod 644 "$WORK/stage/boot/vmlinuz" "$WORK/stage/boot/initrd.img"
efi="$WORK/livefs/boot/efi/EFI/fedora"
$SUDO cp "$efi/shimx64.efi" "$WORK/efi/EFI/BOOT/BOOTX64.EFI"
$SUDO cp "$efi/grubx64.efi" "$efi/mmx64.efi" "$WORK/efi/EFI/BOOT/"
$SUDO chmod 644 "$WORK"/efi/EFI/BOOT/*
# the payload: an oci-archive is a tarred OCI layout, unpacked here so the installer reads the blobs
# in place from the medium
if [ -d "$ARCHIVE" ]; then
  if [ "${PAYLOAD_MOVE:-}" = 1 ]; then mv "$ARCHIVE"/* "$WORK/stage/quarkos-oci/"; else cp -a "$ARCHIVE"/. "$WORK/stage/quarkos-oci/"; fi
else
  tar -xf "$ARCHIVE" -C "$WORK/stage/quarkos-oci"
fi

# the quarkos console palette (the same colours as the installed system: the arguments that
# design/gen-theme.py writes into the image's kargs.d) and what the live root needs on its
# command line
VT=$(grep -o 'vt.default_[a-z]*=[0-9,]*' "$HERE/../system_files/usr/lib/bootc/kargs.d/10-quarkos.toml" | tr '\n' ' ')
test -n "$VT" || { echo "no console palette in kargs.d/10-quarkos.toml" >&2; exit 1; }
CMDLINE="root=live:CDLABEL=$LABEL rd.live.image rd.overlay ro quiet loglevel=3 rd.udev.log_level=3 systemd.show_status=false rd.systemd.show_status=false consoleblank=0 enforcing=0 systemd.firstboot=off vconsole.font=latarcyrheb-sun32 $VT"
CMDLINE="$CMDLINE ${ISO_EXTRA_CMDLINE:-}"
cat > "$WORK/efi/EFI/BOOT/grub.cfg" <<GRUB
set default=0
set timeout=3
set timeout_style=menu
search --no-floppy --set=root --label $LABEL
menuentry 'Install quarkos' {
    clear
    linux /boot/vmlinuz $CMDLINE
    initrd /boot/initrd.img
}
menuentry 'Install quarkos (safe graphics: nomodeset)' {
    clear
    linux /boot/vmlinuz $CMDLINE nomodeset
    initrd /boot/initrd.img
}
GRUB
mkdir -p "$WORK/stage/EFI/BOOT" && cp "$WORK/efi/EFI/BOOT/"* "$WORK/stage/EFI/BOOT/"

echo "== squashfs, EFI image, ISO"
T="$PODMAN run --rm --network none -v $WORK:/work localhost/isotools:45"
$T sh -c "
  set -e
  mksquashfs /work/livefs /work/stage/LiveOS/squashfs.img -comp zstd -Xcompression-level 15 -b 256K -noappend -quiet -e boot
  rm -f /work/efiboot.img; truncate -s 24M /work/efiboot.img; mkfs.vfat -F 16 -n QEFI /work/efiboot.img > /dev/null
  mmd -i /work/efiboot.img ::/EFI ::/EFI/BOOT
  mcopy -i /work/efiboot.img /work/efi/EFI/BOOT/* ::/EFI/BOOT/
  rm -f /work/out.iso
  xorriso -as mkisofs -iso-level 3 -full-iso9660-filenames -V $LABEL -o /work/out.iso \
    -appended_part_as_gpt -append_partition 2 0xef /work/efiboot.img \
    -e --interval:appended_partition_2:all:: -no-emul-boot -isohybrid-gpt-basdat /work/stage
"
# named after the image it carries: quarkos-<version>.oci.tar gives quarkos-installer-<version>.iso
# (a name that does not follow that shape keeps a hash of the ISO)
ver="$(basename "$ARCHIVE")"; ver="${ver#quarkos-}"; ver="${ver%.oci.tar}"
case "$(basename "$ARCHIVE")" in quarkos-?*.oci.tar) ;; *) ver="${ISO_VERSION:-$(sha256sum "$WORK/out.iso" | cut -c1-8)}" ;; esac
out="$OUTDIR/quarkos-installer-$ver.iso"
mv "$WORK/out.iso" "$out"
(cd "$OUTDIR" && sha256sum "$(basename "$out")" > "$(basename "$out").sha256")
echo "$out"
