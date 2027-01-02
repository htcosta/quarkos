# shellcheck shell=bash
# Helpers of the add-on checks that run in the virtual machine. A check prints one line, which
# ci/vm/run_addons.py reads: "ok: name", "FAIL: name: detail", "net: name" for a vendor server
# that did not answer, and "done: phase" as the last line of a phase.
set -u
export LANG=C
ROOT=/var/lib/quarkos/addons
TESTUSER=vmuser
ok() { echo "ok: $1"; }
bad() { echo "FAIL: $1: ${2:-}"; }
log() { sed 's/^/log: /'; }
check() { # check NAME command...: passes when the command does
  local name=$1 out rc
  shift
  # a command that reads its input would eat the list a loop reads from
  out=$("$@" < /dev/null 2>&1)
  rc=$?
  if [ "${rc}" = 0 ]; then ok "${name}"; else
    bad "${name}" "exit ${rc}"
    printf '%s\n' "${out}" | tail -8 | log
  fi
}
# a check that asks a server outside: no answer, or GitHub's limit, is a note and not a failure
reaching() { # reaching NAME command...
  local name=$1 out rc
  shift
  out=$("$@" < /dev/null 2>&1)
  rc=$?
  if [ "${rc}" = 0 ]; then
    ok "${name}"
  elif printf '%s\n' "${out}" | offline; then
    echo "net: ${name}"
  else
    bad "${name}" "exit ${rc}"
    printf '%s\n' "${out}" | tail -8 | log
  fi
}
equals() { # equals NAME wanted got
  if [ "$2" = "$3" ]; then ok "$1"; else bad "$1" "is '$3', not '$2'"; fi
}
# questions are not asked: stdin is not a terminal
q() { quarkos addons "$@" < /dev/null; }
# also GitHub's limit for callers without a token, which the shared addresses of CI machines reach
offline() { grep -qiE 'urlopen|timed out|timeout|temporary failure|name resolution|unreachable|connection|HTTP Error 5|rate limit'; }
state_of() { # state_of NAME KEY: a value of state.json, empty when there is none
  python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1])).get(sys.argv[2], ""))' "${ROOT}/$1/state.json" "$2" 2> /dev/null
}
status_of() { # status_of NAME KEY: what quarkos addons status says
  q status --json | python3 -I -c 'import json,sys; r=[x for x in json.load(sys.stdin) if x["name"]==sys.argv[1]]; print(r[0][sys.argv[2]] if r else "")' "$1" "$2"
}
# the command is a string that a check writes itself: nothing from outside reaches it
as_user() {
  id "${TESTUSER}" > /dev/null 2>&1 || useradd -m -G wheel "${TESTUSER}"
  runuser -l "${TESTUSER}" -s /bin/bash -c "$1" < /dev/null # nosemgrep: bash-untrusted-command-execution
}
active() { # waits: a service that was just started may still be starting
  for _ in $(seq 1 20); do
    systemctl is-active --quiet "$1" && return 0
    sleep 1
  done
  systemctl status "$1" --no-pager 2>&1 | tail -15
  return 1
}
unit_of() { # the service of an add-on, empty for a program without one
  case "$1" in netbird) echo netbird.service ;; tailscale) echo tailscaled.service ;; twingate) echo twingate.service ;; esac
}
command_of() { # a command that every add-on's program answers, empty when it has none
  case "$1" in
    1password-cli) echo "op --version" ;;
    bitwarden-cli) echo "bw --version" ;;
    proton-pass-cli) echo "pass-cli --version" ;;
    netbird) echo "netbird version" ;;
    tailscale) echo "tailscale version" ;;
    twingate) echo "twingate --version" ;;
  esac
}
runs() { # runs PREFIX NAME: its command answers for an ordinary user
  local cmd
  cmd=$(command_of "$2")
  [ -z "${cmd}" ] || check "$1 $2 command runs" as_user "timeout 60 ${cmd}"
}
# systemd before 262.3 writes /run/systemd/default-hostname with the wrong label, and Fedora's
# policy then refuses systemd-hostnamed its removal (#170)
hostname_label_bug() { [ "$(printf '%s\n' "$(rpm -q --qf '%{VERSION}' systemd)" 262.3 | sort -V | head -1)" != 262.3 ]; }
no_denials() { # no_denials NAME [SINCE]: nothing was refused by SELinux in this boot
  local all denied known='^$' # no line of the journal is empty: nothing is known
  # not an add-on's doing, so it is only logged, and only while the booted system has that systemd
  hostname_label_bug && known='denied  *{ unlink } .*comm="systemd-hostnam" name="default-hostname"'
  all=$(journalctl -b --no-pager ${2:+--since "$2"} 2> /dev/null | grep 'avc:  *denied' | grep 'permissive=0')
  denied=$(printf '%s' "${all}" | grep -v "${known}")
  printf '%s' "${all}" | grep -q "${known}" && echo "log: known denial: systemd-hostnamed, default-hostname"
  if [ -z "${denied}" ]; then ok "$1"; else
    bad "$1" "$(printf '%s\n' "${denied}" | grep -c .) denials"
    printf '%s\n' "${denied}" | sed 's/.*avc: */avc: /; s/ pid=[0-9]*//; s/ ino=[0-9]*//' | sort -u | head -20 | log
  fi
}
audit_passes() { # after no_denials: the audit itself tries what must be refused
  local out
  out=$(quarkos check audit --plain 2>&1)
  if echo "${out}" | grep -q '^  FAIL'; then
    bad "$1" "$(echo "${out}" | grep -c '^  FAIL') FAIL lines"
    echo "${out}" | grep '^  FAIL' | head -10 | log
  else
    ok "$1"
  fi
}
twingate_checks() { # twingate_checks PREFIX: the add-on that asks most of the system
  local got n
  got=$(systemctl show twingate.service -p DropInPaths --value | tr ' ' '\n' | sed -n 's|.*/\(.*\)\.conf$|\1|p' \
    | grep -E '^quarkos-(dns|firewall|setup)$' | sort | tr '\n' ' ' | sed 's/ $//')
  equals "$1 twingate drop-ins" "quarkos-dns quarkos-firewall quarkos-setup" "${got}"
  systemctl start --no-block twingate.service > /dev/null 2>&1
  sleep 10
  check "$1 twingate DNS helper runs" systemctl is-active quarkos-twingate-dns.service
  equals "$1 twingate mount namespace" 0 "$(journalctl -b -u twingate.service --no-pager | grep -c NAMESPACE)"
  # without an account twingated ends at once: systemd has to wait RestartSec=30s between tries
  n=$(systemctl show twingate.service -p NRestarts --value)
  if [ "${n:-0}" -le 3 ]; then ok "$1 twingate no restart loop"; else bad "$1 twingate no restart loop" "${n} restarts"; fi
}
# fonts_seen [PATH]: fontconfig lists the CJK font of extra-fonts, from below a folder named PATH
fonts_seen() { as_user "fc-list : family file" | grep -q "${1:-}extra-fonts/.*NotoSansCJK"; }
tailscale_kept() { grep -q '"InstallUpdates": "never"' /etc/tailscale/syspolicy.json 2> /dev/null; }
# the 1Password app's program has the label that gives it a domain with a user namespace
app_labelled() { ls -Z "${ROOT}/1password/current/app/1password" | grep -q quarkos_addonapp_exec_t; }
