#!/bin/bash
# Publish the add-ons of this commit as the signed package that quarkos addons fetches
# (system_files/usr/share/quarkos/addonpkg.py), so that add-ons change without a release of the
# system. The serial is the number of commits, which only goes up on main: a machine never takes
# an older package over a newer one.
# Needs: ADDONS_IMAGE (registry/owner/quarkos-addons), REGISTRY, REGISTRY_USER, REGISTRY_TOKEN,
# COSIGN_PRIVATE_KEY, COSIGN_PASSWORD, and a clone with its whole history.
# tools: github:sigstore/cosign
# apk: python3 skopeo
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
: "${ADDONS_IMAGE:?}"
# the key that the machines hold (in the image): what they will check the signature with
PUB="${ADDONS_PUB:-system_files/etc/pki/containers/quarkos-addons-cosign.pub}"
container_host

keys() {
  test -n "${COSIGN_PRIVATE_KEY:-}" || { echo "no signing key: nothing is published"; return 1; }
  test -s "$PUB" || { echo "no public key at $PUB: no machine would take the package, so it is not published"; return 1; }
}
package() {
  set -e
  serial=$(git rev-list --count HEAD)
  rm -rf "$CI_OUT/addons-layout"
  python3 ci/addons-package.py --addons system_files/usr/share/quarkos/addons --serial "$serial" --out "$CI_OUT/addons-layout" > "$CI_OUT/addons-digest"
  echo "package $serial, $(cat "$CI_OUT/addons-digest")"
}
# under the serial first: "latest", which machines follow, moves only to an image that is signed
push() {
  set -e
  registry_login skopeo
  skopeo copy --preserve-digests "oci:$CI_OUT/addons-layout" \
    "docker://$ADDONS_IMAGE:serial-$(git rev-list --count HEAD)"
}
sign() {
  set -e
  export COSIGN_PASSWORD
  image="$ADDONS_IMAGE@$(cat "$CI_OUT/addons-digest")"
  cosign sign --key env://COSIGN_PRIVATE_KEY --tlog-upload=false ${ALLOW_HTTP:+--allow-http-registry} --yes "$image"
  cosign verify --key "$PUB" --insecure-ignore-tlog=true ${ALLOW_HTTP:+--allow-http-registry} "$image" > /dev/null
}
latest() {
  set -e
  skopeo copy --preserve-digests \
    "docker://$ADDONS_IMAGE@$(cat "$CI_OUT/addons-digest")" "docker://$ADDONS_IMAGE:latest"
}
# the way a machine does it: with the code and the key of the image, from the tag it follows
fetch() {
  QUARKOS_ADDONS_SOURCE="$ADDONS_IMAGE:latest" QUARKOS_ADDONS_KEY="$(realpath "$PUB")" python3 -B - << 'PY'
import sys
import tempfile

sys.path.insert(0, "system_files/usr/share/quarkos")
import addonpkg

_, serial, digest = addonpkg.download(tempfile.mkdtemp())
print(f"a machine takes package {serial} ({digest})")
PY
}

# each step needs the one before: stop at the first that fails
for step in keys package push sign latest fetch; do
  gate "$step" "$step"
  case "${RESULTS[-1]}" in *FAILED) break ;; esac
done
finish
