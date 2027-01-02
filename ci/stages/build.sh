#!/bin/bash
# Build the image from the Containerfile (the build runs quarkos check audit and fails if a promised
# setting is missing) and, with PUSH=1, push it as the candidate
# $IMAGE:sha-<commit>. The candidate is NOT a release: it has no signature and the tag "stable" does
# not move until a version tag is cut and the later stages pass.
# The version of the build (YYYYMMDD.N, see image_version in ci/lib.sh) goes into the image
# (os-release, labels) and into ci-out/version; the release stage tags with it.
#   IMAGE           the repository, e.g. ghcr.io/htcosta/quarkos
#   PUSH=1          push (needs REGISTRY, REGISTRY_USER, REGISTRY_TOKEN)
# Writes ci-out/digest (the digest of the pushed candidate) and ci-out/version.
# tools: github:jqlang/jq
# apk: buildah skopeo
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
: "${IMAGE:?set IMAGE, e.g. ghcr.io/htcosta/quarkos}"
commit=$(git rev-parse HEAD)
tag="sha-${commit::8}"
container_host
version=$(image_version)
echo "$version" > "$CI_OUT/version"
echo "version $version"
# the tools the image installs: made by the tools stage (ci/stages/tools.sh); in the pipeline they
# arrive as ci-out/tools-out.tar
if [ ! -d tools-out ]; then
  [ -f "$CI_OUT/tools-out.tar" ] || { echo "tools-out/ is missing: run the tools stage first (ci/run.sh tools)"; exit 1; }
  mkdir tools-out
  tar -C tools-out -xf "$CI_OUT/tools-out.tar"
fi

build() {
  # the Fedora image this is built on: its digest goes into the image as a label, so the base-watch
  # stage can tell when Fedora has published a newer one
  pinned=$(sed -n 's/^FROM \([^ ]*\)$/\1/p' Containerfile | tail -n 1)
  base=${pinned%@*}
  # the copy that base-watch made may be private: the token of the run reads it
  auth=()
  if [ -n "${REGISTRY_TOKEN:-}" ]; then
    registry_login buildah
    auth=(--authfile "$HOME/.docker/config.json")
  fi
  if [ "$pinned" = "$base" ]; then base_digest=$(skopeo inspect --format '{{.Digest}}' "docker://$base"); else base_digest=${pinned#*@}; fi
  echo "base $base $base_digest"
  buildah build --isolation chroot --no-cache ${auth[@]+"${auth[@]}"} \
    --label "org.opencontainers.image.base.name=$base" --label "org.opencontainers.image.base.digest=$base_digest" \
    --label "org.opencontainers.image.revision=$commit" --label "org.opencontainers.image.source=${SOURCE_URL:-}" \
    --label "org.opencontainers.image.title=quarkos" --label "org.opencontainers.image.version=$version" --label "org.opencontainers.image.created=$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
    --build-arg "IMAGE_VERSION=$version" \
    -t "$IMAGE:candidate" -f Containerfile .
}
push() {
  registry_login buildah
  buildah tag "$IMAGE:candidate" "$IMAGE:$tag"
  buildah push --authfile ~/.docker/config.json --digestfile "$CI_OUT/digest" "$IMAGE:$tag" "docker://$IMAGE:$tag"
  echo "candidate: $IMAGE@$(cat "$CI_OUT/digest")"
}
gate build build
[ "${PUSH:-0}" = 1 ] && gate push push
finish
