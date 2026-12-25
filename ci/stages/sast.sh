#!/bin/bash
# Static analysis of the code (SAST) with xgrep's built-in rules: no account, no upload. An ERROR
# (or HIGH, CRITICAL) finding fails; the lower ones are listed in the SARIF report (the Security tab
# on GitHub). A false positive gets an inline `# nosemgrep: <rule>` comment on its line, with the
# reason in a comment above it: xgrep ignores the marker when text follows the rule name.
# apk: python-3.14
# tools: node npm:@mondoohq/xgrep github:jqlang/jq
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
export XGREP_NO_UPDATE_CHECK=1

scan() {
  xgrep scan --no-dep-scan --no-telemetry --no-cache --sarif --sarif-category xgrep-sast -o "$CI_OUT/xgrep-sast.sarif" . > /dev/null || true
  jq -r '[.runs[].results[]] | "findings: \(length)  by level: \(group_by(.level) | map({(.[0].level): length}) | add // {})"' "$CI_OUT/xgrep-sast.sarif"
  jq -r '.runs[].results[] | select(.level == "error") | "\(.locations[0].physicalLocation.artifactLocation.uri):\(.locations[0].physicalLocation.region.startLine): \(.ruleId)"' \
    "$CI_OUT/xgrep-sast.sarif" | tee "$CI_OUT/sast-errors.txt" | annotate error
  [ ! -s "$CI_OUT/sast-errors.txt" ]
}
gate xgrep-pin python3 ci/policy/tool-pins.py check npm:@mondoohq/xgrep
gate xgrep scan
finish
