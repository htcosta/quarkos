#!/bin/bash
# The upgrade of an installed system, in a virtual machine (ci/vm/run_update.py describes the test).
# The images are made here from the candidate, and a registry on the runner holds them:
#   A  the system that is installed and follows the tag stable (the candidate and the overlay)
#   B  the upgrade that has to be accepted: signed with the throwaway STABLE key
#   C  an upgrade that has to be rejected: not signed
#   D  an upgrade that has to be rejected: signed with another throwaway key
#   E  signed with the throwaway TESTING key only: rejected on the tag stable, accepted on testing
# They differ only by the marker of the overlay, so their digests differ. The keys are made for the
# run and never leave the runner. The machine copies the scopes of the production policy of its
# image for this registry, with these keys in place of the real ones, inside the virtual machine;
# nothing of the production policy changes.
#   IMAGE_REF   the image to test, as a digest reference: ghcr.io/htcosta/quarkos@sha256:...
#   VM_WORK     where the big files go (default /mnt/vmwork), VM_OUT the results, ./vm-out-update
# Like vmtest.sh it runs on the runner's own system and holds no secret.
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
: "${IMAGE_REF:?usage: IMAGE_REF=ghcr.io/htcosta/quarkos@sha256:... bash ci/stages/vmupdate.sh}"
BIG="${VM_WORK:-/mnt/vmwork}"
OUT="${VM_OUT:-$PWD/vm-out-update}"
CODE="${OVMF_CODE:-/usr/share/OVMF/OVMF_CODE_4M.secboot.fd}"
VARS="${OVMF_VARS:-/usr/share/OVMF/OVMF_VARS_4M.ms.fd}"
ISO="$BIG/iso-out/quarkos-installer-vmtest.iso"
# NAME, the registry, the keys and `sign`
# shellcheck source=../vm/registry.sh
. "$(dirname "$0")/../vm/registry.sh"
REG="$NAME:5000/quarkos-vmtest"

host() {
  local missing=0
  { [ -r /dev/kvm ] && [ -w /dev/kvm ]; } || { echo "no /dev/kvm that this user may open"; missing=1; }
  for t in qemu-system-x86_64 podman skopeo sudo python3 go curl; do
    command -v "$t" > /dev/null || { echo "missing: $t"; missing=1; }
  done
  for f in "$CODE" "$VARS"; do [ -f "$f" ] || { echo "missing firmware file: $f"; missing=1; }; done
  [ "$missing" = 0 ] || return 1
  sudo mkdir -p "$BIG" && sudo chown "$(id -u):$(id -g)" "$BIG" && mkdir -p "$OUT"
}
# five images that differ by their marker, and the payload of the installer: A
images() {
  set -e
  sudo podman pull "$IMAGE_REF"
  for m in A B C D E; do
    sudo podman build --build-arg BASE="$IMAGE_REF" --build-arg MARK="$m" -t "localhost/quarkos-vmtest:$m" ci/vm/overlay
  done
  rm -rf "$BIG/payload"
  sudo skopeo copy "containers-storage:localhost/quarkos-vmtest:A" "oci:$BIG/payload"
  sudo chown -R "$(id -u):$(id -g)" "$BIG/payload"
}
push() {
  set -e
  # A as it is in the payload (the digest is the one that the machine is installed from)
  skopeo copy --preserve-digests --dest-tls-verify=false "oci:$BIG/payload" "docker://$REG:stable"
  local tag m
  for pair in B:good C:unsigned D:wrongkey E:candidate; do
    m="${pair%%:*}"
    tag="${pair##*:}"
    sudo skopeo copy --dest-tls-verify=false "containers-storage:localhost/quarkos-vmtest:$m" "docker://$REG:$tag"
  done
}
digest() { skopeo inspect --tls-verify=false --format '{{.Digest}}' "docker://$REG:$1"; }
# throwaway key pairs: the stable key (good), a key that nothing trusts (bad), the testing key
keys() {
  keypairs good bad testing
}
signatures() {
  set -e
  # A and B with the stable key, E with the testing key, D with the other one, C is left unsigned
  sign good "$REG@$(digest stable)"
  sign good "$REG@$(digest good)"
  sign testing "$REG@$(digest candidate)"
  sign bad "$REG@$(digest wrongkey)"
}
iso() {
  bash ci/vm/make-test-iso.sh "$BIG/payload" "$BIG"
  test -s "$ISO"
}
update() {
  rm -f "$BIG/disk.img"
  truncate -s 40G "$BIG/disk.img"
  python3 ci/vm/run_update.py --iso "$ISO" --disk "$BIG/disk.img" --out "$OUT" --code "$CODE" --vars "$VARS" \
    --pub "$BIG/keys/good/cosign.pub" --pub-testing "$BIG/keys/testing/cosign.pub" --image "$IMAGE_REF" \
    --digest-a "$(digest stable)" --digest-b "$(digest good)" --digest-c "$(digest unsigned)" --digest-d "$(digest wrongkey)" \
    --digest-e "$(digest candidate)"
}

gate host host
gate registry registry
gate images images
gate push push
gate keys keys
gate signatures signatures
gate iso iso
gate update update
if [ -f "$OUT/report.md" ] && [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
  cat "$OUT/report.md" >> "$GITHUB_STEP_SUMMARY"
fi
finish
