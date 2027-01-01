#!/bin/bash
# Lint: the Containerfile, the shell scripts, the workflows, Go, Python, YAML, TOML, spelling, and
# the repository's own rules.
# tools: github:koalaman/shellcheck github:mvdan/sh github:rhysd/actionlint github:zizmorcore/zizmor github:hadolint/hadolint github:golangci/golangci-lint github:astral-sh/ruff uv yamllint github:tamasfe/taplo github:crate-ci/typos go github:jqlang/jq
# apk: python-3.14
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"

# every tracked shell script: the ones with .sh, and the programs that have a shell shebang
# (system_files/usr/bin/quarkos and the like)
mapfile -t SHELLS < <(git ls-files -z | xargs -0 grep -l -I -E -m1 '^#!.*[/ ](ba)?sh( |$)' | sort -u)

# the programs and libraries that ship (system_files): the ones with a shell shebang and the ones
# that are only sourced and say so with a `# shellcheck shell=` line
# (not the recipes: a recipe holds its scripts as text, checked below as the scripts they are)
mapfile -t SHIPPED < <(git ls-files -z system_files | xargs -0 grep -l -I -E -m1 '^#!.*[/ ](ba)?sh( |$)|^# shellcheck shell=' | grep -v '^system_files/usr/share/quarkos/recipes/.*\.toml$' | sort -u)

step "gates: a failure stops the release"
gate hadolint hadolint --config ci/policy/hadolint.yaml Containerfile
gate shellcheck shellcheck -x -S warning --source-path=SCRIPTDIR build_files/*.sh ci/*.sh ci/stages/*.sh tests/*.sh
gate shellcheck-shipped shellcheck -x -S warning --source-path=SCRIPTDIR "${SHIPPED[@]}"
# the shell scripts that a recipe carries as text (its [support] files), written out and checked
recipe_scripts() {
  dir=$(mktemp -d)
  python3 -I - "$dir" system_files/usr/share/quarkos/recipes/*.toml << 'PY'
import os
import re
import sys
import tomllib

out = sys.argv[1]
for path in sys.argv[2:]:
    with open(path, "rb") as fh:
        recipe = tomllib.load(fh)
    for name, item in recipe.get("support", {}).items():
        text = item.get("text", "")
        if re.match(r"#!.*[/ ](ba)?sh( |$)", text.split("\n", 1)[0]):
            target = os.path.join(out, os.path.basename(path)[:-5] + "-" + name.replace("/", "-"))
            with open(target, "w", encoding="utf-8") as dst:
                dst.write(text)
PY
  files=$(ls "$dir")
  [ -n "$files" ] || { echo "no shell script in a recipe"; return 0; }
  echo "$files"
  (cd "$dir" && shellcheck -x -S warning ./*)
}
gate shellcheck-recipes recipe_scripts
gate actionlint actionlint
# a vulnerability a workflow could have, at "high" or worse; the lower ones are reported below
gate zizmor zizmor --no-progress --min-severity high .github
# the tools that mise.lock holds no checksum for are held to a pin (ci/policy/tool-pins.py)
gate tool-pins-lock python3 ci/policy/tool-pins.py lock
gate tool-pins-yamllint python3 ci/policy/tool-pins.py check yamllint
gate yamllint yamllint -c ci/policy/yamllint.yaml .github ci/policy
gate taplo taplo check mise.toml build_files/tools/*.toml ci/policy/release-age.toml ci/policy/tool-provenance.toml ci/policy/tool-pins.toml
gate typos typos --config ci/policy/typos.toml
gate comment-style python3 ci/policy/comment-style.py
gate release-age python3 ci/policy/release-age.py dependabot
gate tool-provenance python3 ci/policy/tool-provenance.py check
gate gofmt bash -c 'test -z "$(gofmt -l control installer)" || { gofmt -l control installer; exit 1; }'

rules() {
  echo "every workflow container is the Wolfi image pinned in ci/wolfi-image"
  want=$(cat ci/wolfi-image)
  if grep -h -o 'cgr.dev/chainguard/wolfi-base[^ ]*' .github/workflows/*.yml | grep -v -x -F "$want"; then
    echo "a workflow uses another Wolfi image than ci/wolfi-image: change them together"; return 1
  fi
  echo "no container image other than Wolfi in the workflows"
  if grep -n -E '^\s*(image|container):\s*[a-z]' .github/workflows/*.yml | grep -v 'cgr.dev/chainguard/wolfi-base' | grep -v -E 'container:\s*$'; then
    echo "a workflow container is not Wolfi"; return 1
  fi
  echo "the container policy is valid JSON"
  jq . system_files/etc/containers/policy.json > /dev/null
  echo "no em-dash in a tracked text file (AGENTS.md)"
  if git grep -nIF -- "$(printf '\342\200\224')"; then
    echo "an em-dash: write a comma, a colon or a period"; return 1
  fi
}
gate repository-rules rules

step "reports: not clean yet, listed so they can be fixed and then made gates"
report shellcheck-all shellcheck -x --source-path=SCRIPTDIR "${SHELLS[@]}"
report zizmor-all zizmor --no-progress --min-severity low .github
report shfmt shfmt -d -i 2 -ci "${SHELLS[@]}"
report golangci-lint bash -c 'for d in control installer; do (cd $d && golangci-lint run ./...) || r=1; done; exit ${r:-0}'
mapfile -t PY < <(git ls-files '*.py')
report ruff ruff check "${PY[@]}"
finish
