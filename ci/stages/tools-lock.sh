#!/bin/bash
# Are the locked releases of the fetched tools (build_files/tools.lock.toml) behind? Takes the
# newest release of each that is old enough, verifies it as a build does, and rewrites the lock. The
# workflow turns a change into a pull request: a person decides what an image is built from.
# tools: github:sigstore/cosign github:cli/cli go
# apk: python-3.14 gpg
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
update() { install_sigsum && python3 build_files/fetch-tools.py --update-lock; }
gate update-lock update
cp build_files/tools.lock.toml "$CI_OUT/tools.lock.toml"
finish
