#!/bin/bash
# The command-line tools of the image: the newest release of each project that is old enough
# (ci/policy/release-age.toml) (build_files/tools/*.toml), verified, laid out as a root file system
# in tools-out/ (the Containerfile copies it into the image) with tools.lock.json, the list of what
# was taken and how it was checked.
# A failed check stops the stage, and so the build: nothing unverified is used.
# tools: github:sigstore/cosign github:jqlang/jq go
# apk: python-3.14 gpg
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
OUT="${TOOLS_OUT:-tools-out}"
rm -rf "$OUT"

fetch() { python3 build_files/fetch-tools.py --out "$OUT"; }
summary_table() {
  jq -r '.tools[] | "| \(.name) | \(.version) | \(.checked | split(",")[0] | split(";")[0]) |"' "$OUT/tools.lock.json"
}
fetch_verified() { install_sigsum && fetch; }
gate fetch-and-verify fetch_verified
if [ -f "$OUT/tools.lock.json" ]; then
  cp "$OUT/tools.lock.json" "$CI_OUT/tools.lock.json"
  # the build job gets the tree as one tar file (an artifact upload would lose the permissions of
  # the programs)
  tar -C "$OUT" -cf "$CI_OUT/tools-out.tar" .
  if [ -n "${GITHUB_STEP_SUMMARY:-}" ] && command -v jq > /dev/null; then
    { printf '\n| tool | version | checked |\n|---|---|---|\n'; summary_table; } >> "$GITHUB_STEP_SUMMARY"
  fi
fi
finish
