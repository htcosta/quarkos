# shellcheck shell=bash
# The test registry of the virtual machine stages (vmupdate.sh, vmaddons.sh), on the runner, and
# throwaway cosign keys. The machine reaches it as 10.0.2.2 and calls it vmreg.test. The caller
# sets BIG, the folder for big files.
NAME=vmreg.test
# pinned by digest like every other image of the pipeline: distribution 3.0.0 and cosign 2.5.3 (the
# version that makes the signatures that the policy of the image reads). The cosign image runs as
# a user that cannot write to a folder it is given, so it is run as root inside its container
REGISTRY_IMAGE=ghcr.io/distribution/distribution@sha256:4ba3adf47f5c866e9a29288c758c5328ef03396cb8f5f6454463655fa8bc83e2
COSIGN_IMAGE=ghcr.io/sigstore/cosign/cosign@sha256:f1946d0f30fc8e3777b02f2201e02efdba9fe38f4918162f937052fac98e083f

registry() {
  grep -q "$NAME" /etc/hosts || echo "127.0.0.1 $NAME" | sudo tee -a /etc/hosts > /dev/null
  sudo podman rm -f vmreg > /dev/null 2>&1 || true
  sudo podman run -d --name vmreg --network host "$REGISTRY_IMAGE" > /dev/null
  for _ in $(seq 1 30); do curl -sf http://127.0.0.1:5000/v2/ > /dev/null && return 0; sleep 1; done
  echo "the registry did not start"
  return 1
}
# throwaway key pairs, one folder each under $BIG/keys
keypairs() { # keypairs NAME...
  set -e
  rm -rf "$BIG/keys"
  for k in "$@"; do
    mkdir -p "$BIG/keys/$k"
    sudo podman run --rm --user 0:0 -v "$BIG/keys/$k":/k -w /k -e COSIGN_PASSWORD= "$COSIGN_IMAGE" generate-key-pair
    test -s "$BIG/keys/$k/cosign.key" && test -s "$BIG/keys/$k/cosign.pub"
  done
  sudo chown -R "$(id -u):$(id -g)" "$BIG/keys"
}
sign() { # sign KEY IMAGE-BY-DIGEST
  sudo podman run --rm --user 0:0 --network host --add-host "$NAME:127.0.0.1" -v "$BIG/keys/$1":/k -e COSIGN_PASSWORD= "$COSIGN_IMAGE" \
    sign --key /k/cosign.key --tlog-upload=false --allow-http-registry --yes "$2"
}
