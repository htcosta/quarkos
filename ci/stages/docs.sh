#!/bin/bash
# The documentation site builds: no broken link, no missing page. The result is docs/dist (the
# pipeline publishes it from main).
# tools: node pnpm
# apk: python-3.14
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
gate build bash -c 'python3 design/gen-theme.py && cd docs && pnpm install --frozen-lockfile && pnpm build'
finish
