#!/bin/bash
# The shell scripts in system_files, against fake programs, and quarkos-vpn.
# tools: jq
# apk: python-3.14 coreutils findutils grep sed gawk diffutils util-linux
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
gate scripts bash tests/scripts.sh
gate vpn bash -c 'python3 tests/vpn_test.py > /dev/null'
gate fetch-tools bash -c 'python3 tests/fetch_tools_test.py > /dev/null'
finish
