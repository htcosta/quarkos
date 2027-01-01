#!/bin/bash
# The upgrade of a released system with add-ons installed to the image under test, and back
# (ci/vm/run_addons.py, plan "upgrade"). The released system may still call them recipes.
#   bash addon-upgrade-checks.sh old          on the release: install, set up, then switch
#   bash addon-upgrade-checks.sh new          on the image under test, then bootc rollback
#   bash addon-upgrade-checks.sh rolledback   the release again
# shellcheck source=addon-lib.sh
. "$(dirname "$0")/addon-lib.sh"
phase="${1:?usage: addon-upgrade-checks.sh old|new|rolledback}"
saved=/var/tmp/addon-versions
POLICY=/etc/brave/policies/managed/50-quarkos-extensions.json
if quarkos addons list < /dev/null > /dev/null 2>&1; then cmd=addons; else cmd=recipes; fi
old() { quarkos "${cmd}" "$@" < /dev/null; }
data=/var/lib/quarkos/${cmd}
mark() { cat /usr/share/quarkos/vmtest-mark; }

# how Twingate, without an account, behaves: whether it restarts in a loop, and has a DNS helper.
# An older release has its own ways, and a rollback must only give those back
twingate_behaviour() {
  local n loop=calm
  systemctl reset-failed twingate.service > /dev/null 2>&1
  systemctl restart --no-block twingate.service > /dev/null 2>&1
  sleep 10
  n=$(systemctl show twingate.service -p NRestarts --value)
  [ "${n:-0}" -gt 3 ] && loop=loops
  echo "${loop}, DNS helper $(systemctl show quarkos-twingate-dns.service -p LoadState --value)"
}

services() { # services PREFIX: each VPN as it was left: netbird and twingate on at boot
  if grep -q '^netbird ' "${saved}"; then check "$1 netbird service runs" active netbird.service; fi
  if grep -q '^tailscale ' "${saved}" && grep -q '"enabled": false' "${data}/tailscale/state.json"; then
    check "$1 tailscale stays off" sh -c '! systemctl is-active --quiet tailscaled.service'
  fi
}

if [ "${phase}" = old ]; then
  id "${TESTUSER}" > /dev/null 2>&1 || useradd -m -G wheel "${TESTUSER}"
  echo "the release calls them ${cmd}" | log
  defs=/usr/share/quarkos/${cmd}
  NAMES=$( (cd "${defs}" && ls) | sed 's/\.toml$//' | grep -v '^keys$')
  for n in ${NAMES}; do
    flag=--no-extension
    grep -q '^\[extension\]' "${defs}/${n}.toml" "${defs}/${n}/addon.toml" 2> /dev/null && flag=--extension
    if out=$(timeout 900 quarkos "${cmd}" install "${n}" "${flag}" < /dev/null 2>&1); then ok "release: install ${n}"; else
      if echo "${out}" | offline; then echo "net: ${n}"; else bad "release: install ${n}" "failed"; fi
      echo "${out}" | tail -10 | log
    fi
  done
  # an add-on of your own, in the folder of the old name
  mkdir -p "/etc/quarkos/${cmd}.d"
  src="${defs}/proton-pass-cli.toml"
  [ -f "${src}" ] || src="${defs}/proton-pass-cli/addon.toml"
  sed -e 's/^name = .*/name = "my-tool"/' -e 's/^pass-cli = .*/my-tool = "bin\/pass-cli"/' -e '/^\[extension\]/,$d' "${src}" > "/etc/quarkos/${cmd}.d/my-tool.toml"
  check "release: install an add-on of your own" timeout 900 quarkos "${cmd}" install my-tool
  old boot netbird on 2>&1 | log
  old boot twingate on 2>&1 | log
  [ -d /etc/twingate ] && echo '{"network":"quarkos-vmtest"}' > /etc/twingate/network.conf
  old auto bitwarden-cli on 2>&1 | log
  systemctl restart netbird.service 2>&1 | log
  [ -d /etc/twingate ] && twingate_behaviour > /var/tmp/twingate-behaviour
  log < /var/tmp/twingate-behaviour
  # older releases never had the setting: a rollback only has to give back what there was
  if tailscale_kept; then echo kept; else echo none; fi > /var/tmp/tailscale-setting
  for d in "${data}"/*/; do
    n=$(basename "${d}")
    [ -f "${d}state.json" ] && echo "${n} $(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "${d}state.json")"
  done > "${saved}"
  log < "${saved}"
  grep -q '"enabled"' "${data}/tailscale/state.json" || echo "the release has no boot setting" | log
  cp "${POLICY}" /var/tmp/old-policy.json 2> /dev/null

  # switch to the image under test. The policy is changed for the switch only and put back, so
  # the new system gets the policy of its own image
  echo '10.0.2.2 vmreg.test' >> /etc/hosts
  mkdir -p /etc/containers/registries.conf.d
  printf '[[registry]]\nlocation = "vmreg.test:5000"\ninsecure = true\n' > /etc/containers/registries.conf.d/50-vmtest.conf
  cp /etc/containers/policy.json /var/tmp/policy.json
  python3 -I -c 'import json; p="/etc/containers/policy.json"; d=json.load(open(p)); d["transports"]["docker"]["vmreg.test:5000/quarkos-vmtest"]=[{"type":"insecureAcceptAnything"}]; json.dump(d, open(p, "w"))'
  check "switch to the image under test" timeout 1800 bootc switch vmreg.test:5000/quarkos-vmtest:next
  cat /var/tmp/policy.json > /etc/containers/policy.json
  rm -f /etc/containers/registries.conf.d/50-vmtest.conf
  sed -i '/vmreg.test/d' /etc/hosts

elif [ "${phase}" = new ]; then
  equals "booted the image under test" next "$(mark)"
  data=${ROOT}
  if [ -d /var/lib/quarkos/recipes ]; then
    equals "the old place of the data is a link" addons "$(readlink /var/lib/quarkos/recipes)"
  fi
  while read -r n v; do
    equals "upgrade ${n}: same version" "${v}" "$(state_of "${n}" version)"
    check "upgrade ${n}: verify" q verify "${n}"
    runs upgrade "${n}"
  done < "${saved}"
  check "upgrade: your own add-on moved" test -f /etc/quarkos/addons.d/my-tool.toml
  check "upgrade: your own add-on runs" as_user "timeout 60 my-tool --version"
  check "upgrade: no unit names the old place" sh -c "! grep -rE 'quarkos recipes |quarkos-recipes |/quarkos/recipes/' /run/systemd/generator* /run/user/*/systemd/generator* 2>/dev/null"
  if [ -f /var/tmp/old-policy.json ]; then check "upgrade: Brave extensions kept" cmp "${POLICY}" /var/tmp/old-policy.json; fi
  if grep -q '^bitwarden-cli ' "${saved}"; then equals "upgrade: auto-update kept" True "$(state_of bitwarden-cli auto)"; fi
  # what the image used to bring for these two, their add-ons or the tool bring now
  if grep -q '^extra-fonts ' "${saved}"; then check "upgrade: extra fonts are seen" fonts_seen "${ROOT}/.fonts/"; fi
  if grep -q '^tailscale ' "${saved}"; then check "upgrade: Tailscale may not update itself" tailscale_kept; fi
  if [ -e "${ROOT}/1password/current/app/1password" ]; then check "upgrade: 1password SELinux type" app_labelled; fi
  services upgrade
  if grep -q '^twingate ' "${saved}"; then twingate_checks upgrade; fi
  no_denials "upgrade no SELinux denials"
  audit_passes "upgrade audit"
  check "upgrade: update runs" timeout 900 quarkos addons update
  if [ -e "${ROOT}/1password/current/app/1password" ]; then check "upgrade: 1password SELinux type after the update" app_labelled; fi
  equals "upgrade: no failed units" "" "$(systemctl --failed --no-legend --plain | grep -E 'netbird|tailscale|twingate|quarkos' | awk '{print $1}' | tr '\n' ' ')"
  check "bootc rollback" timeout 600 bootc rollback

else
  equals "rolled back to the release" plain "$(mark)"
  while read -r n v; do
    check "rollback ${n}: verify" old verify "${n}"
    runs rollback "${n}"
  done < "${saved}"
  check "rollback: your own add-on runs" as_user "timeout 60 my-tool --version"
  if grep -q '^extra-fonts ' "${saved}"; then check "rollback: extra fonts are seen" fonts_seen; fi
  if grep -q '^tailscale ' "${saved}"; then
    equals "rollback: Tailscale's setting is the release's" "$(cat /var/tmp/tailscale-setting)" "$(if tailscale_kept; then echo kept; else echo none; fi)"
  fi
  if [ -e "${ROOT}/1password/current/app/1password" ]; then check "rollback: 1password SELinux type" app_labelled; fi
  services rollback
  if grep -q '^twingate ' "${saved}"; then
    equals "rollback twingate behaves as on the release" "$(cat /var/tmp/twingate-behaviour)" "$(twingate_behaviour)"
  fi
  no_denials "rollback no SELinux denials"
fi
echo "done: ${phase}"
