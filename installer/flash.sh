#!/bin/bash
# installer/flash.sh: takes the installer ISO out of the installer image (or uses an ISO you already
# have), checks it against its checksum and writes it to a USB stick.
#   flash.sh [--image REFERENCE] [--key FILE] DEVICE
#     REFERENCE defaults to ghcr.io/htcosta/quarkos-installer:stable. When cosign is installed the
#     signature of the image is checked first, with the quarkos key of the channel in the reference
#     (stable, or testing for a reference that ends in :testing), or with FILE
#   flash.sh --iso FILE DEVICE
#   flash.sh --extract-only [--image REFERENCE]   leave quarkos-installer.iso in the current folder
# DEVICE is the whole stick, for example /dev/sdb, never a partition and never a disk in use. It is
# refused when it is mounted, when it holds the running system, or when it is smaller than the ISO,
# and you type its name to confirm before anything is written. Everything on it is erased.
# Without cosign it says that the signature was not checked: the checksum of the ISO comes out of
# the same image, so it catches a damaged copy and not a replaced one.
# Needs podman or docker for --image, and root to write: when you are not root it uses sudo, or
# run0 where there is no sudo, as on quarkos.
set -euo pipefail

IMAGE="ghcr.io/htcosta/quarkos-installer:stable"
ISO=""
EXTRACT_ONLY=0
DEVICE=""
KEY=""
COSIGN="${QUARKOS_COSIGN:-cosign}" # (the tests name another program here)
# the public keys of the two channels, the same as etc/pki/containers/ in the repository
STABLE_KEY='-----BEGIN PUBLIC KEY-----
MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEy1iOCpbIKY4K6iv74xJvy56JRtS5
IOruuuiyg7xUhrCBNOCbfYCd+8I3fyjkVllnkVejZW8aipS7kUiYWLmI9g==
-----END PUBLIC KEY-----'
TESTING_KEY='-----BEGIN PUBLIC KEY-----
MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEIpAkw6/fY8m0YE20fSQBIZLQB/AN
AnzoxdsI32mrgEy1Sb2fpf2d7Cx7gn9unbTKVzJMBDZsGUmT6705i1h90A==
-----END PUBLIC KEY-----'
die() { echo "flash: $*" >&2; exit 1; }

while [ $# -gt 0 ]; do
  case "$1" in
    --image) IMAGE="${2:?--image needs a reference}"; shift 2 ;;
    --iso) ISO="${2:?--iso needs a file}"; shift 2 ;;
    --key) KEY="${2:?--key needs a file}"; shift 2 ;;
    --extract-only) EXTRACT_ONLY=1; shift ;;
    -h | --help) sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    -*) die "unknown option $1" ;;
    *) [ -z "$DEVICE" ] || die "one device only"; DEVICE="$1"; shift ;;
  esac
done
[ "$EXTRACT_ONLY" = 1 ] || [ -n "$DEVICE" ] || die "name the device to write to (see: lsblk), for example /dev/sdb"

work=$(mktemp -d "${TMPDIR:-/tmp}/quarkos-flash.XXXXXX")
cleanup() { rm -rf "$work"; if [ -n "${ctr:-}" ]; then "$engine" rm "$ctr" > /dev/null 2>&1 || true; fi; }
trap cleanup EXIT

if [ -z "$ISO" ]; then
  engine=$(command -v podman || command -v docker || true)
  [ -n "$engine" ] || die "podman or docker is needed to take the ISO out of the image (or give --iso FILE)"
  engine=$(basename "$engine")
  echo "== pulling $IMAGE"
  "$engine" pull "$IMAGE" > /dev/null
  if command -v "$COSIGN" > /dev/null 2>&1; then
    if [ -z "$KEY" ]; then
      KEY="$work/quarkos-cosign.pub"
      case "$IMAGE" in *:testing) printf '%s\n' "$TESTING_KEY" > "$KEY" ;; *) printf '%s\n' "$STABLE_KEY" > "$KEY" ;; esac
    fi
    echo "== checking the signature of $IMAGE"
    "$COSIGN" verify --key "$KEY" --insecure-ignore-tlog=true "$IMAGE" > /dev/null 2>&1 \
      || die "the signature of $IMAGE is not valid for that key: nothing is written"
  else
    echo "== the signature was NOT checked: cosign is not installed (the checksum below only catches a damaged copy)"
  fi
  # the image has no program to run: create only reads it
  ctr=$("$engine" create "$IMAGE" /flash.sh)
  "$engine" cp "$ctr:/quarkos-installer.iso" "$work/quarkos-installer.iso"
  "$engine" cp "$ctr:/quarkos-installer.iso.sha256" "$work/quarkos-installer.iso.sha256"
  echo "== checking the ISO against its checksum"
  (cd "$work" && sha256sum -c quarkos-installer.iso.sha256) || die "the ISO does not match its checksum: nothing is written"
  ISO="$work/quarkos-installer.iso"
fi
[ -f "$ISO" ] || die "$ISO is not a file"

if [ "$EXTRACT_ONLY" = 1 ]; then
  [ "$ISO" = "$work/quarkos-installer.iso" ] && mv "$ISO" ./quarkos-installer.iso && ISO=./quarkos-installer.iso
  echo "the ISO is $ISO"
  exit 0
fi

# the device: a whole disk, not in use, big enough
if [ "${QUARKOS_FLASH_TEST:-}" != 1 ]; then
  [ -b "$DEVICE" ] || die "$DEVICE is not a block device"
  [ "$(lsblk -dno TYPE "$DEVICE" 2> /dev/null)" = disk ] || die "$DEVICE is not a whole disk (name the stick, for example /dev/sdb, not a partition)"
fi
if lsblk -nro MOUNTPOINTS "$DEVICE" 2> /dev/null | grep -q .; then
  die "$DEVICE has a mounted file system: unmount it first"
fi
root_src=$(findmnt -no SOURCE / 2> /dev/null || true)
root_disk=$(lsblk -no PKNAME "$root_src" 2> /dev/null | head -n1 || true)
if [ -n "$root_disk" ] && [ "$DEVICE" = "/dev/$root_disk" ]; then
  die "$DEVICE holds the running system"
fi
need=$(stat -c %s "$ISO")
# lsblk, not blockdev: blockdev has to open the device, which only root may
have=$(lsblk -bdno SIZE "$DEVICE" | tr -d ' ')
[ "$have" -ge "$need" ] || die "$DEVICE ($have bytes) is smaller than the ISO ($need bytes)"

echo
echo "About to write the installer to:"
lsblk -dno NAME,SIZE,MODEL,TRAN "$DEVICE" 2> /dev/null | sed 's/^/  /' || true
echo "Everything on it is erased."
printf 'Type the device name to confirm (%s): ' "$DEVICE"
read -r answer
[ "$answer" = "$DEVICE" ] || die "not confirmed: nothing is written"

# run0 may start in another folder, so the file is named in full
ISO=$(readlink -f "$ISO")
root=""
if [ "$(id -u)" != 0 ]; then
  root=$(command -v "${QUARKOS_SUDO:-sudo}" || command -v run0 || true) # (the tests hide sudo here)
  [ -n "$root" ] || die "writing needs root: run this as root"
fi
echo "== writing"
$root dd if="$ISO" of="$DEVICE" bs=4M conv=fsync status=progress
sync
echo "done: boot the machine from this stick in UEFI mode (Secure Boot can stay on)."
