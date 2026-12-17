#!/bin/bash
# walk.sh BINARY: drives quarkos-control in tmux against the fake tools in testdata/fakes and prints
# the screen after each step.
set -u
BIN=${1:-/tmp/quarkos-control}; HERE=$(cd "$(dirname "$0")" && pwd)
export FAKE_DIR=$(mktemp -d) HOME=$(mktemp -d); export PATH=$HERE/fakes:$PATH
T="tmux -L ctlwalk -f /dev/null"; S=ctlwalk; $T kill-server 2>/dev/null
$T new-session -d -s $S -x 110 -y 30 "env PATH=$PATH FAKE_DIR=$FAKE_DIR HOME=$HOME TERM=xterm-256color $BIN ${2:-wifi}"
key() { $T send-keys -t $S "$@"; sleep ${WAIT:-0.6}; }
snap() { echo "=== $1"; $T capture-pane -p -t $S | sed -e 's/[[:space:]]*$//' | sed -e :a -e '/^\n*$/{$d;N;ba' -e '}'; }
sleep 2
. "$HERE/steps.sh"
$T kill-server 2>/dev/null
echo "--- FAKE_DIR=$FAKE_DIR HOME=$HOME"; echo "--- calls:"; cat $FAKE_DIR/calls.log | grep -v " list\| status\|get_outputs" | head -40
echo "--- state:"; cat $HOME/.local/state/quarkos/control/state.json 2>/dev/null; echo "--- sway include:"; cat $HOME/.config/sway/config.d/50-quarkos-outputs.conf 2>/dev/null
