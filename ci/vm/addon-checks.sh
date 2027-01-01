#!/bin/bash
# Every add-on on a booted image, installed from its vendor as a person would (ci/vm/run_addons.py,
# plan "all"). No account is signed in, so a VPN starts and asks for a login.
#   bash addon-checks.sh install     install all of them and look at each
#   bash addon-checks.sh after       after a reboot: still there and running
#   bash addon-checks.sh lifecycle   update from an older version, and an update that does not start
#   bash addon-checks.sh remove      remove all of them: nothing is left
# shellcheck source=addon-lib.sh
. "$(dirname "$0")/addon-lib.sh"
phase="${1:?usage: addon-checks.sh install|after|lifecycle|remove}"
NAMES=$(ls /usr/share/quarkos/addons)
POLICY=/etc/brave/policies/managed/50-quarkos-extensions.json
saved=/var/tmp/addon-versions

# the daily timer must not update between the steps of a phase
systemctl stop quarkos-addons-update.timer quarkos-addons-update.service > /dev/null 2>&1
installed() { [ -f "${ROOT}/$1/state.json" ]; }
has_extension() { grep -q '^\[extension\]' "/usr/share/quarkos/addons/$1/addon.toml"; }
policy_ids() { python3 -I -c 'import json,sys; print(len(json.load(open(sys.argv[1]))["ExtensionInstallForcelist"]))' "${POLICY}" 2> /dev/null || echo 0; }
extension_ids() { # extension_ids [NAME-TO-LEAVE-OUT]: how many the installed add-ons ask for
  local n
  for n in ${NAMES}; do
    [ "${n}" != "${1:-}" ] && installed "${n}" && sed -n '/^\[extension\]/,$s/^id = //p' "/usr/share/quarkos/addons/${n}/addon.toml"
  done | sort -u | grep -c .
}
fonts_seen() { as_user "fc-list : family file" | grep -q "${ROOT}/.fonts/extra-fonts/.*NotoSansCJK"; }
labels_right() {
  local wrong
  wrong=$(restorecon -n -v -R "${ROOT}" 2>&1)
  [ -z "${wrong}" ] || { echo "${wrong}" | head -8; return 1; }
}

look() { # look PREFIX: what holds for installed add-ons, after the install and after a reboot
  local n u
  for n in ${NAMES}; do
    installed "${n}" || continue
    check "$1 ${n} verify" q verify "${n}"
    runs "$1" "${n}"
  done
  if installed 1password; then
    check "$1 1password SELinux type" sh -c "ls -Z ${ROOT}/1password/current/app/1password | grep -q quarkos_onepassword_exec_t"
    check "$1 op-ssh-sign is a command" test -x "${ROOT}/bin/op-ssh-sign"
  fi
  installed extra-fonts && check "$1 extra fonts are seen" fonts_seen
  installed tailscale && check "$1 Tailscale may not update itself" grep -q '"InstallUpdates": "never"' /etc/tailscale/syspolicy.json
  check "$1 SELinux labels" labels_right
  equals "$1 extensions in the Brave policy" "$(extension_ids)" "$(policy_ids)"
  for n in netbird tailscale; do
    installed "${n}" || continue
    u=$(unit_of "${n}")
    check "$1 ${n} service runs" active "${u}"
    # the daemon's own answer, through the status check of the add-on
    case "$(status_of "${n}" state)" in
      attention | disconnected) ok "$1 ${n} status asks for a login" ;;
      *) bad "$1 ${n} status asks for a login" "$(status_of "${n}" state): $(status_of "${n}" detail)" ;;
    esac
    check "$1 ${n} daemon answers" sh -c "! quarkos addons status < /dev/null | grep -q 'daemon not answering'"
  done
  installed twingate && twingate_checks "$1"
}

if [ "${phase}" = install ]; then
  id "${TESTUSER}" > /dev/null 2>&1 || useradd -m -G wheel "${TESTUSER}"
  echo "${TESTUSER}:Vm-test-pass-42" | chpasswd
  # what the add-ons are refused, not the making of the test user (chpasswd maps huge pages)
  sleep 2
  since="@$(date +%s)"
  for n in ${NAMES}; do
    flag=--no-extension
    has_extension "${n}" && flag=--extension
    if out=$(timeout 900 quarkos addons install "${n}" "${flag}" < /dev/null 2>&1); then
      ok "install ${n}"
    elif echo "${out}" | offline; then
      echo "net: ${n}"
    else
      bad "install ${n}" "failed"
      echo "${out}" | tail -15 | log
    fi
  done
  # a VPN client does not start at boot until you turn that on
  for n in netbird tailscale twingate; do
    installed "${n}" || continue
    equals "install ${n} is off at boot" False "$(state_of "${n}" enabled)"
    check "install ${n} boot on" q boot "${n}" on
  done
  # any text lets Twingate start (its drop-in quarkos-setup waits for a set up network)
  installed twingate && echo '{"network":"quarkos-vmtest"}' > /etc/twingate/network.conf
  installed bitwarden-cli && check "install auto-update on" q auto bitwarden-cli on
  for n in ${NAMES}; do installed "${n}" && echo "${n} $(state_of "${n}" version)"; done > "${saved}"
  log < "${saved}"
  look install
  no_denials "install no SELinux denials" "${since}"
  audit_passes "install audit"

elif [ "${phase}" = after ]; then
  while read -r n v; do equals "after reboot ${n} version" "${v}" "$(state_of "${n}" version)"; done < "${saved}"
  started=$(systemctl show quarkos-addons-boot.service -p ExecMainStartTimestampMonotonic --value)
  if [ "${started:-0}" = 0 ]; then bad "after reboot boot service" "did not run"; else
    equals "after reboot boot service" 0 "$(systemctl show quarkos-addons-boot.service -p ExecMainStatus --value)"
  fi
  installed bitwarden-cli && equals "after reboot auto-update kept" True "$(state_of bitwarden-cli auto)"
  look "after reboot"
  no_denials "after reboot no SELinux denials"

elif [ "${phase}" = lifecycle ]; then
  older() { # older NAME: make the installed release look like an older one, so a newer one exists
    local d="${ROOT}/$1" v
    v=$(state_of "$1" version)
    mv "${d}/versions/${v}" "${d}/versions/0.0.1"
    ln -sfn versions/0.0.1 "${d}/current"
    python3 -I -c 'import json,sys; p=sys.argv[1]; s=json.load(open(p)); s.update(version="0.0.1", versions=["0.0.1"]); json.dump(s, open(p, "w"))' "${d}/state.json"
  }
  kept() { ls "${ROOT}/$1/versions" | tr '\n' ' ' | sed 's/ $//'; }
  while read -r n v; do
    older "${n}"
    u=$(unit_of "${n}")
    [ -n "${u}" ] && systemctl restart --no-block "${u}" && sleep 3
    if out=$(timeout 900 quarkos addons update "${n}" < /dev/null 2>&1); then
      ok "update ${n}"
    elif echo "${out}" | offline; then
      echo "net: ${n}"
      continue
    else
      bad "update ${n}" "failed"
      echo "${out}" | tail -8 | log
    fi
    now=$(state_of "${n}" version)
    if [ "${now}" != 0.0.1 ]; then ok "update ${n} to the newest"; else bad "update ${n} to the newest" "still 0.0.1"; fi
    equals "update ${n} keeps only the new version" "${now}" "$(kept "${n}")"
    check "update ${n} verify" q verify "${n}"
    runs update "${n}"
    case "${n}" in netbird | tailscale) check "update ${n} service runs" active "${u}" ;; esac
  done < "${saved}"

  # a release whose service does not start is undone, and the timer does not try it again
  for n in netbird tailscale; do
    installed "${n}" || continue
    u=$(unit_of "${n}")
    older "${n}"
    touch "${ROOT}/${n}/current/vmtest-old"
    mkdir -p "/etc/systemd/system/${u}.d"
    printf '[Service]\nExecStartPre=/usr/bin/test -e %s/%s/current/vmtest-old\n' "${ROOT}" "${n}" > "/etc/systemd/system/${u}.d/zz-vmtest.conf"
    systemctl daemon-reload
    systemctl restart "${u}"
    check "broken update ${n}: old release runs first" active "${u}"
    out=$(timeout 900 quarkos addons update "${n}" < /dev/null 2>&1)
    rc=$?
    echo "${out}" | tail -6 | log
    if [ "${rc}" != 0 ] && echo "${out}" | grep -q 'update undone'; then ok "broken update ${n} is undone"; else bad "broken update ${n} is undone" "exit ${rc}"; fi
    equals "broken update ${n}: old version in use" 0.0.1 "$(state_of "${n}" version)"
    equals "broken update ${n}: only the old version is kept" 0.0.1 "$(kept "${n}")"
    check "broken update ${n}: old release runs again" active "${u}"
    q auto "${n}" on > /dev/null 2>&1
    out=$(timeout 900 quarkos addons update --auto < /dev/null 2>&1)
    if echo "${out}" | grep -q 'not tried again'; then ok "broken update ${n} is not retried by the timer"; else
      bad "broken update ${n} is not retried by the timer" "no such message"
      echo "${out}" | tail -8 | log
    fi
    rm -rf "/etc/systemd/system/${u}.d"
    systemctl daemon-reload
    check "broken update ${n}: a retry by hand works" timeout 900 quarkos addons update "${n}"
    check "broken update ${n}: new release runs" active "${u}"
  done
  no_denials "lifecycle no SELinux denials"

else
  kept_ids=$(extension_ids bitwarden-cli)
  installed bitwarden-cli && check "remove one extension" q extension bitwarden-cli off
  for n in ${NAMES}; do
    installed "${n}" && check "remove ${n}" q remove "${n}" --purge
  done
  systemctl daemon-reload
  for n in ${NAMES}; do check "remove ${n}: files gone" test ! -e "${ROOT}/${n}"; done
  equals "remove: no commands left" "" "$(ls "${ROOT}/bin" 2> /dev/null | tr '\n' ' ')"
  for u in netbird.service tailscaled.service twingate.service quarkos-twingate-dns.service; do
    equals "remove: ${u} gone" not-found "$(systemctl show "${u}" -p LoadState --value)"
  done
  for p in /etc/twingate /var/lib/twingate /var/lib/netbird /etc/netbird /var/lib/tailscale; do
    check "remove: ${p} gone" test ! -e "${p}"
  done
  check "remove: fonts gone" sh -c "! fc-list : file | grep -q ${ROOT}/"
  # a chosen extension stays when its program goes
  equals "remove: extensions kept" "${kept_ids}" "$(policy_ids)"
  for n in 1password 1password-cli proton-pass-cli; do check "remove: extension ${n} off" q extension "${n}" off; done
  check "remove: Brave policy gone" test ! -e "${POLICY}"
  equals "remove: no failed units" "" "$(systemctl --failed --no-legend --plain | awk '{print $1}' | tr '\n' ' ')"
  no_denials "remove no SELinux denials"
  audit_passes "remove audit"
fi
echo "done: ${phase}"
