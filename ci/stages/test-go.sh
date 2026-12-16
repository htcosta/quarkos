#!/bin/bash
# quarkos-control and quarkos-install: vet and unit tests.
# tools: go
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
gate control bash -c 'cd control && go vet ./... && go test ./...'
gate installer bash -c 'cd installer && go vet ./... && go test ./...'
finish
