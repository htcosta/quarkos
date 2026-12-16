#!/bin/bash
# Lint: the workflows, the build scripts, Go formatting, the container policy, secrets in the history.
# shellcheck source=lib.sh
. "$(dirname "$0")/lib.sh"
need bash git go-1.27 python-3.14 py3-pip actionlint gitleaks jq libstdc++
step "the workflows (actionlint)"
actionlint
step "the workflows (zizmor: security problems in GitHub Actions)"
python3 -m venv /tmp/venv-lint
/tmp/venv-lint/bin/pip install --quiet shellcheck-py==0.11.0.1 zizmor==1.33.1
# a vulnerability a workflow could have, at "high" or worse; unpinned actions are reported by Dependabot and listed in the docs
/tmp/venv-lint/bin/zizmor --no-progress --min-severity high .github
step "the build scripts and the pipeline scripts (shellcheck)"
/tmp/venv-lint/bin/shellcheck -x --source-path=SCRIPTDIR build_files/*.sh tests/ci/*.sh
step "Go formatting"
test -z "$(gofmt -l control installer)" || { gofmt -l control installer; exit 1; }
step "every workflow container is the Wolfi image pinned in tests/ci/wolfi-image"
want=$(cat tests/ci/wolfi-image)
if grep -h -o 'cgr.dev/chainguard/wolfi-base[^ ]*' .github/workflows/*.yml | grep -v -x -F "$want"; then
  echo "a workflow uses another Wolfi image than tests/ci/wolfi-image: change them together"; exit 1
fi
step "the container policy is valid JSON"
jq . system_files/etc/containers/policy.json > /dev/null
step "no secret in the history (gitleaks)"
git config --global --add safe.directory "$PWD"
if [ -d .git ]; then gitleaks git --redact --no-banner .; else gitleaks dir --redact --no-banner .; fi
echo "lint: ok"
