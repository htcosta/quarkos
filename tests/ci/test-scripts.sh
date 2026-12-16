#!/bin/bash
# The shell scripts in system_files, against fake programs, and quarkos-recipes.
# shellcheck source=lib.sh
. "$(dirname "$0")/lib.sh"
need bash git python-3.14 coreutils findutils grep sed gawk diffutils util-linux jq libstdc++
export LC_ALL=C.UTF-8
step "tests/scripts.sh"
bash tests/scripts.sh
step "tests/recipes_test.py"
python3 tests/recipes_test.py > /dev/null
echo "test-scripts: ok"
