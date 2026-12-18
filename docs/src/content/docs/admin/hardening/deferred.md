---
title: "Decisions, tests and open items"
description: "The current state of every hardening item, what still has to be tested on the laptop, what is held back and what is open."
sidebar:
  order: 30
---

This page is the **current state**. The proposals are in the [inventory](/admin/hardening/inventory/) (same IDs), and the detailed results of every virtual machine test are in the [VM test record](/admin/hardening/test-record/).
The rule behind it: a change that was uncertain, or that cannot be verified in a container, is **not** put into the image until its test has passed.

Last state: image `quarkos-sway-d23d6ac0.oci.tar` (774 packages), in-build audit 110 OK / 0 FAIL, `bootc container lint` clean. The last image booted in the VM (SELinux enforcing) was the one before the mise work, `quarkos-sway-0d17bde9`: runtime audit 148 OK / 0 FAIL. The mise changes were tested in containers of the final image, not booted.
Nothing has run on the real laptop. The only change to the repository since that build is the documentation move (comments in config files that point at the new paths).

## State of every item

"In the image" means it is in the repository and in the last built image. "VM" means it was also seen working on a booted image in the virtual machine. IDs not listed were skipped or are not applicable (see the inventory).

### In the image

| IDs | What | Checked |
|---|---|---|
| A1 A2 A3 A5 A6 A9 A11 | 17 kernel arguments (zeroing on free, no vsyscall, forced mitigations, no trusted CPU randomness, signed modules only, slab and stack hardening, no initramfs shell) | VM |
| A7 | `lockdown=integrity` (not `confidentiality`, which made systemd's BPF filesystem restriction fail at every boot and disables tracing) | VM |
| B2 B4 B5 B6 B7 B8 B9 | 24 sysctls: no `tcp_timestamps`, kernel information leaks closed, ptrace scope 1, io_uring off, file protections, `binfmt_misc` off, memory randomisation, no core dumps | VM |
| C1 C2 C4 C5 C7 C8 C9 C10 C11 | module blacklist of 738 modules; allowed on purpose: squashfs, udf (C3), Thunderbolt, Bluetooth (C6), joydev, and 9p (waiting for a test); only FireWire of the DMA buses is blocked | VM |
| D1 D2 D3 | no setuid bit under `/usr` except `qemu-bridge-helper` (bridged VM networking is needed); `sudo`, `su`, `pkexec`, `chsh`, `chfn` removed, `run0` instead; file capabilities for `unix_chkpwd` and `fusermount3` | VM |
| F1 | `deny_ptrace` on | VM |
| F2 F3 F4 | four SELinux modules: no AF_ALG/CAN/XDP/MCTP sockets, no user namespaces for unconfined programs, Brave in `brave_t` | VM |
| G1 G2 G3 G5 G9 | masked or disabled units (homed, countme, systemd report and sysupdate-notify sockets, coredump, sysext and confext) | VM |
| G19 | Wi-Fi through iwd instead of wpa_supplicant, with its own SELinux domain (`iwd_t`), enabled at boot | simulated radios only: WPA2, WPA3, MAC policy, wrong password, enforcing, 0 denials. Real hardware: see the checklist |
| G11 to G18 | the trim of 2026-12-13: `geoclue`, `fstrim`, `rpmdb-rebuild` and nine systemd control sockets masked, `passim` and the fingerprint stack (`fprintd`) removed, the Flatpak document portal and the accessibility bus masked, the slow motd scans once a day | masks tested in the VM as `/etc` overrides; the finished image only audited |
| G4 G6 | LVM, mdadm, ModemManager and the modem stack removed (the install is LUKS + btrfs; the phone is used as a Wi-Fi hotspot) | boots in the VM without them; the LUKS unlock with the rebuilt initramfs and the hotspot are not tested |
| G8 | `pcscd` kept (YubiKey) | |
| H1 | nftables only, no firewalld, one table `inet quarkos` | VM |
| H2 H3 H4 | NetworkManager privacy settings (IPv6 privacy addresses, stable cloned MAC per Wi-Fi network, LLMNR and mDNS off) | files and VM; Wi-Fi needs the laptop |
| H6 | DNS over TLS, strict, Cloudflare's family servers (`1.1.1.3`, `1.0.0.3`) then Quad9 (`9.9.9.9`, `149.112.112.112`) | VM with Quad9 and with Cloudflare `1.1.1.1`, and the X220 with Cloudflare `1.1.1.2` (earlier defaults); the `1.1.1.3` servers and the order not yet seen live |
| H7 | authenticated time: three NTS sources (Cloudflare, PTB, time.nl), at least two must agree | VM and X220 with the earlier sources (Cloudflare, Netnod, PTB); the key exchange with all three current ones was checked from a workstation (TLS and ALPN `ntske/1`), `chronyc` not yet seen with them |
| H8 | crypto policy `FUTURE:RSA2048` | VM for quay.io, github.com and the lab hosts |
| I1 I2 I3 | account lockout after 10 failures for 15 minutes, 14-character minimum passwords, `umask` 027 | VM |
| I4 | [USBGuard](/guide/security/usbguard/): devices present at first start are allowed, internal and storage devices are allowed, anything else is blocked with a notification | VM |
| J3 | (see [Updates](/guide/using/updates/)) the bootc auto-apply timer is masked (the machine never reboots by itself); `fwupd-refresh.timer` enabled | VM |
| K1 | Xwayland disabled and its package removed; Brave runs as a native Wayland window | VM |
| K2 | `tumblerd` masked | VM |
| T1 | `quarkos-audit` (static in the build, full on the booted system) | VM |
| mise | locked global tools, provenance policy, shipped starting lock | containers of the image, real network |
| Home layout | `~/downloads` (with `screenshots`) and `~/data` only; Brave limited to `~/downloads` | VM |

### Held back until it is tested

| ID | Item | The test that decides it |
|---|---|---|
| B1 | network sysctls: `rp_filter=1`, no ICMP redirects or source routes, `arp_ignore=2`, `arp_filter`, `drop_gratuitous_arp`, `log_martians`, `tcp_syncookies`, `tcp_rfc1337`, `bpf_jit_harden=2`, `net.mptcp.enabled=0` and more | with the firewall on and each setting on: NetBird and Twingate connect, a routed network through a NetBird peer works (`rp_filter=1` can drop replies that come in on another interface), names resolve, `journalctl -k` shows no martian-source lines, podman containers work (`arp_ignore` and `arp_filter` can affect bridges). `bpf_jit_harden` and `mptcp` have nothing to do with VPNs and can be moved to the finished sysctl file on request |
| A8 | IOMMU strict: `intel_iommu=on`, `iommu=force`, `iommu.strict=1`, `iommu.passthrough=0` | on the laptop: `dmesg \| grep -i -e DMAR -e IOMMU` first (the firmware may already enable it for Thunderbolt), then boot with the arguments and compare NVMe 4k random reads (`fio`), Wi-Fi throughput (`iperf3`), suspend and resume, external display and dock, camera, fingerprint reader. Keep if nothing regresses |
| C4 (9p) | `9p` and its 7 transport modules are not blocked | find out where 9p is used (VM file sharing with qemu or incus; virtiofs is the alternative and is not blocked). If nothing uses it, move the modules out of `ALLOWED` in `scripts/gen-modprobe-blacklist.py` and regenerate |
| H5 | NetworkManager service sandbox drop-in (secureblue's `40-sandbox.conf`) | works in the VM for wired and WireGuard; Wi-Fi, rfkill (`DevicePolicy=closed`), a hotspot in shared mode, NetBird and Twingate could not be tried there. Try on the laptop by adding the drop-in by hand in `/etc` and reverting it if Wi-Fi fails |
| E1 | hardened_malloc | decided: **not enabled** (2026-12-12, it costs speed). Built and tested by hand, kept in `build_files/optional/hardened-malloc.sh`, see [hardened_malloc](/admin/hardening/hardened-malloc/) |

### Ideas not in the image yet (research of 2026-12-15)

Each has a reason and the test that decides it. Nothing here is in the image.

| Idea | Why | The test that decides it |
|---|---|---|
| zram tuning: `vm.swappiness=180`, `vm.page-cluster=0`, `vm.watermark_boost_factor=0`, `vm.watermark_scale_factor=125` | the values of Pop!_OS and the ArchWiki for compressed-RAM swap; the image has the kernel defaults (60 and 3) | memory pressure on the laptop (a browser with many tabs plus a build): compare responsiveness and swap use with both settings; one report says swap starts late at 180 |
| Compare `power-profiles-daemon` with `tuned-ppd` and TLP | forum reports say they are about equal on recent ThinkPads; no 2026 benchmark | the same workload on battery under each, read with `powertop` and the battery's energy counters |
| IOMMU strict (A8) | blocks DMA from devices (Thunderbolt, M.2) at some cost in speed | already listed under "Held back" |
| Network sysctls, in two halves (B1) | `accept_redirects=0`, `accept_source_route=0` and `send_redirects=0` are safe with VPNs; `rp_filter=2` (loose) is VPN-compatible; the `arp_*` ones and `rp_filter=1` are not known to be. The image has `rp_filter=0`, `accept_redirects=1`, `accept_ra=1` | first half: boot, NetBird and Twingate connect, DNS works. Second half: as B1 above |
| Sealed image: signed boot image (UKI) plus a verified composefs root | closes the unencrypted `/boot` weakness behind the "TPM alone" caveat, and lets the TPM seal to the image | Fedora has it only as unsigned test images and bootc marks the backend experimental: watch it, re-evaluate when Fedora signs images with its own keys. Which file systems it needs (fs-verity) is to be checked |
| Image signing and verification (J1, J2): cosign key, `sigstoreSigned` in `/etc/containers/policy.json` | a tampered image would be refused at `bootc upgrade` | **Source done 2026-12-16, not yet tried on a machine.** The policy, the key and the workflow are in the repository; checked with `skopeo` and a local registry: a signed image is accepted, an unsigned one, one signed with another key and one from another registry are refused, and a local archive is accepted. Left: publish the first image, then `run0 bootc switch ghcr.io/htcosta/quarkos-tst:stable` on the X220 and `bootc upgrade` once more to see the signature checked by bootc itself |
| A confined SELinux user for your account (`staff_u`) | today the whole session is `unconfined_t` (27 processes), bounded only by `brave_t` | a full desktop session in the VM: sway, kitty, Brave, `run0`, USB mounts. Known risks: `bwrap` denials with `staff_u`, and nothing is documented about `run0` and the role change |
| Landlock for services | unprivileged, stackable sandboxing | systemd's own support was an open pull request (#39174): re-check when it is released |
| Brave: a certificate authority through `CACertificatesWithConstraints` | trusts an internal CA without a per-user NSS import | needs a CA to try; check `brave://policy` on Brave Origin (untested there), then a page with a certificate from that CA |
| Brave: WebHID for headset buttons in Teams | call control from a headset | Teams on the web with a headset: if the buttons do not work, allow `WebHidAskForUrls` for `https://teams.microsoft.com` only |
| `bootloader-update.service` fails at every start in the VM: bootupd refuses to update the boot loader because the firmware's signature database lacks the "Microsoft UEFI CA 2023" certificate (the VM's firmware variables are from before it) | on the laptop: `systemctl status bootloader-update`; if it fails there too, the firmware's database is old: update it with `fwupdmgr update` (the DB/KEK updates), then the service passes and shim and GRUB updates can be applied. Until then the boot loader is never updated, and `quarkos-audit` does not report it |
| A file-system check of the btrfs options after an install | the installer now mounts the root with `compress=zstd:1,noatime` | `findmnt -no OPTIONS /sysroot` on a fresh install shows both; `quarkos-audit` reports it |

### AMD and NVIDIA graphics and AMD microcode

**Decision (owner, 2026-12-16): ship it, test it when the hardware is there.** The first proposal said "not in the image until its test has passed"; the owner asked for the support now, so it is in the repo and the tests below are what is still open. If a test fails, put the three packages back on the removal line in `build.sh` (the line says so) or fix the one thing that failed.

**What the image does now.**

| Part | State | How it was checked (no GPU available, so no hardware test) |
|---|---|---|
| Firmware | `amd-gpu-firmware` (amdgpu), `nvidia-gpu-firmware` (nouveau, GSP), `amd-ucode-firmware` (AMD CPU microcode) are **kept**: `build.sh` stopped removing them. About 131 MiB installed (29 + 101 + 0.8). The base image ships all three | `rpm -q` in `quay.io/fedora/fedora-bootc:45`; sizes from the Fedora 45 repository |
| Kernel drivers | `amdgpu`, `radeon`, `nouveau` are in the kernel package (signed by Fedora's key, so `module.sig_enforce=1` and `lockdown=integrity` do not stop them; firmware is not a module and is not checked). `CONFIG_DRM_AMDGPU_SI` and `_CIK` are on | `modprobe -n -v amdgpu`, `radeon`, `nouveau` in the built image with the image's blacklist: the whole dependency chain loads, no `/bin/false`. `quarkos-audit` now lists `amdgpu`, `radeon`, `nouveau` and `xe` as modules that must not be blocked |
| OpenGL and video decode | already in `mesa-dri-drivers` 26.3: `radeonsi_dri.so` and `radeonsi_drv_video.so` (AMD), `nouveau_dri.so` and `nouveau_drv_video.so` (NVIDIA), `r600`, `zink`. Fedora 45 has **no** `mesa-va-drivers` or `libva-mesa-driver` (the first proposal named them): nothing to add | file list of `/usr/lib64/dri` in the built image |
| Hardening | nothing in the hardening blocks them: no module is blacklisted, `vm.max_map_count` is already raised (1048576), hardened_malloc is not enabled. `lockdown=integrity` stops writes to `/dev/mem` and raw PCI access, which Mesa does not use | read of `quarkos-blacklist.conf`, `55-quarkos-hardening.conf`, `kargs.d` |
| Audit | `quarkos-audit` fails if one of the three firmware packages is missing and says which graphics driver is bound (`graphics driver(s) in use: amdgpu`) | run against the built image with and without the packages |

**What was decided against, with the numbers.**

- **No graphics driver in the initramfs, for any vendor** (`i915` and `xe` were added on 2026-12-14 for the X220 and taken out on 2026-12-16 for size, 12 MB). The firmware that `amdgpu` names is 25.6 MiB unique files and `nouveau`'s 100.8 MiB, in an initramfs that is 73 MB today and is built once for every machine. The cost of leaving them out: on an AMD or NVIDIA machine the disk passphrase screen stays on the firmware's framebuffer (simpledrm) at whatever resolution the firmware chose, as the X220 does again, and the real driver takes over after the disk is unlocked. It works, it can look coarse; a modern UEFI laptop usually gives the firmware framebuffer at the native resolution, which is untested here. If the hardware test finds it unacceptable, the choice is an image-wide one (the initramfs is part of the image and cannot differ per machine): `amdgpu` (+25.6 MiB) is the one worth adding; `nouveau` is not.
- **No Vulkan drivers** (`mesa-vulkan-drivers`: RADV, NVK, 180 MiB for all vendors). sway (wlroots GLES2 renderer) and Brave need OpenGL. This matters in one case: a very new NVIDIA card whose OpenGL goes through `zink` on NVK needs a Vulkan driver. If sway starts on software rendering (`llvmpipe`) on a new NVIDIA card, that is the first thing to try.
- **No `switcheroo-control`** (choice of GPU per program on hybrid laptops). It is a root D-Bus service with its own policy and nothing was tested; `DRI_PRIME=1 program` works with Mesa without it.
- **No kernel arguments** for either driver. the `nouveau` in the image's kernel (7.3) has the GSP-RM support for Turing and newer cards, not tried here, so none is set; `amdgpu.si_support=1` and `cik_support=1` for the oldest Radeon cards are left alone (`radeon` drives them).
- **The proprietary NVIDIA driver is not offered, and cannot be.** It is not in Fedora's repositories, it is an out-of-tree module, and the image loads only signed modules (`module.sig_enforce=1`, `lockdown=integrity`, Secure Boot): it would need a key the firmware trusts, an `akmods` build on each machine against the exact kernel, and a writable `/usr` for the result. An immutable image has none of these. Nothing unsigned is added.

**What is not claimed.** `nouveau` is the open driver: expect lower performance and weaker power management than the proprietary driver, and on laptops with both an integrated and a discrete GPU the discrete GPU's power-down and the choice per program are not set up or tested. "Start and run the desktop" is the claim, not "supported" in the sense of performance.

**The tests that are open** (they need the hardware; the VM has only virtual GPUs):

1. An AMD laptop or desktop: the unlock screen appears (note its resolution), sway starts on the GPU and not on software rendering (`journalctl -b -u greetd`, `swaymsg -t get_outputs`, `quarkos-audit` shows `amdgpu`, `brave://gpu` shows hardware acceleration), an external monitor works over HDMI and DisplayPort, brightness keys work, suspend and resume work, `grep microcode /proc/cpuinfo` shows an updated revision, the Displays page brightness works on an external monitor (DDC/CI).
2. An NVIDIA machine (a Turing or newer card first): the same list, and `dmesg | grep -i nouveau` shows the GPU initialised with its firmware and no repeated errors.
3. A hybrid-graphics laptop: the discrete GPU is not kept powered when idle (battery drain in `powertop`).
4. On every machine: a video call in the browser (camera, screen sharing) still works, and `quarkos-audit` ends with 0 FAIL.

### Dropped or decided against

A4 (SMT stays on), B3 (no ICMP sysctl: the firewall already drops ping), A10 (skipped, measurable slowdown), A12 (skipped until the option exists in the kernel), I5 (no FIDO2 disk unlock), T2 (no toggle helper). The secureblue kernel patches (B10) do not apply to the stock Fedora kernel.

## Checklist for real hardware

Everything here either cannot be tested in the virtual machine or was only seen there. "VM" in the last column says what was already observed. `run0 quarkos-audit` must end with 0 FAIL at the end of every session.

### Browser and calls

| Check | VM |
|---|---|
| A call with camera, microphone, sound and screen sharing in Google Meet, Zoom (in the browser) and Teams. The permission prompts per site are Brave's own | policy and PipeWire socket checked, no real call |
| Uploads work from `~/downloads` only, "Save as" outside it fails, a normal session with extensions and sync writes nothing outside the profile (look for `avc: denied` with `brave_t` in `journalctl`) | file matrix checked with a labelled shell |
| An external USB webcam or headset is blocked until `usbguard allow-device <id> -p` | blocking checked with fake devices |
| Teams, Zoom and Jitsi with the privacy policy (`30-quarkos-privacy.json`): join, speak, show the camera, share the screen, paste into the chat, receive a call notification, sign in again after closing the browser | no camera or microphone in the VM; the page loads and `brave://policy` lists the policy |
| `brave://policy` shows every policy of the three files with status OK, and none as an error | |

### USB and docks

| Check | VM |
|---|---|
| The laptop's own camera, fingerprint reader and Bluetooth chip are not blocked by USBGuard | no **X220, 2026-12-14: not blocked (correct)** |
| The Thunderbolt/USB-C dock connected **after** install: its devices are blocked; `usbguard list-devices -b`, then allow the hub first, then the rest with `-p`. Also with the dock plugged in at boot and hot-plugged; USB 1, 2 and 3 devices work | blocking and allowing checked |
| A YubiKey. A phone plugged in by cable is blocked until allowed (intended) | no |
| The first boot after a real install: the install stick gets an allow rule, which is acceptable but worth knowing | no |

### Network, VPN, DNS and time

| Check | VM |
|---|---|
| `nft list ruleset` shows `table inet quarkos`, `ss -tulpn` shows no unexpected listener, a port scan from another host sees every port closed, DHCP and IPv6 addresses return after a reconnect, `systemctl reload nftables` keeps the podman and NetBird tables | table loaded, only the resolver stub listens **X220, 2026-12-15: table `inet quarkos` loaded; listeners: only the resolver stub on 127.0.0.53 and .54, plus sshd on 2222 (the test access, not in the image)** |
| podman: a container reaches the internet and resolves names, a published port (`-p 8080:80`) is reachable from the host. A custom network with a bridge name other than `podman*` would be dropped by the firewall | rootless and rootful checked |
| NetBird and Twingate connect and work outbound and coexist with our nft table. Peers cannot reach services on the laptop unless a rule is added (intended) | no |
| `resolvectl status`: Global shows `+DNSOverTLS` and the Wi-Fi link its own server with TLS opportunistic (the NetworkManager default). A live lookup against **`1.1.1.2`** works | the `1.1.1.1` setting seen live **X220, 2026-12-15: Global `+DNSOverTLS`, server `1.1.1.2#security.cloudflare-dns.com`; the Wi-Fi link opportunistic with the router's own server; names resolve** |
| Lab: `getent hosts gitlab.opsflair.internal` and the registry resolve. If not, the DHCP server does not announce the zone: `nmcli connection modify "<lab connection>" ipv4.dns-search '~opsflair.internal'` and reconnect | with a hand-set routing domain |
| NetBird connected: names behind NetBird resolve; Twingate connected: Twingate resources resolve and public names still do. A link that claims `~.` would take over all queries and bypass DoT: check `resolvectl status` | no |
| The phone's Wi-Fi hotspot: names resolve (carriers usually allow port 853). A captive portal or hotel: DNS fails in strict mode, `run0 quarkos-dns off` restores it, `run0 quarkos-dns strict` goes back | strict, opportunistic and off switched with port 853 blocked |
| `chronyc sources` shows the three NTS servers after a reboot and `chronyc -n authdata` shows NTS keys; outbound TCP 4460 and UDP 123 pass on the hotspot and on the lab network | Cloudflare selected **X220, 2026-12-15: three NTS servers in `chrony.conf`, NTS key files saved in `/var/lib/chrony`, chronyd selected `nts.netnod.se` and `time.cloudflare.com`, TCP 4460 open to all three. `chronyc` answered `506 Cannot talk to daemon` from the debug container: the SELinux log shows `chronyd_t` denied `sendto` to the container's `spc_t`, so it is the container's label, not the image (still to be tried from a real session)** |
| Wi-Fi hotspot or internet sharing (shared connection) still works without firewalld, if you use it. Wi-Fi and wired get IPv6 temporary addresses. `ip link show wlan0` differs per SSID but not between reconnects, and the phone hotspot accepts the laptop without listing it twice. Wired DHCP reservations still match | settings printed, no Wi-Fi |
| Crypto policy: `ssh` to your servers (FUTURE refuses SHA-1 RSA host keys and AES-128-only servers), `git` over https and ssh, `bootc` and `fwupdmgr` downloads, Twingate, an enterprise or university Wi-Fi if you use one | quay.io, github.com, lab hosts OK |

### Hardware and power

| Check | VM |
|---|---|
| Suspend and resume (with and without the dock), `fwupdmgr get-devices`, `thermald` without errors | no **X220, 2026-12-15: without the dock: suspend (`deep`), RTC wake after 30 s, Wi-Fi back and resolving within about 20 s, the lock screen running, USBGuard rules and camera and Bluetooth intact, no failed unit; the dock and the display not tried** |
| `thermald` since its sandbox (2026-12-15): `systemctl status thermald` is active, `journalctl -u thermald -b` has no `permission denied` or `operation not permitted`, and under a load the temperature settles | does not run in a VM (`ConditionVirtualization=no`) **X220, 2026-12-15: active, no `permission denied`, polling mode (no config file, as designed); load test not done** |
| A physical USB stick mounts and unmounts through `udisksctl` and the file chooser with the sandboxed `udisks2`; an image file in your home sets up with `udisksctl loop-setup` | a virtual USB disk only |
| The battery charge limit set in quarkos-control (Power, offered when the firmware has `charge_control_end_threshold`, written to `/etc/tmpfiles.d/50-quarkos-battery.conf`): charging stops at the limit and the limit holds after a restart | no battery in the VM **X220, 2026-12-15: the kernel interface exists and works (`charge_control_end_threshold` 100 to 80 and back); the quarkos-control path not tried** |
| `systemd-rfkill` since its sandbox: the Wi-Fi and Bluetooth switches keep their state over a reboot (`rfkill list` before and after) | no radios |
| Bluetooth: pair headphones with `quarkos-control`, stereo music (A2DP) and the headset profile for calls, a Bluetooth mouse (BlueZ needs AF_ALG, which the SELinux module keeps for `bluetooth_t`) | no radio in the VM **X220, 2026-12-14: pairing and music work; the headset microphone does not show up in the input list (open, diagnosis needs `wpctl status` on the laptop)** |
| **Bluetooth headset microphone** (open, to be tested): with the headphones connected run `wpctl status | sed -n '/Audio/,/Video/p'` and `pactl list cards | grep -i -A25 bluez | grep -i -E "profile|active|headset"`. A music-only profile (A2DP) has no microphone; the headset profile (HSP/HFP, "headset-head-unit") has one. Expected: a headset profile is listed and, after switching to it in `quarkos-control` (Sound) or when an app opens the microphone, a Bluetooth source appears in the input list. If no headset profile exists at all, look at WirePlumber and BlueZ (`journalctl -b -u bluetooth -u wireplumber --user`); nothing in the module blacklist or the SELinux socket rules blocks SCO | not tried (no radio in the VM) |
| Wi-Fi, camera, sound and display all work with the module blacklist; `journalctl -b -p warning \| grep -i "/bin/false"` shows nothing that matters | blacklist loads and refuses as designed **X220, 2026-12-14: all work** **X220, 2026-12-15: nothing with `/bin/false` in the warnings, after a suspend as well** |
| The phone's hotspot connects with the modem stack removed (no ModemManager process, no WWAN device) | process absent |
| `mount -t squashfs` of a file and a UDF image work (Windows or Blu-ray ISOs); physical optical drives work (the drivers are built into the kernel) | yes |
| IOMMU (A8) as described above, with the same list of devices | no |
| Re-run the service survey on the laptop (`systemctl list-units --type=service --state=running`): the VM has no Bluetooth, Wi-Fi, fingerprint reader, Thunderbolt or battery, so `bluetooth`, `wpa_supplicant`, `thermald`, `bolt`, `fprintd` and `upower`'s battery side never ran there. Nothing new should appear, and `geoclue`, `passim`, `fstrim` must not | VM only **X220, 2026-12-14: looks as expected** **X220, 2026-12-15: `geoclue` and `passim` inactive, `fstrim.timer` masked** |
| **Wi-Fi with iwd on the real radio** (the VM only had simulated ones): join your home WPA2 and, if you have one, a WPA3 network; the phone's hotspot; a hidden network (`quarkos-control`, `h`); suspend and resume (it reconnects); `ip link show wlan0` shows a random address that is the same after a reconnect and different on another network; `journalctl -k \| grep avc` has no `iwd_t` line. Also `quarkos-control`'s Wi-Fi tab (it uses `nmcli`, which was not run against the iwd backend) | simulated radios only |
| Enterprise Wi-Fi (802.1X) is not set up through NetworkManager any more: it needs an iwd network file (`/var/lib/iwd/<name>.8021x`, see `man iwd.network`) or `iwctl`. Only if you need it | no |

### Login and privilege

| Check | VM |
|---|---|
| Log in, lock with the lock screen (gtklock) and unlock; `run0 id` prints `uid=0` and a second `run0` within a few minutes does not ask again; `run0 passwd <user>` works, plain `passwd` fails (known). Keep a second tty (Ctrl+Alt+F3) open while testing the lock screen | swaylock unlock and `run0` yes |
| Five wrong passwords at the greeter, the lock screen and `run0` do not lock; the 10th within 15 minutes locks the account for 15 minutes (`faillock --user <name>`; `--reset` unlocks) | locking after the 10th yes |
| A USB stick and an SD card auto-mount for the user in the sway session; a FUSE mount (an AppImage, `sshfs`, `rclone mount`) works | stick yes |
| Twingate CLI: `run0 twingate setup`, then the client connects (its package depends on sudo, the services run as root) | no |
| QEMU bridged networking: `/etc/qemu/bridge.conf` allows the bridge, `-netdev bridge,id=n0,br=br0` gives the VM an address; `ls -l /usr/libexec/qemu-bridge-helper` shows `-rwsr-xr-x` | no |
| `lsinitrd /usr/lib/modules/*/initramfs.img \| grep -E "lvm\|mdraid"` prints nothing, `crypt` and `btrfs` are there, and the disk unlocks at boot | boots in the VM, no encrypted disk **X220, 2026-12-15: only the `--omit` argument mentions lvm and mdraid; `crypt`, `crypt-lib`, `btrfs` and `systemd-cryptsetup` are in; the disk unlocks at every boot** |

### The installer

| Check | VM |
|---|---|
| Boot the installer stick on the ThinkPad with Secure Boot **on** (the shim is Fedora's, signed by Microsoft; no key to enrol). The quarkos palette shows on the console and the text is not too small or too large at the panel's resolution | Secure Boot firmware yes **X220, 2026-12-14: NOT tested: the X220 has no Secure Boot, stays open for the X1; the console text was too big (16x32 font on a 1366 px panel) and Plymouth ran at a low resolution, see the log of 2026-12-14** |
| **Installer text size on the real panel** (new build 2026-12-14): the installer page is centred in a small font on a 1366 px panel and in the big 16x32 font on the 2880 px X1; tty2 (Alt+F2) has the same font. No blank cells in the text. `QUARKOS_FONT_DRY_RUN=1 /usr/libexec/quarkos/console-font` prints the font it would choose | live medium in the VM yes (1280 px: small font, centred, no stale cells); the real panels no |
| **Plymouth at the native resolution** (2026-12-14: `i915` and `xe` in the initramfs; taken out again on 2026-12-16, so the X220 is back to the low firmware mode before the unlock): the splash and the disk passphrase screen are sharp at the panel's native size from the first frame (on the X220 they were drawn at the firmware's low mode until `i915` loaded about 90 seconds later). `journalctl -b -k | grep -i -E "simpledrm|i915"` shows i915 loading within a few seconds of the kernel start | the image boots with the larger initramfs; the effect needs the real panel |
| **Hardware after the slim initramfs** (build a71844d9, 302 drivers left out of the initramfs only; they are still in the root file system and load when udev sees the hardware): Wi-Fi connects, sound plays, an SD card is recognised, the dock keyboard types the passphrase, the disk (NVMe or SATA) unlocks. `lsmod \| grep -E "iwlwifi\|ath\|cfg80211\|mac80211\|snd_hda\|rtsx\|sdhci"` shows the drivers loaded after boot. If the machine stops in the initramfs, the omit list is `etc/dracut.conf.d/92-quarkos-slim.conf` | fresh install boots in the VM, `lpfc` and `e1000` load from the root; no Wi-Fi, sound or card reader there |
| **Console font on the installed system** (drop-in `systemd-vconsole-setup.service.d/quarkos-font.conf`): a text console (Ctrl+Alt+F3) has the small font on the X220 and the 16x32 font on the X1. Check `journalctl -b -u systemd-vconsole-setup` shows the run | live medium yes; installed system not booted with this version |
| Keyboard page: pick the layout you type on, try accents and symbols in the test field. Then type the disk passphrase **at the first boot** with a symbol or an accented letter in it | the same layout at the boot prompt: see the record **X220, 2026-12-14: layout and symbols work (passphrase typing at the first boot not reported)** |
| Wi-Fi page with your real access point (WPA2 and WPA3): scan, pick, password, "connecting" ends well. The saved profile connects after the first boot | no real radio **X220, 2026-12-14: works** |
| Install onto the internal NVMe: all nine steps finish, the recovery key page shows, the stick can be removed, the first boot asks for the passphrase and shows the greeter | install and boot in the VM yes, 40 GiB disk **X220, 2026-12-14: installed correctly (on the X220's disk, which is not an NVMe)** |
| `lsblk` after the install shows four partitions' worth: EFI, `/boot`, one LUKS volume that fills the rest of the disk, and **no** scratch partition; `df -h /` shows the whole size | grows to the end of the disk yes |
| A machine with 8 GiB of memory installs without trouble (the installer needs 2 GiB, the image is read from the stick in place) | 4 GiB guest yes |
| `/etc/chrony.conf` still holds the three NTS servers and `chronyd` is enabled; `quarkos-dns` shows `strict` and the servers you chose | files checked in the VM |
| The installed system follows `localhost/quarkos:dev`, which exists nowhere: `bootc upgrade` says so. That is expected until a registry exists | by design |

### Your own account and tools

| Check | VM |
|---|---|
| An existing account: `quarkos-home status`, then `quarkos-home apply` | on test homes |
| Anything of yours that needs a user namespace outside Brave and podman (`bwrap`, `unshare`, headless Chromium or Playwright from mise, Electron apps) fails with "Permission denied" and `avc: denied { create } ... tclass=user_namespace` in `journalctl`. Decide per tool whether that is acceptable | `unshare` refused **X220, 2026-12-15: `unshare -U` as the session's own SELinux domain: `Permission denied`** |
| Scripts of yours that call `sudo` fail with "command not found" on purpose: change them to `run0` | yes |
| Debugging: `strace -p <other pid>` and `gdb -p` as the user fail (ptrace scope 1), as root also (`deny_ptrace`); `strace cmd` and `gdb ./prog` still work. Switch off when needed: `run0 setsebool deny_ptrace off` | yes **X220, 2026-12-15: `ptrace_scope` 1 and `deny_ptrace` on; `strace` and `gdb` are not in the image, so the commands themselves were not run** |

## Open projects (not a test)

| ID | Question or work |
|---|---|
| J1, J2 | done in the source on 2026-12-16 (see above): `policy.json` default reject, the quarkos registry allowed only with the cosign signature, `registries.d` reads the signatures next to the image, local transports accepted for archives; the GitHub workflow signs with cosign v2 (the form containers/image verifies). The key pair is kept outside the repository; the private key and its password are repository secrets. Pinning the workflow actions by commit is not done |
| J3 (rest) | the staging timer exists (`quarkos-os-status.timer` stages with `bootc upgrade` and never reboots); what was missing was a registry to follow, now `ghcr.io/htcosta/quarkos-tst`. Left: switch the X220 to it (`run0 bootc switch ghcr.io/htcosta/quarkos-tst:stable`) and see a newer image staged by the timer |
| Bootloader | GRUB stays. systemd-boot with Secure Boot was researched and booted in the VM, but needs the composefs backend, a shim we place ourselves and an enrolled key: [Bootloader research](/admin/build/bootloader-research/). Revisit when bootc supports it on the ostree backend and shim trusts Fedora's systemd-boot |
| Updates that add SELinux types | fixed 2026-12-13: `unconfined_service_t` and `initrc_t` have `capability2 mac_admin` (`quarkos.te`), so `bootc upgrade` or `switch` from a systemd unit works when the new image brings a type the running policy does not know. The interactive `run0 bootc upgrade` never needed it. Takes effect for the update **after** the one that carries it: a machine that still runs an older image needs `setenforce 0` for that one update, a fresh install does not | VM, both unit shapes, with and without the rule |
| Installer on the laptop | `quarkos-install` has run end to end in the VM only (see the checklist): the Wi-Fi page with real access points, and the first boot on the ThinkPad |
| mise lock | the shipped lock pins the versions of 2026-12-12 and ages; refresh procedure in the [VM test record](/admin/hardening/test-record/) |
| Image | done: `quarkos-sway-ef14eb17` carries the documentation move, the VPN generator fix and the keyboard wiring (in-build audit 127 OK / 0 FAIL, lint clean) |
