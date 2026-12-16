#!/bin/bash
# The documentation site builds: no broken link, no missing page.
# shellcheck source=lib.sh
. "$(dirname "$0")/lib.sh"
need bash git nodejs-24 pnpm-12 python-3.14 libstdc++
step "docs build"
python3 design/gen-theme.py
(cd docs && pnpm install --frozen-lockfile && pnpm build)
echo "docs: ok"
