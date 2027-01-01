#!/bin/bash
# Does an add-on work on the booted image: Twingate is installed from its vendor, as a person would,
# and looked at. It is the add-on that asks most of the system: a root service with drop-ins and a
# second unit of its own, scripts, and libraries. Prints key=value lines.
#   bash addon-checks.sh install   installs, checks, then makes the install look as an older
#                                  quarkos left it (none of the add-on's own units and scripts)
#   bash addon-checks.sh after     after a reboot: the add-on's own files are back and in use
# No account is signed in: a made-up network lets the service start, not connect.
set -u
export LANG=C
phase="${1:?usage: addon-checks.sh install|after}"
dir=/var/lib/quarkos/addons/twingate
loader=/lib64/ld-linux-x86-64.so.2
say() { echo "$1=$2"; }
yes_no() { if "$@" > /dev/null 2>&1; then echo yes; else echo no; fi; }
dropins() { # the drop-ins of the add-on that systemd has loaded, as names
  systemctl show twingate.service -p DropInPaths --value | tr ' ' '\n' | sed -n 's|.*/\(.*\)\.conf$|\1|p' \
    | grep -E '^quarkos-(dns|firewall|setup)$' | sort | tr '\n' ' ' | sed 's/ $//'
}
denied() { journalctl -b --no-pager 2> /dev/null | grep 'avc:  *denied' | grep 'permissive=0'; }
denials() { # the count, and each different one as a line of the log
  say denials "$(denied | grep -c .)"
  denied | sed 's/.*avc: */avc: /; s/ pid=[0-9]*//; s/ ino=[0-9]*//' | sort -u | head -20 | sed 's/^/log: /'
}
status_answers() { # the add-on's own status check ran and answered
  quarkos addons status --json | python3 -c 'import json,sys; r=[x for x in json.load(sys.stdin) if x["name"]=="twingate"][0]; sys.exit("status check" in r["detail"] or "files missing" in r["detail"])'
}
service_checks() {
  local n
  say dropins "$(dropins)"
  say status_check "$(yes_no status_answers)"
  say dns_unit_loaded "$(systemctl show quarkos-twingate-dns.service -p LoadState --value)"
  systemctl start --no-block twingate.service > /dev/null 2>&1
  sleep 10
  say service_state "$(systemctl is-active twingate.service)"
  # a mount namespace that cannot be set up (a missing folder to bind) fails at step NAMESPACE
  say namespace_errors "$(journalctl -b -u twingate.service --no-pager | grep -c 'NAMESPACE')"
  say dns_unit_state "$(systemctl is-active quarkos-twingate-dns.service)"
  # without an account twingated ends at once: systemd has to wait RestartSec=30s between tries
  n=$(systemctl show twingate.service -p NRestarts --value)
  if [ "${n:-0}" -le 2 ]; then say restart_loop no; else say restart_loop "yes, ${n} in 10s"; fi
  say fwshim_bound "$(yes_no sh -c 'systemctl show twingate.service -p BindReadOnlyPaths --value | grep -q support/fwshim:/usr/local/sbin')"
  say fwshim_says "$("${dir}/current/support/fwshim/firewall-cmd" --state 2>&1 | head -1)"
}

if [ "${phase}" = install ]; then
  out=$(timeout 900 quarkos addons install twingate 2>&1)
  rc=$?
  echo "${out}" > /var/tmp/addon-install.log
  if [ "${rc}" != 0 ]; then
    # the vendor's server not answering says nothing about the image
    if echo "${out}" | grep -q -i -E 'urlopen|timed out|timeout|temporary failure|name resolution|unreachable|connection|HTTP Error 5'; then
      say install network
    else
      say install failed
    fi
    echo "${out}" | tail -15 | sed 's/^/log: /'
    exit 0
  fi
  say install ok
  missing=""
  for f in current/bin/twingate-classic current/bin/twingate-notifier current/sbin/twingated; do
    missing="${missing}$("${loader}" --list "${dir}/${f}" 2>&1 | grep -c 'not found')"
  done
  say libraries_missing "${missing}"
  say command_runs "$(yes_no /var/lib/quarkos/addons/bin/twingate --version)"
  say image_link_twingated "$(yes_no test -x /usr/bin/twingated)"
  say image_link_notifier "$(yes_no test -x /usr/bin/twingate-notifier)"
  mkdir -p /tmp/usergen
  sh /usr/lib/systemd/user-generators/quarkos-addons-user-generator /tmp/usergen
  say notifier_wanted "$(yes_no test -L /tmp/usergen/sway-session.target.wants/twingate-desktop-notifier.service)"
  say boot_on "$(yes_no quarkos addons boot twingate on)"
  # any text lets the service start (its drop-in quarkos-setup waits for a set up network)
  echo '{"network":"quarkos-vmtest"}' > /etc/twingate/network.conf
  service_checks
  say verify "$(yes_no quarkos addons verify twingate)"
  # before the audit, which itself tries what must be refused (a user namespace, an AF_ALG socket)
  denials
  out=$(quarkos check audit --plain 2>&1)
  say audit_fail "$(echo "${out}" | grep -c '^  FAIL')"
  echo "${out}" | grep '^  FAIL' | head -10 | sed 's/^/log: /'
  # as a quarkos from before the add-on carried these left an install
  rm -f "${dir}"/unit/twingate.service.d/quarkos-*.conf
  rm -rf "${dir}"/units "${dir}"/user-units "${dir}"/current/support
  sed -i '/  support\//d' "${dir}"/current/manifest.sha256
  say old_layout "$(yes_no test ! -e "${dir}/units")"
else
  # a unit that never ran says "success" too: the time its program started tells the two apart
  started=$(systemctl show quarkos-addons-boot.service -p ExecMainStartTimestampMonotonic --value)
  if [ "${started:-0}" = 0 ]; then
    say boot_sync "did not run"
  else
    say boot_sync "$(systemctl show quarkos-addons-boot.service -p ExecMainStatus --value)"
  fi
  say support_back "$(yes_no test -x "${dir}/current/support/twingate-dns")"
  service_checks
  say verify "$(yes_no quarkos addons verify twingate)"
  say update_runs "$(yes_no timeout 600 quarkos addons update twingate)"
  denials
  systemctl stop twingate.service > /dev/null 2>&1
  say removed "$(yes_no quarkos addons remove twingate --purge)"
  systemctl daemon-reload
  say left_behind "$(find "${dir}" /etc/twingate 2> /dev/null | wc -l)"
  say unit_gone "$(systemctl show twingate.service -p LoadState --value)"
fi
