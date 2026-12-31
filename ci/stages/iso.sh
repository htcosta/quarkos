#!/bin/bash
# The installer of a release: an ISO that carries the released image as its payload, published as an
# image of its own in the registry ($IMAGE-installer), signed like the system image. An ISO is about
# 2.7 GB, over what a release page takes for one file and well under the 10 GB of a registry layer:
# the ISO is the one layer of a scratch image, next to its checksum and installer/flash.sh.
#   IMAGE, DIGEST, VERSION   the released image (the digest the release stage signed), its version
#   INSTALLER_IMAGE          where the installer goes (default $IMAGE-installer)
#   COSIGN_PRIVATE_KEY, COSIGN_PASSWORD   the signing key
#   CHANNEL   stable (the default) or testing, as in release.sh: the key and tag of the installer
#   REGISTRY, REGISTRY_USER, REGISTRY_TOKEN
# Writes iso-out/quarkos-installer-<version>.iso.sha256 (the checksum of the ISO, a release file),
# ci-out/installer-digest and ci-out/installer-notes.md (what the release page says about it).
# tools: github:sigstore/cosign go github:cli/cli
# apk: podman buildah skopeo crun coreutils gnutar
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
: "${IMAGE:?}" "${DIGEST:?}" "${VERSION:?}"
INSTALLER_IMAGE="${INSTALLER_IMAGE:-$IMAGE-installer}"
CHANNEL="${CHANNEL:-stable}"
case "$CHANNEL" in
  stable) PUB=system_files/etc/pki/containers/quarkos-cosign.pub ;;
  testing) PUB=system_files/etc/pki/containers/quarkos-cosign-testing.pub ;;
  *) echo "CHANNEL is stable or testing, not '$CHANNEL'"; exit 1 ;;
esac
WORK="${WORK:-/mnt/isowork}"
OUT=iso-out
ISO="$OUT/quarkos-installer-$VERSION.iso"
container_host
# the pipeline's container is itself a container: no overlay mount over the build context, and the
# scratch space is on the volume, not on the container's own layer
mkdir -p "$WORK" "$OUT" "$WORK/tmp"
export TMPDIR="$WORK/tmp" BUILDAH_ISOLATION=chroot
# podman in this container finds no cgroup controllers to give a container: the builder runs its
# containers without cgroups (a machine that is not itself a container does not need this)
export PODMAN_RUN_OPTS=--cgroups=disabled

payload() {
  # the released image, only after its signature verifies against the key that is in the image
  cosign verify --key "$PUB" --insecure-ignore-tlog=true "$IMAGE@$DIGEST" > /dev/null
  rm -rf "$WORK/payload"
  skopeo copy --preserve-digests "docker://$IMAGE@$DIGEST" "oci:$WORK/payload"
}
program() {
  (cd installer && CGO_ENABLED=0 go build -trimpath -ldflags "-X main.version=$VERSION" -o "$WORK/quarkos-install" .)
}
iso() {
  local build_work="$WORK/build" payload_dir="$WORK/payload" program="$WORK/quarkos-install"
  INSTALLER_BIN="$program" ISO_VERSION="$VERSION" PAYLOAD_MOVE=1 WORK="$build_work" OUTDIR="$OUT" \
    installer/build-iso.sh "$payload_dir"
  test -s "$ISO"
  # the runner's disk is small: what the ISO was made from is not needed again
  rm -rf "$build_work" "$payload_dir"
}
image() {
  registry_login buildah
  ctr=$(buildah from scratch)
  buildah copy "$ctr" "$ISO" /quarkos-installer.iso
  # the checksum names the file as it is in the image
  sed 's/  .*/  quarkos-installer.iso/' "$OUT/quarkos-installer-$VERSION.iso.sha256" > "$WORK/image.sha256"
  buildah copy "$ctr" "$WORK/image.sha256" /quarkos-installer.iso.sha256
  buildah copy --chmod 0755 "$ctr" installer/flash.sh /flash.sh
  buildah config \
    --label "org.opencontainers.image.title=quarkos installer" \
    --label "org.opencontainers.image.version=$VERSION" \
    --label "org.opencontainers.image.source=${SOURCE_URL:-}" \
    --label "org.opencontainers.image.revision=$(git rev-parse HEAD)" \
    --label "org.opencontainers.image.description=The quarkos installer ISO: /quarkos-installer.iso, its checksum and /flash.sh" \
    "$ctr"
  buildah commit "$ctr" "$INSTALLER_IMAGE:candidate" > /dev/null
  buildah rm "$ctr" > /dev/null
  rm -f "$ISO"
  # the ISO is already compressed: the layer is stored as it is
  buildah push --disable-compression --authfile ~/.docker/config.json --digestfile "$CI_OUT/installer-digest" \
    "$INSTALLER_IMAGE:candidate" "docker://$INSTALLER_IMAGE:candidate-$VERSION"
  echo "installer: $INSTALLER_IMAGE@$(cat "$CI_OUT/installer-digest")"
}
sign() {
  test -n "${COSIGN_PRIVATE_KEY:-}" || { echo "COSIGN_PRIVATE_KEY is not set: the installer is not released unsigned"; return 1; }
  export COSIGN_PASSWORD
  d="$INSTALLER_IMAGE@$(cat "$CI_OUT/installer-digest")"
  cosign sign --key env://COSIGN_PRIVATE_KEY --tlog-upload=false --yes "$d"
  cosign verify --key "$PUB" --insecure-ignore-tlog=true "$d" > /dev/null
}
tags() {
  d="docker://$INSTALLER_IMAGE@$(cat "$CI_OUT/installer-digest")"
  cosign verify --key "$PUB" --insecure-ignore-tlog=true "$INSTALLER_IMAGE@$(cat "$CI_OUT/installer-digest")" > /dev/null \
    || { echo "the installer image is not signed with the quarkos key: no tag is set"; return 1; }
  skopeo copy --authfile ~/.docker/config.json --preserve-digests "$d" "docker://$INSTALLER_IMAGE:$VERSION"
  skopeo copy --authfile ~/.docker/config.json --preserve-digests "$d" "docker://$INSTALLER_IMAGE:$CHANNEL"
  cosign verify --key "$PUB" --insecure-ignore-tlog=true "$INSTALLER_IMAGE:$CHANNEL" > /dev/null
}
notes() {
  # a candidate has the testing key's signature, which is accepted for the tag testing only
  local ref="$INSTALLER_IMAGE:$VERSION"
  [ "$CHANNEL" != testing ] || ref="$INSTALLER_IMAGE:testing"
  {
    echo "Installer: image \`$INSTALLER_IMAGE:$VERSION\` (the tag \`$CHANNEL\` follows it), signed with the same key as the system image."
    echo
    echo "Get the ISO and write it to a USB stick (Linux, with podman):"
    echo
    echo '```'
    echo "podman pull $ref"
    echo "podman create --name quarkos-installer $ref /flash.sh"
    echo "podman cp quarkos-installer:/flash.sh ."
    echo "podman rm quarkos-installer"
    echo "bash flash.sh --image $ref /dev/sdX"
    echo '```'
    echo
    echo "\`flash.sh\` takes the ISO out of the image, checks it against its checksum and writes it to the device you name after you confirm it. The checksum of the ISO is \`quarkos-installer-$VERSION.iso.sha256\`, attached to this release."
  } > "$CI_OUT/installer-notes.md"
}

# one gate, in order, and it stops at the first failure: a later step must not run on what an
# earlier one did not make (the other stages' gates run one after the other even when one failed)
installer() { set -e; payload; program; iso; image; sign; tags; notes; }
gate installer installer
finish
