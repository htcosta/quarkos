#!/bin/bash
# quarkos-control and quarkos-install: vet and unit tests.
# shellcheck source=lib.sh
. "$(dirname "$0")/lib.sh"
need bash git go-1.27 libstdc++
step "quarkos-control"
(cd control && go vet ./... && go test ./...)
step "quarkos-install"
(cd installer && go vet ./... && go test ./...)
echo "test-go: ok"
