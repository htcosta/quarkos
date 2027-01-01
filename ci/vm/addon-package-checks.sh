#!/bin/bash
# The signed add-ons package on a booted image (ci/vm/run_addons.py, plan "package"). The host
# serves packages signed with a throwaway key and moves the tag "latest" between the phases.
#   bash addon-package-checks.sh trust PUBKEY   trust the test registry and key, take package 10
#   bash addon-package-checks.sh refused WHY    latest is a package that must not be taken
#   bash addon-package-checks.sh change         package 13: one shown and one root change
#   bash addon-package-checks.sh gone           package 14: an add-on is gone, one needs newer
#   bash addon-package-checks.sh after          after a reboot: the package is still in use
# shellcheck source=addon-lib.sh
. "$(dirname "$0")/addon-lib.sh"
phase="${1:?usage: addon-package-checks.sh trust|refused|change|gone|after}"
export QUARKOS_ADDONS_SOURCE=vmreg.test:5000/quarkos-addons:latest
serial() { python3 -I -c 'import json; print(json.load(open("'"${ROOT}"'/.package/state.json")).get("serial", ""))' 2> /dev/null; }
unit_text() { systemctl cat netbird.service; }
listed() { q list | grep -q "$1"; }

if [ "${phase}" = trust ]; then
  # installed from the image's own add-ons, before the machine knows of a package
  for n in netbird tailscale; do
    if out=$(timeout 900 quarkos addons install "${n}" --no-extension < /dev/null 2>&1); then ok "install ${n}"; else
      if echo "${out}" | offline; then echo "net: ${n}"; else bad "install ${n}" "failed"; fi
      echo "${out}" | tail -10 | log
    fi
  done
  check "no package without a key" test ! -e "${ROOT}/.package"
  echo '10.0.2.2 vmreg.test' >> /etc/hosts
  mkdir -p /etc/containers/registries.conf.d /etc/systemd/system/quarkos-addons-update.service.d
  printf '[[registry]]\nlocation = "vmreg.test:5000"\ninsecure = true\n' > /etc/containers/registries.conf.d/50-vmtest.conf
  cp "$2" /etc/pki/containers/quarkos-addons-cosign.pub
  printf '[Service]\nEnvironment=QUARKOS_ADDONS_SOURCE=%s\n' "${QUARKOS_ADDONS_SOURCE}" > /etc/systemd/system/quarkos-addons-update.service.d/50-vmtest.conf
  restorecon -R /etc/containers /etc/pki/containers /etc/hosts /etc/systemd/system
  systemctl daemon-reload
  q update 2>&1 | log
  equals "signed package taken" 10 "$(serial)"
  check "package adds an add-on" listed vmtest-tool
  if out=$(timeout 900 quarkos addons install vmtest-tool --no-extension < /dev/null 2>&1); then
    ok "install an add-on that only the package has"
    check "add-on of the package: verify" q verify vmtest-tool
    check "add-on of the package: runs" as_user "timeout 60 vmtest-tool --version"
  elif echo "${out}" | offline; then echo "net: vmtest-tool"; else
    bad "install an add-on that only the package has" "failed"
    echo "${out}" | tail -10 | log
  fi

elif [ "${phase}" = refused ]; then
  out=$(q update 2>&1)
  echo "${out}" | head -8 | log
  equals "$2 package is not taken" 10 "$(serial)"
  # refused for its own reason, not because the registry could not be reached
  why=signature
  [ "$2" = older ] && why='older than'
  if echo "${out}" | tr '\n' ' ' | tr -s ' ' | grep -qi "${why}"; then ok "$2 package: refused for its ${why}"; else bad "$2 package: refused for its ${why}" "another reason"; fi
  check "$2 package: the refusal is said" sh -c 'quarkos addons list < /dev/null | grep -q "last fetch of the add-ons failed"'
  check "$2 package: add-ons still listed" listed vmtest-tool

elif [ "${phase}" = change ]; then
  # the daily timer, with its own sandbox
  check "timer service runs" systemctl start quarkos-addons-update.service
  journalctl -b -u quarkos-addons-update.service --no-pager | tail -15 | log
  equals "newer package taken by the timer" 13 "$(serial)"
  equals "a shown change applies by itself" "Tailscale (vmtest)" "$(status_of tailscale title)"
  check "a root change waits: unit as before" sh -c '! systemctl cat netbird.service | grep -q VMTEST_MARK'
  check "a root change waits: it is said" sh -c 'grep -q "\"changed\": true" '"${ROOT}"'/updates.json'
  check "a root change: a manual update takes it" timeout 900 quarkos addons update netbird
  check "a root change is in the unit" sh -c 'systemctl cat netbird.service | grep -q VMTEST_MARK=13'
  check "netbird runs with the new unit" active netbird.service
  check "netbird verify" q verify netbird

elif [ "${phase}" = gone ]; then
  out=$(q update 2>&1)
  echo "${out}" | tail -12 | log
  equals "package without an add-on taken" 14 "$(serial)"
  if echo "${out}" | grep -q 'no longer in the add-ons package'; then ok "a removed add-on is said"; else bad "a removed add-on is said" "no such message"; fi
  check "a removed add-on stays installed" as_user "timeout 60 vmtest-tool --version"
  # a development build has no release version and asks for none: the test gives it one
  printf 'IMAGE_VERSION=20270101.0\n' > /tmp/os-release
  out=$(QUARKOS_OS_RELEASE=/tmp/os-release q install vmtest-future --no-extension 2>&1)
  if echo "${out}" | grep -q 'needs quarkos 99999999.0'; then ok "an add-on for a newer system is refused"; else
    bad "an add-on for a newer system is refused" "no such message"
    echo "${out}" | tail -6 | log
  fi
  check "remove the removed add-on" q remove vmtest-tool --purge
  no_denials "package no SELinux denials"

else
  equals "after reboot: package in use" 14 "$(serial)"
  equals "after reboot: title from the package" "Tailscale (vmtest)" "$(status_of tailscale title)"
  check "after reboot: unit from the package" sh -c 'systemctl cat netbird.service | grep -q VMTEST_MARK=13'
  check "after reboot: tailscale verify" q verify tailscale
  no_denials "after reboot no SELinux denials"
fi
echo "done: ${phase}"
