---
title: "Network, DNS and time"
description: "The firewall, DNS over TLS, authenticated time and the NetworkManager settings."
sidebar:
  order: 20
---

## Firewall

firewalld is gone. One nftables table of our own, `inet quarkos`, is loaded by `nftables.service` from `/etc/nftables/quarkos.nft`. It is replaced atomically and never flushes the tables that podman
and NetBird create (NetBird is part of the image, see [Command-line tools](/admin/build/tools/)).

Inbound traffic is dropped unless it is:

- on the loopback interface, or a reply to a connection this machine started (established, related);
- from a podman bridge (`podman*`): containers must reach `aardvark-dns` and the services published on the bridge address;
- the IPv6 neighbour discovery and ICMP error messages the network needs to work at all, and DHCP replies.

Ping, mDNS, LLMNR, ssh and everything else are dropped. Outbound and forwarding are left alone. To open a port, add a line to the `input` chain (for example `tcp dport 22 accept`) and run `run0 systemctl reload nftables`.

## DNS over TLS

`systemd-resolved` sends every lookup over TLS to **Cloudflare's family resolvers** (`1.1.1.3`, `1.0.0.3` and their IPv6 twins), which validate DNSSEC and refuse malware and adult content. If Cloudflare does not answer, it uses **Quad9** (`9.9.9.9`, `149.112.112.112` and their IPv6 twins), which validates DNSSEC and refuses known malware and phishing domains. It does not fall back to anything else, never to plain DNS.
The default mode is **strict**: if TLS does not work on a network, there is no DNS. NetworkManager passes the setting on to every connection (`connection.dns-over-tls=1`).

```bash
quarkos-dns                       # show the mode and the state of resolved
run0 quarkos-dns off              # captive portal or a network that blocks port 853
run0 quarkos-dns opportunistic    # TLS when possible, plain DNS to the same servers otherwise
run0 quarkos-dns strict           # back to the default
```

Names inside a private network (a company's internal zone, for instance) need a routing domain on that link, such as `~opsflair.internal`, so they go to that network's own DNS and not to the public servers.

:::note
Cloudflare's `1.1.1.3` blocks malware **and adult content**, and it is the first choice. For malware only, Cloudflare's `1.1.1.2` and `1.0.0.2` do that (put them in a drop-in, see below). The installer and the control center also offer Cloudflare without filtering (`1.1.1.1`) and Quad9 alone.
:::

## Authenticated time

`chrony` takes its time from three sources, all over NTS (network time security, authenticated NTP): `time.cloudflare.com`, `ptbtime1.ptb.de` (Germany's national metrology institute) and `nts.time.nl` (the Netherlands). chrony treats them as equals; at least two must agree (`minsources 2`),
and chrony's command port is closed: `run0 chronyc tracking` talks to it through a socket that only root can use.

## NetworkManager

IPv6 privacy addresses are on, and LLMNR and mDNS are off. Wi-Fi uses a **different MAC address on every network, the same one on the same network** (iwd's `AddressRandomization=network`, set in `/etc/iwd/main.conf`; NetworkManager is told to leave the Wi-Fi address alone, `wifi.cloned-mac-address=preserve`).

## Not yet

The sysctl set for the network stack (B1) and the NetworkManager sandbox (H5) are held back until they are tested with NetBird, Twingate, Tailscale and real Wi-Fi, see [Decisions, tests and open items](/admin/hardening/deferred/).

## Wi-Fi: iwd instead of wpa_supplicant

Wi-Fi goes through **iwd** (decision 2026-12-13). NetworkManager stays the thing you talk to (`nmcli`, `nmtui`, `quarkos-control`, the installer) and only its backend changed (`wifi.backend=iwd`, `usr/lib/NetworkManager/conf.d/41-quarkos-iwd.conf`).

| | wpa_supplicant | iwd |
|---|---|---|
| systemd sandbox score (`systemd-analyze security`, lower is better) | 9.4 unsafe, a root daemon with no sandbox | **6.0 medium** |
| SELinux | ran inside NetworkManager's domain | its own domain, `iwd_t` (see [SELinux](/guide/security/selinux/)) |
| Size | about 7 MB | about 2 MB |
| WPA2 and WPA3 personal | yes | yes (SAE is negotiated by iwd itself) |
| Enterprise Wi-Fi (802.1X) | yes | yes, through iwd's own network files (not through the NetworkManager profile) |
| Wired 802.1X and MACsec (a corporate dock port) | yes | **no**, wpa_supplicant is gone from the image |

Things that behave differently, all tested in the VM with simulated radios:

- **A WPA3 network needs a `wpa-psk` profile**, not `sae`. The iwd backend only sees a network type "psk" and decides by itself between WPA2 and SAE, so a profile with `key-mgmt=sae` finds no network. The installer and `nmcli device wifi connect` already do the right thing.
- **iwd keeps a copy of each network it joined** in `/var/lib/iwd` (a root-only folder, `0600`, on the encrypted volume), next to the one NetworkManager keeps. Deleting the profile in NetworkManager removes iwd's copy too, and a failed login saves nothing.
- **iwd must be running when NetworkManager starts**: the service is enabled in the image. NetworkManager does not start it by itself, and without it there is no Wi-Fi device at all.
- iwd needs the kernel's `AF_ALG` crypto sockets. That is the one exception to the rule that no program may open them (besides Bluetooth), and it is limited to the `iwd_t` domain.
- The live installer medium still uses wpa_supplicant (a separate environment, only used to check a Wi-Fi password during installation).
