#!/bin/bash
# Known vulnerabilities in the Go modules and the documentation's lock file. A high or critical one (CVSS 7 or more) fails; the rest is printed.
# shellcheck source=lib.sh
. "$(dirname "$0")/lib.sh"
need bash git jq osv-scanner libstdc++
LOCKS=(--lockfile control/go.mod --lockfile installer/go.mod --lockfile docs/pnpm-lock.yaml)
step "osv-scanner"
osv-scanner scan source "${LOCKS[@]}" || true
osv-scanner scan source "${LOCKS[@]}" --format json > /tmp/osv.json || true
jq -e '[.results[]?.packages[]?.groups[]? | select(((.max_severity | tonumber?) // 0) >= 7)] | length == 0' /tmp/osv.json > /dev/null \
  || { echo "a high or critical vulnerability is in the dependencies (or the osv-scanner output could not be read)"; exit 1; }
echo "deps: ok"
