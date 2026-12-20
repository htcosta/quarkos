#!/bin/bash
# Which source answers a name, on the booted image: the global DoT servers, the DNS server of a
# network (a link that is a default route, as NetworkManager makes the link of a DHCP network), or
# the DNS server of a VPN client (a link with its own domain, or one that claims every name). The
# two links are dummy interfaces with a fake DNS server each, which answers every name with its own
# address, so the answer says who gave it. The label "link:" of resolvectl is only the interface
# that the reply arrived on, and tells nothing: the global servers are reached through the
# ethernet link too.
# Prints key=value lines; run by the root shell of the virtual machine, and undoes what it did.
set -u
export LANG=C SYSTEMD_PAGER=
ETH=$(ip -o -4 route show default | awk '{print $5; exit}')
pids=""
cleanup() {
  # shellcheck disable=SC2086
  [ -z "$pids" ] || kill $pids 2> /dev/null
  ip link del lan0 2> /dev/null
  ip link del vpn0 2> /dev/null
  [ -z "$ETH" ] || resolvectl default-route "$ETH" yes 2> /dev/null
  resolvectl flush-caches 2> /dev/null
}
trap cleanup EXIT
who() {
  local out
  resolvectl flush-caches
  out=$(resolvectl query --no-pager "$1" 2>&1)
  case "$out" in
    *10.98.0.98*) echo lan ;;
    *10.99.0.99*) echo vpn ;;
    *"not found"*) echo notfound ;;
    *failed* | *"No appropriate"*) echo failed ;;
    *) echo global ;;
  esac
}
fake() { # fake LINK ADDRESS ANSWER
  cat > "/tmp/fakedns-$1.py" << PY
import socket, struct
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.bind(("$2", 53))
while True:
    data, addr = s.recvfrom(512)
    i = 12
    while data[i] != 0:
        i += data[i] + 1
    qtype = struct.unpack(">H", data[i + 1:i + 3])[0]
    qend = i + 5
    hdr = data[:2] + b"\x81\x80" + data[4:6] + (b"\x00\x01" if qtype == 1 else b"\x00\x00") + b"\x00\x00\x00\x00"
    ans = b"\xc0\x0c\x00\x01\x00\x01\x00\x00\x00\x3c\x00\x04" + bytes(map(int, "$3".split("."))) if qtype == 1 else b""
    s.sendto(hdr + data[12:qend] + ans, addr)
PY
  ip link add "$1" type dummy && ip addr add "$2/24" dev "$1" && ip link set "$1" up || return 1
  python3 "/tmp/fakedns-$1.py" &
  pids="$pids $!"
  resolvectl dnsovertls "$1" no; resolvectl dnssec "$1" no; resolvectl llmnr "$1" no; resolvectl mdns "$1" no
  resolvectl dns "$1" "$2"
}
if ! { fake lan0 10.98.0.1 10.98.0.98 && fake vpn0 10.99.0.1 10.99.0.99; }; then
  echo "dnsrouting_error=could not make the test links"
  exit 0
fi
sleep 1
# the real DHCP server of the machine is not one of the sources of this test
[ -z "$ETH" ] || resolvectl default-route "$ETH" no

# a network: its server is a default route, and it claims its own domain (a search domain)
resolvectl default-route lan0 yes
resolvectl domain lan0 lan.test
# a VPN client that keeps to its own domain (NetBird without a primary nameserver group)
resolvectl default-route vpn0 no
resolvectl domain vpn0 '~corp.test'
echo "ordinary_name=$(who example.com)"
echo "network_own_domain=$(who intranet.lan.test)"
echo "vpn_own_domain=$(who printer.corp.test)"
# a VPN client that claims every name (a primary nameserver group, or a policy of the company)
resolvectl domain vpn0 '~.' corp.test
resolvectl default-route vpn0 yes
echo "vpn_claims_everything=$(who example.com)"
