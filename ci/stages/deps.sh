#!/bin/bash
# Known vulnerabilities in the dependencies (Go modules, the docs' lock file), and the licences of
# the software that is shipped.
#   osv-scanner  every vulnerability in go.mod and pnpm-lock.yaml; CVSS 7 or more fails when a fixed
#     version exists (ci/policy/osv-gate.py), and is only listed when there is none
#   govulncheck  Go vulnerabilities whose vulnerable function the code really calls; any fails
#   syft, grant  the SBOM of the source tree (kept as a report) and its licences (reported)
#   tool-age     every tool pinned in mise.lock is at least ci/policy/release-age.toml days old
#   tool-signed-lists  the checksums of mise.lock agree with the signed lists of the projects that
#     publish one (ci/policy/tool-provenance.py)
# tools: github:google/osv-scanner go:golang.org/x/vuln/cmd/govulncheck github:anchore/syft github:anchore/grant go node
# apk: python3 gpg gpg-agent
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"

LOCKS=(--lockfile control/go.mod --lockfile installer/go.mod --lockfile docs/pnpm-lock.yaml)
osv() {
  osv-scanner scan source "${LOCKS[@]}" || true
  osv-scanner scan source "${LOCKS[@]}" --format json > "$CI_OUT/osv.json" || true
  python3 ci/policy/osv-gate.py "$CI_OUT/osv.json"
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
gate govulncheck-pin python3 ci/policy/tool-pins.py check go:golang.org/x/vuln/cmd/govulncheck
gate govulncheck govuln
gate tool-age python3 ci/policy/release-age.py tools
gate tool-signed-lists python3 ci/policy/tool-provenance.py signed-lists
report licences sbom
finish
