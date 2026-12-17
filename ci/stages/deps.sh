#!/bin/bash
# Known vulnerabilities in the dependencies (Go modules, the docs' lock file), and the licences of
# the software that is shipped.
#   osv-scanner  every vulnerability in go.mod and pnpm-lock.yaml; CVSS 7 or more fails
#   govulncheck  Go vulnerabilities whose vulnerable function the code really calls; any fails
#   syft, grant  the SBOM of the source tree (kept as a report) and its licences (reported)
# tools: osv-scanner go:golang.org/x/vuln/cmd/govulncheck syft github:anchore/grant go jq
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"

LOCKS=(--lockfile control/go.mod --lockfile installer/go.mod --lockfile docs/pnpm-lock.yaml)
osv() {
  osv-scanner scan source "${LOCKS[@]}" || true
  osv-scanner scan source "${LOCKS[@]}" --format json > "$CI_OUT/osv.json" || true
  jq -e '[.results[]?.packages[]?.groups[]? | select(((.max_severity | tonumber?) // 0) >= 7)] | length == 0' "$CI_OUT/osv.json" > /dev/null \
    || { echo "a high or critical vulnerability is in the dependencies (or the osv-scanner output could not be read)"; return 1; }
}
govuln() { local rc=0 d; for d in control installer; do echo "-- $d"; (cd "$d" && govulncheck ./...) || rc=1; done; return $rc; }
# the full list of packages without a licence is long: it goes to ci-out/grant-source.txt, the log
# gets the end of it
sbom() {
  syft dir:. --exclude './ci-out' --exclude './docs/node_modules' -o "cyclonedx-json=$CI_OUT/source.cdx.json" -q
  grant check "$CI_OUT/source.cdx.json" > "$CI_OUT/grant-source.txt" 2>&1 || true
  tail -n 12 "$CI_OUT/grant-source.txt"
  grep -c . "$CI_OUT/grant-source.txt" | sed 's/^/lines of the licence report: /'
}

gate osv-scanner osv
gate govulncheck govuln
report licences sbom
finish
