#!/bin/bash
# The shell scripts in system_files, against fake programs, and quarkos-vpn.
# tools: jq
# apk: python-3.14 gpg gpg-agent coreutils findutils grep sed gawk diffutils util-linux
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
gate scripts bash tests/test_scripts.sh
gate vpn bash -c 'python3 tests/test_vpn.py > /dev/null'
gate fetch-tools bash -c 'python3 tests/test_fetch_tools.py > /dev/null'
finish
