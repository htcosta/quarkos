---
title: "Hardening inventory"
description: "What the image hardens, item by item, with the decision and status of each."
sidebar:
  order: 20
---

Source studied: https://secureblue.dev/features and the repo https://github.com/secureblue/secureblue (commit d2753f9, 2026-12-11: `files/system`, `recipes/common`, `files/scripts`).
Compared against: the quarkos image as built 15 hours ago (Fedora 45, kernel 7.3.8-300.fc45), inspected inside the image.
This page is the original proposal list, kept as the record of what was asked and decided. It is not the current state: see [Hardening overview](/guide/security/overview/) for what is in the image now, and [Decisions, tests and open items](/admin/hardening/deferred/) for the results. Items held back or still to test are tracked in [Decisions, tests and open items](/admin/hardening/deferred/). Each item has an ID so you can answer "apply A1, A3, skip B2, ...".

Recommendation key: **APPLY** (do as is), **MODIFY** (apply with the change described), **DECIDE** (a decision that changes how the laptop behaves), **SKIP** (not applicable or not worth it).

## What the image already has (no work needed)

SELinux enforcing (targeted), Secure Boot with signed kernel, LUKS with passphrase, no sshd, no cups, no avahi, no sssd, no rpcbind/NFS server, no Flatpak, no package manager at runtime (dnf5 removed), Yama and BPF defaults of Fedora, `INIT_ON_ALLOC_DEFAULT_ON`, `RANDOMIZE_KSTACK_OFFSET_DEFAULT`, `SLAB_FREELIST_HARDENED`, `HARDENED_USERCOPY`, `SHUFFLE_PAGE_ALLOCATOR` and slab merging off in the kernel config, systemd-coredump present but not disabled.

## Not applicable to quarkos (listed so nothing looks forgotten)

- Their hardened kernel build (patches: `crypto.af_alg_restrict`, OpenPaX `kernel.pax.softmode`, `proc_mem.force_override` on some builds). We stay on the stock Fedora kernel. Their sysctl lines for those keys do nothing here and are left out.
- Trivalent browser (we use Brave), Flatpak lockdown and Flathub setup (no Flatpak), Homebrew and brew-proxy (we use mise), GNOME and KDE tweaks, Nvidia images, VPN-provider ujust helpers, `ujust` toggles (see T2 for a small replacement).

---

## A. Kernel command line (`/usr/lib/bootc/kargs.d`, added next to our quiet-boot args)

Our boot file keeps `rhgb quiet loglevel=3` and the console colours. secureblue's `loglevel=0` is not taken.

| ID | Change | State now | Cost or risk | Rec |
|---|---|---|---|---|
| A1 | `init_on_free=1` (zero memory on free; `init_on_alloc=1` is already the default) | off | a few percent CPU on allocation-heavy work | APPLY |
| A2 | `vsyscall=none`, `vdso32=0` | vsyscall emulation on, 32-bit vDSO on | breaks only ancient static binaries and 32-bit code | APPLY |
| A3 | `pti=on`, `spectre_v2=on`, `spec_store_bypass_disable=on`, `ssbd=force-on`, `l1d_flush=on`, `kvm-intel.vmentry_l1d_flush=always` | `auto` (decided by CPU) | force-on of mitigations the CPU may not need; some CPU cost | MODIFY: only `pti=on`, `spectre_v2=on`, `spec_store_bypass_disable=on`; skip the forced `ssbd` and L1D flushes |
| A4 | `mitigations=auto,nosmt` and `l1tf=full,force` (turns SMT, hyperthreading, off) | SMT on | halves the thread count: builds, `mise install`, VMs are visibly slower on an X1 | DECIDE (security vs. speed; default would be skip) |
| A5 | `random.trust_cpu=off`, `random.trust_bootloader=off` | trusted | none visible | APPLY |
| A6 | `module.sig_enforce=1` | not enforced | blocks any unsigned module; all Fedora modules are signed, but a future DKMS or akmod module would need signing | APPLY |
| A7 | `lockdown=confidentiality` (Secure Boot already gives `integrity`) | integrity | no hibernation, no `/dev/mem`, `perf`/`bpftrace` limited, no reading kernel memory | DECIDE (apply: the laptop uses suspend, not hibernate) |
| A8 | `iommu=force`, `iommu.strict=1`, `iommu.passthrough=0`, `intel_iommu=on` (the `kvm_amd.*` ones are AMD only) | passthrough or lazy | DMA attack protection (Thunderbolt, PCIe); small I/O cost; very rare device quirks | APPLY (Intel args only) |
| A9 | `slab_nomerge`, `page_alloc.shuffle=1`, `randomize_kstack_offset=on`, `hash_pointers=always` | already default in the kernel config except `hash_pointers` | none | APPLY (cheap, makes it explicit) |
| A10 | `slab_debug=FZ` (red zones and poisoning) | off | measurable slowdown, secureblue accepts it | SKIP |
| A11 | `rd.shell=0`, `rd.emergency=halt`, `systemd.ssh_auto=no` | emergency shell available | no root shell from the initramfs if boot fails (recovery then needs the live ISO) | APPLY |
| A12 | `proc_mem.force_override=ptrace` | not set | needs a kernel that has the option; Fedora 7.3 config does not list it | SKIP until verified on the real kernel |

## B. sysctl (`/usr/lib/sysctl.d/55-quarkos-hardening.conf`)

| ID | Change | Risk for you | Rec |
|---|---|---|---|
| B1 | Network: `tcp_syncookies`, `tcp_rfc1337`, `icmp_echo_ignore_broadcasts`, `icmp_ignore_bogus_error_responses`, `rp_filter=1`, no ICMP redirects, no source routing, `log_martians`, `arp_ignore=2`, `arp_filter`, `drop_gratuitous_arp`, IPv6 privacy `use_tempaddr=2`, `bpf_jit_harden=2`, `net.mptcp.enabled=0` | `rp_filter=1` can break asymmetric routing with some VPNs (NetBird, Twingate); test with them | APPLY, then test VPNs |
| B2 | `tcp_timestamps=0` | slightly worse TCP under high loss; hides uptime | APPLY |
| B3 | `icmp_echo_ignore_all=1` (host does not answer ping, IPv4 and IPv6) | you cannot ping your own laptop from the LAN while debugging | DECIDE (default: skip, the firewall zone in F1 already drops it) |
| B4 | Kernel info leaks: `kptr_restrict=2`, `dmesg_restrict=1`, `kernel.printk=3 3 3 3`, `perf_event_paranoid=3`, `unprivileged_bpf_disabled=1`, `kexec_load_disabled=1`, `sysrq=0`, `dev.tty.ldisc_autoload=0`, `vm.unprivileged_userfaultfd=0`, `oops_limit`/`warn_limit=100`, `kernel.panic=-1` | `perf_event_paranoid=3` stops unprivileged `perf` (developer profiling needs root) | APPLY |
| B5 | `kernel.yama.ptrace_scope=1` (Fedora ships 0) | `strace -p` and `gdb -p` on a non-child process need root; `strace cmd` and `gdb cmd` still work | APPLY |
| B6 | `kernel.io_uring_disabled=2` | libuv (Node) falls back to its thread pool; fine. A tool that insists on io_uring would fail | APPLY |
| B7 | Files: `fs.suid_dumpable=0`, `protected_regular=2`, `protected_fifos=2`, `fs.binfmt_misc.status=0` (+ their udev rule) | binfmt_misc off breaks `qemu-user` emulation (not installed) | APPLY |
| B8 | Memory: `vm.mmap_rnd_bits=32`, `vm.mmap_rnd_compat_bits=16`, `vm.max_map_count=1048576`, `vm.mmap_min_addr=65536` | `max_map_count` is also needed by hardened_malloc (E1) | APPLY |
| B9 | `kernel.core_pattern=\|/bin/false` plus no coredumps (see G5) | no core files for debugging; re-enable by hand when needed | APPLY |
| B10 | `crypto.af_alg_restrict=2`, `kernel.pax.softmode=1` | need secureblue's patched kernel | SKIP |

## C. Kernel module blacklist (`/usr/lib/modprobe.d/quarkos-blacklist.conf`, `install <module> /bin/false`)

secureblue ships 772 lines. Taken as a whole they would break things you use, so the list is applied by group. A module you need later can be allowed with a one-line file in `/etc/modprobe.d` (an `install` line in `/etc` overrides the one in `/usr/lib`).

| ID | Group (examples) | Breaks | Rec |
|---|---|---|---|
| C1 | Unused network protocols: dccp, sctp, rds, tipc, ax25, netrom, x25, rose, decnet, ipx, appletalk, atm, batman-adv, mctp, 802154 | nothing on a laptop | APPLY |
| C2 | Legacy filesystems: cramfs, freevxfs, jffs2, hfs, hfsplus, reiserfs, adfs, affs, befs, jfs, minix, nilfs2, ocfs2, romfs, ubifs, sysv, ufs, gfs2, zonefs, ecryptfs, coda, ceph, orangefs | only if you mount such disks | APPLY |
| C3 | `squashfs`, `udf` | squashfs: mounting AppImages or ISO payloads; udf: some USB sticks and DVDs | DECIDE (default: skip both) |
| C4 | Network filesystems: cifs, nfs and all nfs helpers, ksmbd, kafs, `9p` family, sunrpc | mounting a NAS or an SMB/NFS share, 9p file sharing with VMs | DECIDE (do you mount NAS shares or share folders with VMs? if not, APPLY) |
| C5 | DMA buses: firewire (all), thunderbolt, thunderbolt_net | the ThinkPad dock, if it is Thunderbolt/USB4 (USB-C video and ethernet through a TB dock stop) | DECIDE (firewire APPLY; thunderbolt only if you do not use a dock) |
| C6 | Bluetooth: `bluetooth`, `btusb` | all Bluetooth (headset, mouse). The image enables bluetooth and blueman today | DECIDE (default: skip; the whole group is then a conscious choice) |
| C7 | IPsec and tunnels: esp4/6, ah4/6, xfrm_*, af_key, ip_vti, ipcomp, l2tp_* (also covers the "dirtyfrag" mitigation) | IPsec and L2TP VPNs. WireGuard, NetBird, Twingate and Tailscale are unaffected (they use WireGuard or userspace tunnels) | APPLY (DECIDE if you use an IPsec/L2TP VPN) |
| C8 | Optical and misc: `cdrom`, `sr_mod`, gnss, `ath_pci`, x86-android-tablets, rxrpc | optical drive | APPLY |
| C9 | Legacy interfaces: parport, lp, ppdev, floppy, gameport, joystick drivers (joydev and ~30 more) | game controllers (joydev) | MODIFY (apply, but keep `joydev` allowed) |
| C10 | Debug and test modules: mce-inject, hwpoison-inject, aer_inject, scsi_debug, vkms, vimc, vivid, dummy_hcd, nandsim, netconsole, usb_debug | nothing | APPLY |
| C11 | Hardware you do not have: CAN bus, RDMA/InfiniBand, GPIB, DVB tuners (~250), IR remotes (rc-*, ~150), old webcams (gspca), analog TV, radio, NFC, smc | webcams of the gspca family (the built-in X1 camera is uvcvideo, not blocked) | APPLY |
| C12 | initramfs: omit the firewire and thunderbolt drivers (`dracut.conf.d`) | follows C5 | follows C5 |

## D. Privilege and setuid

State now: 17 setuid files (`sudo`, `su`, `pkexec`, `mount`, `umount`, `passwd`, `chsh`, `chfn`, `chage`, `gpasswd`, `newgrp`, `fusermount3`, `unix_chkpwd`, `pam_timestamp_check`, `grub2-set-bootflag`, `polkit-agent-helper-1`, `qemu-bridge-helper`). `run0` is already there (systemd 262).

| ID | Change | Risk | Rec |
|---|---|---|---|
| D1 | Remove the setuid bit from everything under `/usr` at build time (their `removesuid.sh`, with a short allow list) and give file capabilities where a helper still needs privilege: `fusermount3 cap_sys_admin`, `unix_chkpwd cap_dac_read_search,cap_audit_write` (needed by swaylock and greetd to check your password) | `mount`/`umount` by users stop (udisks2 does removable media); `passwd` for your own account then runs through `run0 passwd`; every case needs a test in the VM | APPLY, with a boot test of: login, swaylock, USB stick mount, `run0`, `passwd` |
| D2 | Remove `sudo`, `su`, `pkexec`, `chsh`, `chfn`; use `run0`. `polkit-agent-helper-1` setuid replaced by the socket-activated `polkit-agent-helper.socket` | muscle memory and scripts using `sudo` (including the image's own scripts and docs); no graphical polkit agent exists in sway, `run0` then asks for the password on the terminal, which works | DECIDE. If yes: also add an alias `sudo=run0` in `/etc/quarkos/zshrc` and a message when `sudo` is typed |
| D3 | `qemu-bridge-helper` setuid: part of D1 (libvirt bridged networking is not used) | none unless you use libvirt bridges | APPLY |

## E. Memory allocator

| ID | Change | Risk | Rec |
|---|---|---|---|
| E1 | hardened_malloc (GrapheneOS allocator) loaded for every process through `/etc/ld.so.preload`, plus `libno_rlimit_as` for programs that set `RLIMIT_AS`. It is not in Fedora (secureblue ships it from their COPR). Options: build it from the pinned upstream tag inside the image build (needs `gcc` and `make` in the same RUN as the Go build, then removed, the way we already do it) with the source checked by commit hash | Biggest behaviour change in this list: more RAM per process, a few percent speed, rare crashes in software that does odd things with memory. Go and Rust binaries and Chromium (own allocators) are not affected; Node, Python, JVM tools are. `with-standard-malloc <cmd>` (small wrapper, from secureblue) is the escape hatch | DECIDE (default: apply, after a test of your mise toolchain and Brave in the VM) |

## F. SELinux

| ID | Change | Risk | Rec |
|---|---|---|---|
| F1 | `setsebool -P deny_ptrace=on container_allow_ptrace=off` (nobody can ptrace, not even root, except containers if allowed) | `gdb`/`strace -p` as root stop; `strace cmd` as the same user keeps working under B5. Debugging toggle needed | DECIDE (default: apply) |
| F2 | Socket-class denial CIL modules: deny AF_ALG (kernel crypto API), IPsec key sockets, obscure and packet-radio protocol families, audit sockets for the rest | very low for a desktop | APPLY, but these `.cil` files are not in the public repo clone that was read (the build script refers to a `selinux/` directory that is not in it), so we write the equivalent rules ourselves and test them; it is custom policy work |
| F3 | User-namespace restriction: SELinux denies `userns_create` for the unconfined domain and the container domain, with exceptions for the browser | Brave and rootless podman need user namespaces; without a browser exception Brave's sandbox fails. We would have to write and maintain a Brave exception | DECIDE (default: defer; do it together with "confine Brave" below) |
| F4 | Confine Brave in its own SELinux domain (their `trivalent-selinux` idea) | a policy project of its own | DECIDE (later phase) |

## G. Services and attack surface

Enabled today and not needed on a one-user laptop, per secureblue's disable/mask lists and an inspection of the unit files:

| ID | Unit(s) | Note | Rec |
|---|---|---|---|
| G1 | `systemd-homed`, `systemd-homed-activate`, `systemd-homed-firstboot` | enabled in our image, not used | APPLY (disable and mask) |
| G2 | `rpm-ostree-countme.timer/.service` | Fedora's anonymous usage counter | APPLY (mask) |
| G3 | `systemd-report-*.socket` (8 listening sockets), `systemd-sysupdate-notify-*.socket`, `systemd-journalctl-metrics.socket`, `systemd-resolved-monitor/varlink` | new systemd telemetry/notification sockets nobody asked for | MODIFY: mask the report and sysupdate-notify ones; leave the resolved ones |
| G4 | `lvm2-monitor`, `lvm2-lvmpolld.socket`, `dm-event.socket`, `lvm-devices-import`, `mdmonitor`, `raid-check.timer` | only needed with LVM or RAID; the X1 install is LUKS on one disk (check before removing) | DECIDE (verify the disk layout, then remove the packages) |
| G5 | Coredumps: `DumpCore=no` (system and user manager), `limits.d` core 0, `systemd-coredump` masked | see B9 | APPLY |
| G6 | `ModemManager` (secureblue masks it) | the image has WWAN support on purpose (X1 with a modem) | DECIDE (keep if the laptop has a WWAN card) |
| G7 | `bluetooth`, `geoclue`, `uresourced`, `low-memory-monitor`, `thermald` (secureblue masks them) | `thermald` helps Lenovo thermals, `bluetooth` follows C6 | SKIP (keep as is) |
| G8 | `pcscd.socket` | smartcards; leave if you use a YubiKey | KEEP (decided 2026-12-13: a YubiKey is used with `ykman`; confirmed 2026-12-17: the YubiKey tools stay in the image) |
| G9 | `systemd-sysext`, `systemd-confext` | we do not use extensions | APPLY (disable) |
| G10 | `fuse2` removal | not installed | nothing to do |
| G11 | `geoclue.service` | a location service that only `xdg-desktop-portal` asks for; the Location portal now answers no (overrides the G7 decision for geoclue) | DONE 2026-12-13 (mask) |
| G12 | `fstrim.timer`, `fstrim.service` | discards are not passed through LUKS, so a weekly `fstrim` cannot do anything. For TRIM you would first have to allow discards on the volume, which leaks which blocks are free | DONE (mask) |
| G13 | `rpmdb-rebuild.service` | runs only when `/usr/lib/sysimage/rpm/.rebuilddb` exists (a one-time database format migration); the rpm database is sqlite already | DONE (mask) |
| G14 | nine systemd control sockets: `sysupdate`, `sysinstall`, `factory-reset`, `cryptenroll`, `bootctl`, `sysext`, `storage-block`, `storage-fs`, `mute-console` | root-owned sockets of features this system does not use. `systemd-repart.socket` stays (bootc's first-boot disk growth may use it) | DONE (mask), VM-tested |
| G15 | package `passim` | shares firmware metadata with other machines on the local network; `fwupd` works without it (tested) | DONE (removed) |
| G16 | user units `xdg-document-portal` and `at-spi-dbus-bus`, and `NO_AT_BRIDGE=1 GTK_A11Y=none` in the session and greeter scripts | the document portal (a FUSE mount) exists for Flatpak sandboxes and there is no Flatpak; the accessibility bus is for screen readers (no screen reader is shipped). `xdg-permission-store` stays: the portals keep their permission decisions there | DONE (mask), VM-tested |
| G18 | `fprintd`, `fprintd-pam`, `libfprint` | fingerprint login is not wanted (not a secret, skips the password rule; the YubiKey is the second factor). They were installed by the hardware block of `build.sh`, which no longer names them | DONE 2026-12-13 (not installed) |
| G19 | Wi-Fi through `iwd`, `wpa_supplicant` removed; `ead.service` masked | decision 2026-12-13 (WPA2/WPA3 personal is all that is needed). iwd scores 6.0 against 9.4 in `systemd-analyze security`, is much smaller, and runs in its own SELinux domain `iwd_t`, which is the one other exception to the AF_ALG rule (F2). Cost: wired 802.1X and MACsec are gone; the Wi-Fi MAC policy (H3) is done by iwd now | DONE 2026-12-13, VM-tested with simulated radios |
| G17 | `quarkos-motd` scans | `grype` (about 200 MB for a few minutes) ran after every login | DONE: the slow scans run at most once in 23 hours, the unit has `MemoryHigh=400M` |

## H. Network

| ID | Change | Risk | Rec |
|---|---|---|---|
| H1 | firewalld: replace the default zone (`public` allows ssh, mdns, dhcpv6-client inbound) with a zone that allows nothing inbound, with `<forward/>` so containers and VPN forwarding still work | none; no service listens anyway | APPLY |
| H2 | NetworkManager: `ipv6.ip6-privacy=2` | none | APPLY |
| H3 | MAC randomization for Wi-Fi scans and per connection (`wifi.cloned-mac-address=random` for new networks, stable per network) | captive portals and MAC-filtered networks (the lab) need a per-connection exception | DECIDE (default: Wi-Fi scan randomization on, per-connection random on, ethernet untouched) |
| H4 | systemd-resolved: LLMNR off (`10-disable-llmnr.conf`), mDNS off | Windows name lookups on LAN stop | APPLY |
| H5 | NetworkManager.service sandbox drop-in (`ProtectSystem=strict`, `ProtectHome`, capability and syscall filters, `MemoryDenyWriteExecute`) | can break the NetBird/Twingate/WireGuard plugins or dispatcher scripts; needs a test with both | MODIFY (apply after testing, drop what fails) |
| H6 | DNS: `unbound` with DNS over TLS and local DNSSEC through `dnsconfd`, replacing systemd-resolved | large change; interacts with NetBird and Twingate DNS and the lab's internal zones | DECIDE (default: defer) |
| H7 | Time: chrony with NTS servers, `minsources 3`, `cmdport 0`, `noclientlog` (their `chrony.conf`) | needs outbound UDP/TCP 4460 to the NTS servers; their list includes a NIST plain-NTP source | MODIFY (NTS-only list of our own choosing) |
| H8 | `crypto-policies` to `FUTURE:RSA2048` | rejects SHA-1, 1024-bit DH and some old internal certificates; test against GitLab, the registry, NetBird, Twingate | MODIFY (apply after testing the lab hosts) |

## I. Accounts and authentication

| ID | Change | Rec |
|---|---|---|
| I1 | `faillock` through authselect (`with-faillock`); secureblue: lock 24 h after 50 failures, even root | MODIFY: 10 failures, 15 minutes, applies to the lock screen, greetd and `run0`; no permanent lockout of a one-person laptop |
| I2 | `pwquality`: they require 8 characters with all four classes | MODIFY: minimum 14, no class rules (length matters more), `enforce_for_root` |
| I3 | `login.defs`: `UMASK 027`, `YESCRYPT_COST_FACTOR 8` | APPLY (new files in your home are not world-readable) |
| I4 | USBGuard (`usbguard`, `usbguard-notifier`, a policy that blocks new USB devices until allowed) | DECIDE: it is the most effective protection against a malicious USB stick or cable, and also blocks a new mouse or dock until you allow it. The notifier needs a notification path (mako works). Default: install, learn mode with a generated policy of your current devices, then block |
| I5 | LUKS unlock by the TPM2, with a PIN or alone | done: `systemd-cryptsetup` with the TPM token, sealed to PCR 7, chosen in the installer and changed with `quarkos-tpm`; clevis and `tpm2-tools` stay out. FIDO2 is not offered. See [Disk unlock](/guide/security/disk-unlock/) | done |

## J. Supply chain (the image and what it runs)

| ID | Change | Rec |
|---|---|---|
| J1 | Container policy (`/etc/containers/policy.json`): default `reject`, allow only signed images (`sigstoreSigned`) from named registries, `insecureAcceptAnything` nowhere; per-registry `registries.d` files. State now: no policy file at all | APPLY. The allow list: quay.io (Fedora), our own registry once it exists (J2)**Done in the source 2026-12-16:** `etc/containers/policy.json` (reject by default; `ghcr.io/htcosta/quarkos-tst` only by cosign signature with `etc/pki/containers/quarkos-cosign.pub`; the local transports containers-storage, oci-archive, oci, dir and docker-archive accepted, because they are files an administrator chose; no `insecureAcceptAnything` for any registry). The shipped Red Hat entries are gone, nothing here pulls from them. Rootless podman reads `~/.config/containers/policy.json` first, so a user who wants to pull other images writes their own; `quarkos-audit` checks the system file |
| J2 | Sign the quarkos image with cosign and make `bootc` verify the signature when it pulls updates (their `secureblue-signing` module; this is the pending "registry plus signing" item) | APPLY (needs the registry decision)**Done in the source 2026-12-16:** a cosign key pair (EC P-256), public half in the image, private half and password as repository secrets, signed by `.github/workflows/pipeline.yml` with cosign v2.5.3 (`--tlog-upload=false`: the signature is the old tag form `sha256-<digest>.sig` that containers/image reads; cosign v3 writes another form by default) |
| J3 | `bootc` automatic update: today `bootc-fetch-apply-updates.timer` is enabled; secureblue only enables `rpm-ostreed-automatic.timer` (stage updates) and `fwupd-refresh.timer` | MODIFY: keep staging, no automatic reboot; keep `fwupd-refresh.timer` for ThinkPad firmwareThe masked apply timer and the staging timer are in place (see [Updates](/guide/using/updates/)); the registry to follow is `ghcr.io/htcosta/quarkos-tst` |
| J4 | https for all package mirrors (`httpsmirrors.sh`) | nothing to do (no package manager at runtime; build-time repos are https) |

## K. Desktop (sway)

| ID | Change | Risk | Rec |
|---|---|---|---|
| K1 | `xwayland disable` in sway (secureblue's sericea default) | X11-only apps stop. Recent Chromium picks Wayland by itself under sway, but it has not been checked that Brave does here (test it in the VM first); also check any other X11-only app you use | DECIDE (default: apply, keep a one-line way back) |
| K2 | No thumbnailers: mask `tumblerd`, remove PDF and video thumbnailers | no file previews; the image has no tumbler today | APPLY (check `ffmpegthumbnailer` and `gdk-pixbuf` thumbnailers are not present) |
| K3 | Bubblejail (sandbox for apps) | not in Fedora (their COPR) | SKIP |

## T. Tooling

| ID | Change | Rec |
|---|---|---|
| T1 | `quarkos-audit`: a read-only command that checks every setting above (sysctl values, kargs on `/proc/cmdline`, modprobe lines, setuid files, services, firewall zone, SELinux booleans, mise settings) and prints OK or what differs; run in the VM test and on the laptop. secureblue ships the same idea as `ujust audit-secureblue` | APPLY (it is also how each item is verified before it is tested on hardware) |
| T2 | `quarkos-hardening` toggle script for the ones you may flip later (SMT, lockdown, Bluetooth and Thunderbolt modules, MAC randomization), writing a file in `/etc` or a `rpm-ostree kargs`-style change. secureblue has `ujust` toggles | DECIDE (only if you want runtime switches; otherwise you edit a file) |

---

## Suggested order, if you approve

1. **Phase 1, low risk, no behaviour change you would notice:** A1, A2, A3, A5, A6, A8, A9, A11, B1, B2, B4, B6, B7, B8, G1, G2, G3, G5, G9, H1, H2, H4, I3, C1, C2, C8, C10, C11, T1.
2. **Phase 2, needs a test in the VM and your answers:** B5, B9, C9, D1, D2, E1, F1, F2, H3, H5, H7, H8, I1, I2, K1, K2.
3. **Phase 3, projects of their own:** J1 and J2 (registry and signing), I4 (USBGuard), F3 and F4 (userns and Brave), H6 (DNS).

The decisions needed before anything is written (every `DECIDE` above): A4 SMT, A7 lockdown, B3 ping, C3 squashfs/udf, C4 network filesystems and 9p, C5 Thunderbolt dock, C6 Bluetooth, D2 sudo removal, E1 hardened_malloc, F1 ptrace boolean, G4 LVM/RAID, G6 modem, G8 smartcards, H3 MAC randomization, H6 DNS, I4 USBGuard, K1 Xwayland, T2 toggles.

---

## Phase 1 status (implemented 2026-12-12)

Approved with three changes: A8 (IOMMU) and B1 (network sysctls) were held back for testing (see [Decisions, tests and open items](/admin/hardening/deferred/)), and H1 became "no firewalld, nftables only".

| Done | Where |
|---|---|
| A1 A2 A3 A5 A6 A9 A11 | `system_files/usr/lib/bootc/kargs.d/20-quarkos-hardening.toml` (17 arguments after later additions) |
| B2 B4 B6 B7 B8 | `system_files/usr/lib/sysctl.d/55-quarkos-hardening.conf` (24 settings after later additions), `usr/lib/udev/rules.d/99-quarkos-hardening.rules` (binfmt_misc) |
| C1 C2 C8 C10 C11 | `system_files/usr/lib/modprobe.d/quarkos-blacklist.conf` (642 modules at first; 738 after Phase 2a and the removal of modules that are built into the kernel; secureblue's 758 minus the groups decided to allow) |
| G1 G2 G3 G9 G11 G12 G13 G14 | `system_files/usr/share/quarkos/hardening/{masked,disabled}-units`, applied by a block in `build_files/build.sh` |
| H1 | firewalld is no longer installed or enabled; `system_files/etc/nftables/quarkos.nft` (one table `inet quarkos`), `etc/sysconfig/nftables.conf`, `usr/lib/systemd/system/nftables.service.d/quarkos.conf` (reload and stop touch only our table); `nftables.service` enabled in `build.sh` |
| H2 H4 | `usr/lib/NetworkManager/conf.d/40-quarkos.conf`, `usr/lib/systemd/resolved.conf.d/10-quarkos.conf` |
| I3 | `build.sh` edits `/etc/login.defs` (UMASK 027, YESCRYPT_COST_FACTOR 8) |
| T1 | `system_files/usr/bin/quarkos-audit` (`--static` runs at the end of the image build and fails the build when something is missing) |

Tested without building the image: the nftables ruleset in network namespaces (all ports closed on IPv4 and IPv6, ping dropped, neighbour discovery works, outbound and DHCP-style replies work, loads twice, reload keeps other tables); the build.sh block and `quarkos-audit --static` in a `fedora-bootc:45` container (30 OK, and a removed mask or changed value makes it FAIL); NetworkManager, systemd-sysctl, udev and modprobe parse the new files. Everything that was tested on a booted image is in [VM test record](/admin/hardening/test-record/); what still needs the laptop is in [Decisions, tests and open items](/admin/hardening/deferred/).

## Phase 2a status (implemented 2026-12-12)

Decisions and the tests each needs: [Decisions, tests and open items](/admin/hardening/deferred/) ("State of every item"). Files: `kargs.d/20-quarkos-hardening.toml` (A7 lockdown), `sysctl.d/55-quarkos-hardening.conf` (B5 ptrace_scope, B9 core_pattern),
`limits.d/60-quarkos-no-coredump.conf` and `system.conf.d` / `user.conf.d` (G5), `modprobe.d/quarkos-blacklist.conf` regenerated by `scripts/gen-modprobe-blacklist.py` (743 modules at that point, 738 now: C4 network filesystems except 9p,
C5 firewire, C7 IPsec and L2TP, C9 legacy ports and joysticks; allowed: squashfs, udf, Thunderbolt, Bluetooth, 9p, joydev), `etc/dracut.conf.d/91-quarkos-hardening.conf` (firewire out of the initramfs),
`etc/security/faillock.conf` and `pwquality.conf.d/10-quarkos.conf` (I1, I2), masked units added (coredump, bootc auto-apply timer), `etc/systemd/user/tumblerd.service` -> /dev/null (K2). `build.sh`: lvm2, mdadm,
the modem stack and `NetworkManager-bluetooth` removed (G4, G6), `authselect enable-feature with-faillock`, `setsebool -P deny_ptrace=on` (F1), `fwupd-refresh.timer` enabled (J3).
`container_allow_ptrace` from secureblue does not exist in Fedora's policy (it comes from their own policy module), so only `deny_ptrace` is set.

## Decisions after the first VM boot (2026-12-12)
A7 is `lockdown=integrity` (not confidentiality); K1: the Xwayland package is removed from the image; E1 hardened_malloc is kept in the repo (`build_files/optional/`, [hardened_malloc](/admin/hardening/hardened-malloc/)) and not enabled; H5 (NetworkManager sandbox) waits for a test on the real laptop; journal noise from the module blocks and from the masked systemd-homed is removed.

## I4 and I5 (2026-12-12)
I5 is no longer FIDO2: FIDO2 disk unlock is dropped and the TPM unlock replaces it (2026-12-15, see [Disk unlock](/guide/security/disk-unlock/)). I4 USBGuard is implemented in the repo: see "I4 USBGuard: design" in [VM test record](/admin/hardening/test-record/) for the behaviour and the tests.

## H6 (2026-12-12)
DNS over TLS is implemented with systemd-resolved (not unbound and dnsconfd): see "H6 DNS over TLS: design and tests" in [VM test record](/admin/hardening/test-record/).

## F2 and F3 (2026-12-12)
Implemented and verified with SELinux enforcing: see "F2 and F3" in [VM test record](/admin/hardening/test-record/). F4 (confining Brave) was done afterwards, see below.

## F4 and the home folder layout (2026-12-12)
All three F4 options implemented and verified with SELinux enforcing (see "F4: Brave confinement and the home folder layout" in [VM test record](/admin/hardening/test-record/)). The home folder has only `downloads` (with `screenshots`) and `data`; nothing creates the XDG folders.

## mise provenance (2026-12-12)
Enforced with a locked global scope, `quarkos-mise lock` (audit against `~/.config/mise/provenance.toml`, rollback on failure) and a shipped starting lock; see "mise provenance enforcement" in [VM test record](/admin/hardening/test-record/).

## L1: user access to the display wires, for monitor brightness (2026-12-16)

**Decision.** The user who is logged in at the screen may use the I2C buses of the video connectors. quarkos-control uses them to set the brightness of an **external monitor** over DDC/CI (VCP feature `0x10`, code in `control/internal/backend/ddc.go`). A laptop panel has a backlight that `brightnessctl` drives; a monitor has none, so without this the only way to change its brightness is the buttons on the monitor. quarkos talks DDC/CI itself and does not ship `ddcutil`.

**What is in the image**

- `/usr/lib/udev/rules.d/60-quarkos-ddc.rules`: `SUBSYSTEM=="i2c-dev", ATTRS{class}=="0x03*", TAG+="uaccess"`. The `uaccess` tag gives the user of the active seat a read and write ACL on the device file. The condition is the one ddcutil's own rule uses: only buses whose parent is a display-class PCI device (class `0x03...`).
- `/usr/lib/modules-load.d/quarkos-i2c-dev.conf`: loads `i2c-dev` at boot, so the `/dev/i2c-N` files exist. `i2c-dev` is not in the module blacklist.

**What it grants.** Read and write on `/dev/i2c-N` for the buses of the graphics card: the DDC and DisplayPort AUX buses of every connector (on the X220: the LVDS panel, VGA, HDMI and DisplayPort buses). A program running as you can send DDC/CI messages to a monitor and read its EDID.

**What it does not grant.** Every other I2C bus stays `root:root` mode `0600`: the system management bus is not display class (on the X220 it is `/dev/i2c-9`). Verified on the X220 (see [VM test record](/admin/hardening/test-record/), "External monitor brightness over DDC/CI"): `/dev/i2c-0` to `i2c-8` got an ACL for the user, `/dev/i2c-9` did not. The ACL follows the seat: a session that is not at the screen (an SSH login, a service) gets nothing.

**The risk.** A program of yours that runs while you are logged in can change a monitor's settings: brightness, contrast, input source, power, and on some monitors factory reset. Raw access to the connector's wires also reaches whatever answers on them, which on a monitor with an unprotected EEPROM includes its EDID. These are the same powers `ddcutil` gives to any user who is in its `i2c` group. They reach the monitor only, not the computer: the buses that touch the computer's own hardware are not opened.

**Why it is acceptable.** The data on the wires is a monitor's settings and identity, a program that could change them could already blank the screen or fill it, and the alternative (a root helper that takes a password for every brightness key press) is worse for a setting that is changed often. The rule is as narrow as the tool's own and no wider.

**How to turn it off.** An empty file of the same name in `/etc` masks the one in `/usr`:

```bash
run0 touch /etc/udev/rules.d/60-quarkos-ddc.rules          # the user loses access to the buses
run0 touch /etc/modules-load.d/quarkos-i2c-dev.conf        # optional: stop loading i2c-dev at boot
run0 udevadm control --reload && run0 udevadm trigger --subsystem-match=i2c-dev --action=add
```

quarkos-control then says that the monitor does not answer on its DDC wires, and the laptop backlight keeps working. A monitor with DDC/CI switched off in its own menu answers the same way.

**Not covered by `quarkos-audit` yet.** The audit has no check for the rule file, for the module-load file, or that only display-class buses carry a user ACL.
