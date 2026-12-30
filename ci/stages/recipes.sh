#!/bin/bash
# Does every recipe still install? The software that is not in the image (VPN clients, password
# manager CLIs) comes from the vendors' own download servers, so a vendor that renames a file,
# rotates a signing key or moves a repository breaks the install on every machine, and nothing in
# the image build would show it. This installs each recipe of the image with `quarkos recipes
# install`, as a test (no root, no systemd, a scratch folder), exactly as a machine does it: the
# download, the signature or checksum, the layout of the files. Then `verify`, and the program of
# the recipe is run once. The names of the recipes that did not install go to
# ci-out/recipes-failed.md, which the workflow turns into an issue.
#   ci/run.sh recipes
# apk: python3 gpg gpg-agent gpgv rpm
# tools: github:cli/cli github:anchore/grype
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
share="$PWD/system_files/usr/share/quarkos"
scratch=$(mktemp -d)
export QUARKOS_SHARE="$share" QUARKOS_RECIPES_DIRS="$share/recipes" QUARKOS_RECIPES_ROOT="$scratch/var" \
  QUARKOS_RECIPES_ETC="$scratch/etc" QUARKOS_RECIPES_NO_SYSTEMCTL=1 NO_COLOR=1
rq() { python3 -I system_files/usr/libexec/quarkos/cmd/recipes "$@"; }
links_of() { python3 -I -c 'import sys, tomllib; print(*tomllib.load(open(sys.argv[1], "rb")).get("links", {}))' "$1"; }
rm -f "$CI_OUT/recipes-failed.md"
failed() { printf -- '- **%s**: %s\n' "$1" "$2" >> "$CI_OUT/recipes-failed.md"; }
one() {
  local name=$1 cmd bin
  if ! rq install "$name"; then failed "$name" "the install failed"; return 1; fi
  if ! rq verify "$name"; then failed "$name" "the files are not as they were installed"; return 1; fi
  for cmd in $(links_of "$share/recipes/$name.toml"); do
    bin="$QUARKOS_RECIPES_ROOT/bin/$cmd"
    if [ ! -x "$bin" ]; then failed "$name" "the command $cmd is not where the recipe says"; return 1; fi
    # not every program answers --version: only noted, the install and the signature are the test
    # (the status of a pipe is head's: the program's own status is asked first)
    if out=$(timeout 20 "$bin" --version 2>&1); then printf '%s\n' "$out" | head -n 3; else echo "$cmd did not answer --version (noted, not a failure)"; fi
  done
}
for file in "$share"/recipes/*.toml; do
  name=$(basename "$file" .toml)
  gate "$name" one "$name"
done
# The software that was installed is not in the image, so the image scan never sees it: grype reads
# what the recipes put in the scratch folder, and the report names the Critical and High findings
# that have a fix, for each recipe. A report: the vendor ships the program, so what can be done is
# to update the recipe (quarkos recipes update fetches the newest release) or tell the vendor.
export GRYPE_DB_CACHE_DIR="${GRYPE_DB_CACHE_DIR:-$HOME/.cache/grype}"
scan() {
  local names=() file
  # a Brave extension puts no file on disk, so it has no row
  for file in "$share"/recipes/*.toml; do
    if grep -q '^\[source\]' "$file"; then names+=("$(basename "$file" .toml)"); fi
  done
  grype "dir:$QUARKOS_RECIPES_ROOT" -o "json=$CI_OUT/recipes-grype.json" -q
  python3 ci/policy/recipes-summary.py "$CI_OUT/recipes-grype.json" "$QUARKOS_RECIPES_ROOT" "${names[@]}" > "$CI_OUT/recipes-scan.md"
  cat "$CI_OUT/recipes-scan.md"
  if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
    { printf '\n### Known vulnerabilities in the installed software\n\n'; cat "$CI_OUT/recipes-scan.md"; } >> "$GITHUB_STEP_SUMMARY"
  fi
}
report vulnerabilities scan
finish
