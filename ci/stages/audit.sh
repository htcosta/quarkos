#!/bin/bash
# The image's own audit (quarkos-audit --static: every setting the documentation promises), run on
# the image that was pushed, not on the one that was built.
#   ci/run.sh audit IMAGE-REFERENCE     (docker://ghcr.io/htcosta/quarkos-tst@sha256:...)
# apk: buildah
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
ref="${1:?usage: ci/run.sh audit IMAGE-REFERENCE}"
container_host
audit() {
  ctr=$(buildah from --isolation chroot "$ref")
  buildah run --isolation chroot "$ctr" -- /usr/bin/quarkos-audit --static | tee "$CI_OUT/audit.txt" | tail -8
  grep -q ' 0 FAIL' "$CI_OUT/audit.txt" || { echo "the audit of the pushed image has failures"; return 1; }
}
gate quarkos-audit audit
finish
