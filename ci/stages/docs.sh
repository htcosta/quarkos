#!/bin/bash
# The documentation site builds, and every internal link and anchor of it resolves (the site build
# does not check links: tests/test_docs_links.py does), and the page of the accepted scan findings
# names the findings of ci/policy/grype.yaml. The result is docs/dist.
# tools: node github:pnpm/pnpm
# apk: python-3.14
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
gate links python3 tests/test_docs_links.py
gate known-findings python3 tests/test_known_findings.py
gate build bash -c 'python3 design/gen-theme.py && cd docs && pnpm install --frozen-lockfile && pnpm build'
finish
