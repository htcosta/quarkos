# shellcheck shell=bash
# Reading the KEY=VALUE files that quarkos programs write for each other (os-status, the motd state
# and the health memory). Source it, then call:
#
#   kv_in FILE KEY    the value of the first KEY=VALUE line of FILE; empty when the file or the key
#                     is missing
#   num VALUE         VALUE when it is only digits, else 0 (a value from a file is never trusted
#                     in an arithmetic or a comparison)
kv_in() { sed -n "s/^$2=//p" "$1" 2> /dev/null | head -n1; }
num() { case "${1:-}" in '' | *[!0-9]*) echo 0 ;; *) echo "$1" ;; esac; }
