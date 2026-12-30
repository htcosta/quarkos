---
title: "Network, DNS and time"
description: "The firewall, DNS over TLS, authenticated time, Wi-Fi through iwd and the NetworkManager settings."
---

## Firewall

The firewall is nftables only; firewalld is not installed. One table, `inet quarkos`, is loaded by `nftables.service` from `/etc/nftables/quarkos.nft`. The table is replaced atomically, and `reload` and `stop` touch only that table, never the tables that podman and the VPN clients create (the VPN clients are not part of the image: you install them as [recipes](/use/recipes/)).

Inbound traffic is dropped unless it is:

- on the loopback interface, or a reply to a connection this machine started (established, related);
- from a podman bridge (`podman*`): containers must reach `aardvark-dns` and the services published on the bridge address;
- the IPv6 neighbour discovery and ICMP error messages the network needs to work at all, and DHCP replies.

Ping, mDNS, LLMNR, ssh and everything else are dropped. Outbound traffic and forwarding are not filtered.

To open a port, put a file in `/etc/nftables/user.d/` (the folder does not exist until you make it; any name ending in `.nft`) and reload:

```bash
run0 mkdir -p /etc/nftables/user.d
echo 'tcp dport 22 accept' | run0 tee /etc/nftables/user.d/ssh.nft
run0 systemctl reload nftables
```

The input chain includes every file of that folder. `quarkos-control` (Firewall) writes its rules there too.

## DNS over TLS

`systemd-resolved` sends every lookup over TLS (port 853) to **Cloudflare's family resolvers** (`1.1.1.3`, `1.0.0.3` and their IPv6 twins), which validate DNSSEC and refuse malware and adult content. If Cloudflare does not answer, it uses **Quad9** (`9.9.9.9`, `149.112.112.112` and their IPv6 twins), which validates DNSSEC and refuses known malware and phishing domains. There is no other fallback, and never plain DNS. The local resolver asks for DNSSEC data and checks it when a server offers it, and does not fail when a server cannot (`DNSSEC=allow-downgrade`). The servers come from `/usr/lib/systemd/resolved.conf.d/20-quarkos-dot.conf`.

The default mode is **strict**: if TLS does not work on a network, there is no DNS. NetworkManager passes the setting on to every connection (`connection.dns-over-tls=1`, which is *opportunistic*: 2 would be strict), for the names that a network's own DNS servers are asked for (below).

**Who answers which name.** The DNS servers that a network hands out (DHCP, a phone hotspot) are asked only for the names that network claims: its search domain and the reverse zones of its addresses. Every other name goes to the DoT servers above. `systemd-resolved` prefers the global route (`Domains=~.`) of the DoT servers over the default route that NetworkManager gives to the link of the default gateway, so a network that offers no TLS does not see the names that you look up. The virtual machine test of every build checks this with fake DNS servers that answer with their own address: a name that nobody claims is answered by the DoT servers even when a network's server is a default route, a name in the domain of a network reaches that network, and a name in the domain of a VPN reaches the VPN ([Testing](/build/testing/)). Do not read the `link:` of `resolvectl query` as the server that answered: it is the interface that the reply arrived on, and the DoT servers are reached through the same one.

```bash
quarkos system dns                       # show the mode and the state of resolved
quarkos system dns off                   # captive portal or a network that blocks port 853
quarkos system dns opportunistic         # TLS when possible, plain DNS to the same servers otherwise
quarkos system dns strict                # back to the default
```

Showing the state never asks for a password. A change asks for your account password once (the command starts itself again as the administrator), and only after its argument was accepted, so a typo costs nothing. The state of the default mode:

```text
quarkos system dns                      how names are resolved

✓ strict        DNS over TLS only, no plain fallback

 protocols     -LLMNR -mDNS +DNSOverTLS DNSSEC=yes/supported
 servers       1.1.1.3#family.cloudflare-dns.com
               1.0.0.3#family.cloudflare-dns.com
               2606:4700:4700::1113#family.cloudflare-dns.com
 domain        ~.
```

In any other mode the state says so with a `!` and ends with the command that goes back to `strict`. Programs that need only the mode use `quarkos system dns current`, which prints one word: `strict`, `opportunistic`, `off` or `custom` (a mode file that the command did not write).

Names inside a private network that the network does not announce as a search domain (a company's internal zone, or a zone of your own router, for instance) need a routing domain on that link, so they go to that network's own DNS and not to the public servers:

```bash
nmcli connection modify <name> ipv4.dns-search '~example.internal'
```

## VPN clients and DNS

The VPN clients (NetBird, Twingate and Tailscale) are not in the image: `quarkos recipes install NAME` installs one from its vendor ([Recipes](/use/recipes/)). Each sets DNS on its own interface, and not through NetworkManager. `quarkos system dns` lists every link that has DNS servers of its own, the names that each claims, and flags the one that claims every name (the routing domain `~.`). While a connected client does, the bar shows an open lock next to the VPN shield, and `quarkos recipes status` and `quarkos-control` say `takes every name lookup`. quarkos blocks nothing: it is your VPN's setting.

- **A client that keeps to its own domains** gets those names and nothing else; everything else goes to the DoT servers as before. This is the default of NetBird (without a primary nameserver group) and of Tailscale (MagicDNS and split DNS: the tailnet domain and the split-DNS suffixes).
- **A client that claims every name** (`~.` and the default route) takes over **all** lookups, and they do not go over TLS: the virtual machine test confirms that resolved gives it every name. This is the choice of whoever administers the VPN, never the default. NetBird does it when its administrator marks a nameserver group as primary, and Tailscale when the tailnet administrator turns on "Override DNS servers" (a user can opt out with `tailscale set --accept-dns=false`). Both set `DNSOverTLS=no` on their link, and NetBird's own source says that the names it does not handle are then forwarded to the DNS servers of the machine's other default-route links, which is the network's server, in plain DNS.
- **Twingate** is not open source. Its client talks to `systemd-resolved` over D-Bus and claims every name on its own; quarkos narrows its link to the names of your resources ([Recipes](/use/recipes/)). When the resource list holds something quarkos cannot read, such as `*` alone, Twingate keeps every name and the open lock shows.

NetBird and Tailscale were read in their source (`client/internal/dns/systemd_linux.go` in `netbirdio/netbird`; `net/dns/manager.go` and `resolved.go` in `tailscale/tailscale`). Tailscale (both cases) and Twingate were also seen on a connected laptop; NetBird has not been.

To see it on a machine with a VPN connected: `quarkos system dns`, and `resolvectl query <name>` after `resolvectl flush-caches`.

:::note
Cloudflare's `1.1.1.3` blocks malware and adult content. The installer and `quarkos-control` also offer Cloudflare without filtering (`1.1.1.1`), Quad9 alone and servers of your own; they write the choice to `/etc/systemd/resolved.conf.d/91-quarkos-servers.conf`. To use Cloudflare's malware-only servers (`1.1.1.2`, `1.0.0.2`), write the same kind of drop-in yourself, with a file name that sorts after `20-quarkos-dot.conf`.
:::

## Incoming connections through a VPN

The firewall drops what nobody asked for, on a VPN's interface too: a service on this machine is not reachable through NetBird, Twingate or Tailscale unless you open it.

**Tailscale is different for a few things.** Its service answers some connections itself, before they reach the firewall:

- **file sharing** (Taildrop): on while connected, for your own devices and those your tailnet's rules allow to send files. A file waits inside Tailscale until you fetch it with `tailscale file get`
- **Tailscale SSH**, only after `tailscale set --ssh`
- **`tailscale serve` and `funnel`**, and its web interface, only when you set them up

Who may connect is decided by the access rules of your tailnet. `run0 /var/lib/quarkos/recipes/bin/tailscale set --shields-up` refuses incoming connections such as SSH and `serve`, whatever those rules say; it does **not** stop file sharing. Tailscale needs no open port: without one it still connects directly in most networks, and through its relays in the others.

## Authenticated time

`chrony` takes its time from three sources, all over NTS (network time security, authenticated NTP): `time.cloudflare.com`, `ptbtime1.ptb.de` (Germany's national metrology institute) and `nts.time.nl` (the Netherlands). chrony treats them as equals and at least two must agree (`minsources 2`). The NTP servers that DHCP hands out and the Fedora pool are not used, because they are plain NTP. chrony's command port is closed (`cmdport 0`): `run0 chronyc tracking` talks to it through a socket that only root can use.

## NetworkManager

IPv6 privacy addresses are on (`ipv6.ip6-privacy=2`), and LLMNR and mDNS are off on every connection. Wi-Fi scans use a random MAC address. Wired connections keep the real MAC address, so DHCP reservations keep working. The settings are in `/usr/lib/NetworkManager/conf.d/40-quarkos.conf`.

## Wi-Fi: iwd

Wi-Fi goes through **iwd**; `wpa_supplicant` is not installed. NetworkManager is still what you talk to (`nmcli`, `quarkos-control`, the installer) and uses iwd as its backend (`wifi.backend=iwd`, `usr/lib/NetworkManager/conf.d/41-quarkos-iwd.conf`).

iwd is a small daemon with a systemd sandbox score of 6.0 and its own SELinux domain, `iwd_t` (see [SELinux](/security/selinux/)). It supports WPA2 and WPA3 personal (SAE is negotiated by iwd itself) and enterprise Wi-Fi (802.1X) through its own network files. **Wired 802.1X and MACsec are not supported**, because there is no `wpa_supplicant`.

- **MAC address:** iwd uses a different MAC address on every network and the same one on the same network (`AddressRandomization=network` in `/etc/iwd/main.conf`), so a phone hotspot or home Wi-Fi keeps recognising the computer. NetworkManager is told to leave the address alone (`wifi.cloned-mac-address=preserve`).
- **A WPA3 network needs a `wpa-psk` profile**, not `sae`. The iwd backend sees a network type "psk" and decides between WPA2 and SAE by itself, so a profile with `key-mgmt=sae` finds no network. The installer and `nmcli device wifi connect` already do the right thing.
- **NetworkManager decides when to connect** (`wifi.iwd.autoconnect=false`). With its default, NetworkManager leaves that to iwd, and iwd only joins networks it has joined before, so a saved profile that is new to it (the one the installer writes, or one added with `nmcli connection add`) waits until you connect it by hand. A hidden network may still need that first connection by hand.
- **iwd keeps a copy of each network it joined** in `/var/lib/iwd` (root only, mode `0600`, on the encrypted volume), next to the one NetworkManager keeps. Deleting the profile in NetworkManager removes iwd's copy too, and a failed login saves nothing.
- **iwd must be running when NetworkManager starts.** The service is enabled in the image; without it there is no Wi-Fi device at all.
- iwd needs the kernel's `AF_ALG` crypto sockets. With Bluetooth, it is the only program that may open them, and the exception is limited to the `iwd_t` domain.
- IP configuration stays with NetworkManager (`EnableNetworkConfiguration=false`), so the DNS settings above apply to Wi-Fi too.
- The live installer medium uses `wpa_supplicant`: it is a separate environment, used only to check a Wi-Fi password during the installation.
