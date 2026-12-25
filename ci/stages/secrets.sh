#!/bin/bash
# Secrets in the git history and in the tracked files, with two scanners that find different things:
# betterleaks and xgrep's secret rules.
# A finding of low confidence is only reported (the generic "key = value" rules: the installer's
# demo mode and the tests have made-up values).
# apk: python-3.14
# tools: github:betterleaks/betterleaks node npm:@mondoohq/xgrep
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
export XGREP_NO_UPDATE_CHECK=1

files() { git ls-files -z | xargs -0 betterleaks fs --no-banner --redact "$@"; }

gate xgrep-pin python3 ci/policy/tool-pins.py check npm:@mondoohq/xgrep
gate betterleaks-history betterleaks git --no-banner --redact --confidence=medium .
gate betterleaks-files files --confidence=medium
# the secret rules of xgrep, over every commit and the tree (--error-on: only a secret fails, not
# another kind of finding)
gate xgrep-secrets xgrep scan --no-dep-scan --no-telemetry --no-cache --history --category secrets --error-on category:secrets \
  --sarif --sarif-category xgrep-secrets -o "$CI_OUT/xgrep-secrets.sarif" .
report betterleaks-low-confidence bash -c 'betterleaks git --no-banner --redact --confidence=low . 2>&1 | tail -3'
finish
