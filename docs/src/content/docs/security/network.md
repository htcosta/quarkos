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

`systemd-resolved` sends every lookup over TLS (port 853) to **Cloudflare's family resolvers** (`1.1.1.3`, `1.0.0.3` and their IPv6 twins), which validate DNSSEC and refuse malware and adult content. If Cloudflare does not answer, it uses **Quad9** (`9.9.9.9`, `149.112.112.112` and their IPv6 twins), which validates DNSSEC and refuses known malware and phishing domains. There is no other fallback, and never plain DNS. The servers come from `/usr/lib/systemd/resolved.conf.d/20-quarkos-dot.conf`.

The default mode is **strict**: if TLS does not work on a network, there is no DNS. NetworkManager passes the setting on to every connection (`connection.dns-over-tls=1`), so the DNS servers that a network hands out (DHCP, a phone hotspot) are used with TLS when they offer it, and only for the names that network claims.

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

Names inside a private network (a company's internal zone, for instance) need a routing domain on that link, so they go to that network's own DNS and not to the public servers:

```bash
nmcli connection modify <name> ipv4.dns-search '~example.internal'
```

:::note
Cloudflare's `1.1.1.3` blocks malware and adult content. The installer and `quarkos-control` also offer Cloudflare without filtering (`1.1.1.1`), Quad9 alone and servers of your own; they write the choice to `/etc/systemd/resolved.conf.d/91-quarkos-servers.conf`. To use Cloudflare's malware-only servers (`1.1.1.2`, `1.0.0.2`), write the same kind of drop-in yourself, with a file name that sorts after `20-quarkos-dot.conf`.
:::

## Authenticated time

`chrony` takes its time from three sources, all over NTS (network time security, authenticated NTP): `time.cloudflare.com`, `ptbtime1.ptb.de` (Germany's national metrology institute) and `nts.time.nl` (the Netherlands). chrony treats them as equals and at least two must agree (`minsources 2`). The NTP servers that DHCP hands out and the Fedora pool are not used, because they are plain NTP. chrony's command port is closed (`cmdport 0`): `run0 chronyc tracking` talks to it through a socket that only root can use.

## NetworkManager

IPv6 privacy addresses are on (`ipv6.ip6-privacy=2`), and LLMNR and mDNS are off on every connection. Wi-Fi scans use a random MAC address. Wired connections keep the real MAC address, so DHCP reservations keep working. The settings are in `/usr/lib/NetworkManager/conf.d/40-quarkos.conf`.

## Wi-Fi: iwd

Wi-Fi goes through **iwd**; `wpa_supplicant` is not installed. NetworkManager is still what you talk to (`nmcli`, `quarkos-control`, the installer) and uses iwd as its backend (`wifi.backend=iwd`, `usr/lib/NetworkManager/conf.d/41-quarkos-iwd.conf`).

iwd is a small daemon with a systemd sandbox score of 6.0 and its own SELinux domain, `iwd_t` (see [SELinux](/security/selinux/)). It supports WPA2 and WPA3 personal (SAE is negotiated by iwd itself) and enterprise Wi-Fi (802.1X) through its own network files. **Wired 802.1X and MACsec are not supported**, because there is no `wpa_supplicant`.

- **MAC address:** iwd uses a different MAC address on every network and the same one on the same network (`AddressRandomization=network` in `/etc/iwd/main.conf`), so a phone hotspot or home Wi-Fi keeps recognising the computer. NetworkManager is told to leave the address alone (`wifi.cloned-mac-address=preserve`).
- **A WPA3 network needs a `wpa-psk` profile**, not `sae`. The iwd backend sees a network type "psk" and decides between WPA2 and SAE by itself, so a profile with `key-mgmt=sae` finds no network. The installer and `nmcli device wifi connect` already do the right thing.
- **iwd keeps a copy of each network it joined** in `/var/lib/iwd` (root only, mode `0600`, on the encrypted volume), next to the one NetworkManager keeps. Deleting the profile in NetworkManager removes iwd's copy too, and a failed login saves nothing.
- **iwd must be running when NetworkManager starts.** The service is enabled in the image; without it there is no Wi-Fi device at all.
- iwd needs the kernel's `AF_ALG` crypto sockets. With Bluetooth, it is the only program that may open them, and the exception is limited to the `iwd_t` domain.
- IP configuration stays with NetworkManager (`EnableNetworkConfiguration=false`), so the DNS settings above apply to Wi-Fi too.
- The live installer medium uses `wpa_supplicant`: it is a separate environment, used only to check a Wi-Fi password during the installation.
