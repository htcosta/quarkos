---
title: "Hardening reference"
description: "Every hardening item of the image by ID: what it changes, where it lives, and how each service is sandboxed."
---

Every hardening item has an ID: a letter for the area and a number. The configuration files, `build_files/build.sh` and `quarkos check audit` cite these IDs, so a comment that says "H6" points at the row H6 below. The [overview](/security/overview/) explains the layers in prose. The ideas come from [secureblue](https://secureblue.dev) (Apache-2.0); the image stays on Fedora's stock kernel, so secureblue's patched-kernel settings do not apply.

The row numbers are stable names, quoted by the code and its comments, so a number that is missing (A10, G10, and the like) is an item that was dropped or merged: it is not reused.

Run `quarkos check audit` to check every row against the system (`quarkos check audit --static` checks the files only). A row that says "not applied" names a protection that the image leaves out, with the reason.

The image also starts from a base that is already hardened: SELinux enforcing with the targeted policy, Secure Boot with a signed kernel, LUKS, no `sshd`, no cups, no avahi, no sssd, no NFS server, no Flatpak, no package manager on the running system, and Fedora's kernel options `INIT_ON_ALLOC_DEFAULT_ON`, `RANDOMIZE_KSTACK_OFFSET_DEFAULT`, `SLAB_FREELIST_HARDENED`, `HARDENED_USERCOPY` and `SHUFFLE_PAGE_ALLOCATOR`.

## A. Kernel command line

`/usr/lib/bootc/kargs.d/20-quarkos-hardening.toml` holds 17 arguments. bootc merges every file of that folder with the quiet-boot arguments of `10-quarkos.toml` and applies them at each update.

| ID | Item | Cost or effect |
|---|---|---|
| A1 | `init_on_free=1`: memory is zeroed when it is freed (`init_on_alloc=1` is the Fedora default) | a few percent CPU on allocation-heavy work |
| A2 | `vsyscall=none`, `vdso32=0`: no fixed-address vsyscall page, no 32-bit vDSO | only ancient static binaries and 32-bit code break |
| A3 | `pti=on`, `spectre_v2=on`, `spec_store_bypass_disable=on`: CPU bug mitigations forced on instead of auto-detected. The forced `ssbd` and L1D flushes are not set | some CPU cost on CPUs that would not need them |
| A4 | Not applied: SMT (hyperthreading) stays on, because `nosmt` halves the thread count | none |
| A5 | `random.trust_cpu=off`, `random.trust_bootloader=off`: the CPU and the boot loader are not the only source of randomness | none visible |
| A6 | `module.sig_enforce=1`: only signed kernel modules load | an out-of-tree module (DKMS, akmod) would need signing |
| A7 | `lockdown=integrity`: root cannot write kernel memory (`/dev/mem`, raw MSR and PCI access), load unsigned modules or kexec unsigned code. Secure Boot sets this level too; the argument makes it independent of Secure Boot. `confidentiality` is not used: it makes systemd's BPF filesystem restriction fail to load at every boot and disables kernel tracing | hibernation is unavailable |
| A8 | Not applied: strict IOMMU mode (`iommu=force`, `iommu.strict=1`, `intel_iommu=on`), because the quirks are device specific and the kernel default stays | none |
| A9 | `slab_nomerge`, `page_alloc.shuffle=1`, `randomize_kstack_offset=on`, `hash_pointers=always`: heap and stack hardening made explicit, kernel pointers hashed in logs | none |
| A11 | `rd.shell=0`, `rd.emergency=halt`, `systemd.ssh_auto=no`: no root shell in the initramfs when boot fails, no automatic ssh into the vsock | recovery needs the live ISO |

The file system options `rootflags=compress=zstd:1,noatime` are in `30-quarkos-storage.toml`; they are not hardening.

## B. Kernel settings (sysctl)

`/usr/lib/sysctl.d/55-quarkos-hardening.conf` holds 34 settings and loads after Fedora's own, so these win.

| ID | Item | Cost or effect |
|---|---|---|
| B1 | The part of the network stack set that cannot break a VPN: no ICMP redirects accepted or sent (IPv4 and IPv6; the firewall already drops them, this is the second line), `rp_filter=2` (loose) for all interfaces, `log_martians=1`, `bpf_jit_harden=2`. **Not applied:** strict `rp_filter=1`, source routing, `arp_ignore`, `arp_filter`, `drop_gratuitous_arp`, `net.mptcp.enabled=0`: `rp_filter=1` can break the return path of VPN clients (NetBird, Twingate, Tailscale; add-ons, not part of the image) | none |
| B2 | `net.ipv4.tcp_timestamps=0`: less fingerprinting, hides uptime | slightly worse TCP under high loss |
| B3 | Not applied: `icmp_echo_ignore_all`, because the firewall already drops ping | none |
| B4 | Kernel information leaks closed: `kptr_restrict=2`, `dmesg_restrict=1`, `kernel.printk=3 3 3 3`, `perf_event_paranoid=3`, `unprivileged_bpf_disabled=1`, `kexec_load_disabled=1`, `sysrq=0`, `dev.tty.ldisc_autoload=0`, `vm.unprivileged_userfaultfd=0`, `oops_limit=100`, `warn_limit=100`, `kernel.panic=-1` | unprivileged `perf` stops working. The stock kernel may cap `perf_event_paranoid` at 2, which restricts the same way |
| B5 | `kernel.yama.ptrace_scope=1` (Fedora ships 0): a process can only ptrace its own children | `strace -p` and `gdb -p` on other processes need root |
| B6 | `kernel.io_uring_disabled=2` | libuv (Node) uses its thread pool; a tool that insists on io_uring fails |
| B7 | `fs.suid_dumpable=0`, `fs.protected_regular=2`, `fs.protected_fifos=2`, `fs.binfmt_misc.status=0`. A udev rule (`/usr/lib/udev/rules.d/99-quarkos-hardening.rules`) sets the last one whenever the `binfmt_misc` module loads | `qemu-user` emulation does not work (it is not installed) |
| B8 | `vm.mmap_rnd_bits=32`, `vm.mmap_rnd_compat_bits=16`, `vm.mmap_min_addr=65536`, `vm.max_map_count=1048576` | none |
| B9 | `kernel.core_pattern=\|/bin/false`, together with G5: no core dumps at all, because they can hold passwords and keys | no core files for debugging |

## C. Kernel module blacklist

`/usr/lib/modprobe.d/quarkos-blacklist.conf` is generated by `scripts/gen-modprobe-blacklist.py` from secureblue's list, minus the groups that the image needs. It blocks 738 modules with a `blacklist` line (so udev does not try to load them by hardware alias) and an `install <module> /bin/false` line (so nothing else can load them). To allow a module again, put this in a file of `/etc/modprobe.d/`, which overrides the one in `/usr/lib`:

```
install <module> /sbin/modprobe --ignore-install <module>
```

A few modules are compiled into Fedora's kernel and cannot be blocked this way (`cdrom`, `sr_mod`, `xfrm_algo`, `xfrm_user`, `can`), so optical drives keep working.

| ID | Group | Cost or effect |
|---|---|---|
| C1 | Unused network protocols: dccp, sctp, rds, tipc, ax25, netrom, x25, rose, decnet, ipx, appletalk, atm, batman-adv, mctp, 802154 | none on a workstation |
| C2 | Legacy filesystems: cramfs, freevxfs, jffs2, hfs, hfsplus, reiserfs, adfs, affs, befs, jfs, minix, nilfs2, ocfs2, romfs, ubifs, sysv, ufs, gfs2, zonefs, ecryptfs, coda, ceph, orangefs | only if you mount such disks |
| C3 | Not applied: `squashfs` and `udf` stay allowed (AppImages, ISO payloads, UDF sticks) | none |
| C4 | Network filesystems: cifs, nfs and its helpers, ksmbd, kafs, sunrpc. The `9p` family stays allowed (file sharing with virtual machines) | mounting an SMB or NFS share needs the module allowed |
| C5 | DMA buses: all of FireWire. `thunderbolt` and `thunderbolt_net` stay allowed (docks) | none |
| C6 | Not applied: `bluetooth` and `btusb` stay allowed (headsets, mice) | none |
| C7 | IPsec and tunnels: esp4/6, ah4/6, xfrm_*, af_key, ip_vti, ipcomp, l2tp_* | IPsec and L2TP VPNs do not work. WireGuard, NetBird, Twingate and Tailscale are not affected |
| C8 | Optical and miscellaneous: gnss, ath_pci, x86-android-tablets, rxrpc | none |
| C9 | Legacy interfaces: parport, lp, ppdev, floppy, gameport and about 30 joystick drivers. `joydev` stays allowed (game controllers) | none |
| C10 | Debug and test modules: mce-inject, hwpoison-inject, aer_inject, scsi_debug, vkms, vimc, vivid, dummy_hcd, nandsim, netconsole, usb_debug | none |
| C11 | Hardware a workstation does not have: CAN bus, RDMA and InfiniBand, GPIB, DVB tuners, IR remotes (rc-*), old webcams (gspca), analog TV, radio, NFC, smc | webcams of the gspca family; UVC webcams are not affected |
| C12 | The firewire drivers are left out of the initramfs (`/etc/dracut.conf.d/91-quarkos-hardening.conf`) | follows C5 |

## D. Privilege and setuid

| ID | Item | Cost or effect |
|---|---|---|
| D1 | The build removes the setuid and setgid bit from every file under `/usr` and gives file capabilities where a helper still needs privilege: `fusermount3` gets `cap_sys_admin`, `unix_chkpwd` gets `cap_dac_read_search` and `cap_audit_write` (the lock screen and the login screen need it to check your password). Nothing else keeps one: the build removes the capabilities of `gst-ptp-helper` (GStreamer's PTP clock), `arping` and `clockdiff`, and the audit lists every file under `/usr` that has one, so the four that are left (`fusermount3`, `newuidmap`, `newgidmap` and `unix_chkpwd`) are the whole set. `polkit-agent-helper-1` is started by the socket-activated `polkit-agent-helper.socket` instead of being setuid | users cannot `mount` or `umount` (udisks2 handles removable media); `passwd` runs through `run0 passwd <user>`; `arping` and `clockdiff` work for root only (`run0 arping`), `ping` is not affected |
| D2 | `sudo`, `su`, `pkexec`, `chsh` and `chfn` do not exist; administration is `run0`. In interactive bash and zsh, `sudo` is an alias for `run0`, and `run0` is set to leave the terminal background alone. `run0 --user=name cmd` replaces `sudo -u name cmd` | scripts that call `sudo` as a program fail |
| D3 | `qemu-bridge-helper` keeps its setuid bit, because bridged networking for virtual machines needs it. It only attaches tap devices to bridges listed in `/etc/qemu/bridge.conf`. It is the one exception that `quarkos check audit` accepts | none |

## E. Memory allocator

| ID | Item | Cost or effect |
|---|---|---|
| E1 | Not applied: hardened_malloc (GrapheneOS allocator) for every process. It makes heap overflows and use-after-free bugs in C and C++ programs crash instead of becoming exploits, and costs 10 to 30 percent speed on Node-style workloads and more memory. Nothing in the repository builds it | none |

## F. SELinux

See [SELinux](/security/selinux/) for what each module does.

| ID | Item | Cost or effect |
|---|---|---|
| F1 | `setsebool -P deny_ptrace=on`: nobody can ptrace another process, not even root | `gdb -p` and `strace -p` as root fail; `strace cmd` as the same user works |
| F2 | `quarkos-sockets.cil`: no AF_ALG, CAN, XDP or MCTP sockets, except AF_ALG for `bluetooth_t` and `iwd_t` | none on a desktop |
| F3 | `quarkos-userns.cil`: `unconfined_t` and `unconfined_service_t` cannot create user namespaces. Brave, the apps of add-ons that ask for it (1Password), the container runtime and containers can | `bwrap`, `unshare`, headless Chromium and other Electron apps fail with "Permission denied" |
| F4 | `quarkos.te`, `quarkos-brave.cil`: Brave runs in `brave_t` and cannot read keys or ordinary files in your home folder, nor plant persistence | files to upload must be in `~/inbox` |
| F5 | `quarkos-inbox.cil`: no domain can execute, enter or map as code a file labelled `quarkos_inbox_t` (everything in `~/inbox`) | a downloaded program or a script with `chmod +x` does not start from there; copy it out first. `sh file.sh` still works |
| F6 | `quarkos.te`, `quarkos-viewer.cil`: `quarkos view` runs the browser in `quarkos_viewer_t`: the denials of Brave, no network sockets, `~/inbox` read only, no camera | none: the viewer needs none of it |
| F7 | `quarkos.te`, `quarkos-brave.cil`: the browser domains may use four sockets of the desktop session (`quarkos_browser_ipc_t`) and no others, so not niri's IPC, `systemd --user`, the session bus or the agents. The browser has a Wayland socket without a virtual keyboard or screenshots (`quarkos-brave-wayland.service`) and a filtered bus (`quarkos-brave-bus-proxy.service`), and cannot start podman. See [Browser confinement](/security/browser-confinement/) | the browser keeps its window, sound, the camera and the portals; the viewer gets no bus |

## G. Services and attack surface

The units that the image masks are listed in `/usr/share/quarkos/hardening/masked-units` and the ones it disables in `disabled-units`. `build.sh` applies the lists and `quarkos check audit` checks the same lists.

| ID | Item |
|---|---|
| G1 | `systemd-homed`, `systemd-homed-activate`, `systemd-homed-firstboot` are masked, and the D-Bus activation file of `org.freedesktop.home1` is removed so that nothing logs an error trying to start it |
| G2 | `rpm-ostree-countme.timer` and `.service` (Fedora's anonymous usage counter) are masked |
| G3 | The systemd telemetry and notification sockets are masked: `systemd-report*.socket` (seven), `systemd-sysupdate-notify-*.socket` (three) and `systemd-journalctl-metrics.socket` |
| G4 | LVM and software RAID are not installed (`lvm2`, `mdadm` and the monitors), and the initramfs is built without the `lvm`, `mdraid` and `dmraid` modules. The installer lays out LUKS and btrfs on one disk |
| G5 | Core dumps are off: `DumpCore=no` for the system and the user managers (`system.conf.d` and `user.conf.d`), `core 0` in `limits.d`, `systemd-coredump.socket` and `systemd-coredump@.service` masked (with B9) |
| G6 | The modem stack is not installed (ModemManager's libraries, `libqmi`, `libmbim`, `qcom-wwan-firmware`). A phone is used as a hotspot over Wi-Fi |
| G7 | Left running on purpose: `bluetooth.service` (follows C6) and `thermald.service` |
| G8 | `pcscd.socket` stays enabled: smartcards and the YubiKey tools (`ykman`) need it |
| G9 | `systemd-sysext.service` and `systemd-confext.service` are disabled: extension images are not used |
| G11 | `geoclue.service` is masked: only the desktop portal asks for a location, and the Location portal answers no |
| G12 | `fstrim.timer` and `fstrim.service` are masked: discards are not passed through LUKS, so the weekly trim cannot do anything, and allowing them would leak which blocks are free |
| G13 | `rpmdb-rebuild.service` is masked: it runs only for a one-time database migration, and the rpm database is sqlite already |
| G14 | Nine root-owned control sockets of unused systemd features are masked: `sysupdate`, `sysinstall`, `factory-reset`, `cryptenroll`, `bootctl`, `sysext`, `storage-block`, `storage-fs`, `mute-console`. `systemd-repart.socket` stays (bootc's first-start disk growth may use it) |
| G15 | The package `passim` is not installed: it shares firmware metadata with other machines on the local network, and `fwupd` works without it |
| G16 | The user units `xdg-document-portal` and `at-spi-dbus-bus` are masked, and the session and the login screen set `NO_AT_BRIDGE=1` and `GTK_A11Y=none` (`niri-startup` hands both to the user services too). The document portal exists for Flatpak sandboxes and the accessibility bus for screen readers; neither is in the image. `xdg-permission-store` stays, because the portals keep their permission decisions there |
| G17 | `quarkos status` runs its slow scans (`grype`) at most once in 11 hours, and its unit has `MemoryHigh=400M` |
| G18 | `fprintd`, `fprintd-pam` and `libfprint` are not installed, and no PAM stack names `pam_fprintd`: there is no fingerprint login |
| G19 | Wi-Fi goes through `iwd`; `wpa_supplicant` is not installed and `ead.service` (iwd's wired 802.1X daemon) is masked. `iwd` runs in its own SELinux domain `iwd_t`, the one exception to the AF_ALG rule besides Bluetooth. See [Network](/security/network/) |
| G20 | `/tmp` and `/var/tmp` are mounted `nosuid`, `nodev` and `noexec`: a program dropped there cannot be run from there. `/tmp` gets the option from a drop-in of `tmp.mount`, `/var/tmp` from `var-tmp.mount`, a bind mount of the folder onto itself that starts after `systemd-tmpfiles-setup` and before `sysinit.target`. `/dev/shm` is left alone (Brave and some games map shared memory as code) | a toolchain that runs what it builds from the temp folder fails with "permission denied". Go does (`go run`, `go test`): `GOTMPDIR` in `/etc/mise/config.toml` points it at `~/.cache/go-tmp`, which a user tmpfiles line makes at login. `rustup-init` also refuses to run: install Rust with `TMPDIR=~/.cache/tmp mise install` (a folder you make). A script is not affected: `bash /tmp/x.sh` still works, `/tmp/x.sh` does not |

Emergency and rescue shells (`emergency.service`, `rescue.service`) and `systemd-bsod.service` are masked too: the first two ask for the root password and the root account is locked, and the text console shows boot errors. A boot that fails stops there.

## H. Network

| ID | Item |
|---|---|
| H1 | The firewall is nftables only, with one table `inet quarkos` in `/etc/nftables/quarkos.nft` (`nftables.service`); firewalld is not installed. Policy drop on input. `reload` and `stop` touch only the quarkos table (`nftables.service.d/quarkos.conf`) |
| H2 | NetworkManager: IPv6 privacy addresses (`ipv6.ip6-privacy=2`) |
| H3 | Wi-Fi: a random MAC address while scanning, and a different one on every network, the same one on the same network (iwd's `AddressRandomization=network`). Wired keeps its real MAC address |
| H4 | LLMNR and mDNS are off, in systemd-resolved (`resolved.conf.d/10-quarkos.conf`) and on every NetworkManager connection |
| H5 | Not applied: a sandbox drop-in for `NetworkManager.service` (`ProtectSystem=strict`, syscall filters), because it can break the VPN plugins and dispatcher scripts |
| H6 | DNS over TLS with `systemd-resolved`: Cloudflare's family servers, then Quad9, strict mode, DNSSEC when the server offers it (`allow-downgrade`), no plain fallback (`resolved.conf.d/20-quarkos-dot.conf`, `quarkos system dns`) |
| H7 | Time over NTS only: `time.cloudflare.com`, `ptbtime1.ptb.de`, `nts.time.nl`, at least two must agree (`minsources 2`), no command port, no client log (`/etc/chrony.conf`) |
| H8 | The crypto policy is `FUTURE:RSA2048`: TLS 1.2 or newer, SHA-2 signatures only, no SHA-1 certificates, AES-256 and ChaCha20 only, RSA keys from 2048 bits (the module `RSA2048.pmod` relaxes FUTURE's 3072-bit minimum, which many certificate chains do not meet yet) |

Details of H1, H3, H6 and H7 are in [Network, DNS and time](/security/network/).

## I. Accounts and authentication

| ID | Item |
|---|---|
| I1 | `faillock` through authselect (`with-faillock`): 10 failed attempts within 15 minutes lock the account for 15 minutes, at the login screen, the text login, the lock screen and `run0`. Root is not locked out (`/etc/security/faillock.conf`) |
| I2 | `pwquality`: at least 14 characters, no character class rules, no dictionary words, not the user name, enforced for root too (`/etc/security/pwquality.conf.d/10-quarkos.conf`) |
| I3 | `login.defs`: `UMASK 027` (new files are not readable by other users) and `YESCRYPT_COST_FACTOR 8` |
| I4 | USBGuard blocks every USB device that no rule allows. See [USBGuard](/security/usbguard/) |
| I5 | The LUKS volume is unlocked by a passphrase, the TPM with a PIN, or the TPM alone, through `systemd-cryptsetup`. See [Disk unlock](/security/disk-unlock/) |
| I6 | A security key is opt-in: `/usr/lib/pam.d/quarkos-key` is one `auth sufficient pam_u2f.so` line (PIN and touch, `pinverification=1`, never `nouserok`) that the login screen, the lock screen (`quarkos-lock`) and polkit (`run0`) include first, and nothing else does. The two screens ask for the key PIN and the password in separate fields, so the password is never sent to the key as a PIN, which could block the key. A login by PIN alone never tries what was typed as a password (on the lock screen through `quarkos-lock-key`, the key and then `pam_deny`). It fails at once for a user who is not in `/etc/u2f_mappings`, so the password stack follows as it did. See [Security key](/use/security-key/) |. For `run0`, polkit's helper may reach the key: its unit gets `hidraw` devices and no other, and its SELinux domain may write USB devices

## J. Supply chain

| ID | Item |
|---|---|
| J1 | The container policy `/etc/containers/policy.json` rejects by default. `ghcr.io/htcosta/quarkos` (the system image) and `ghcr.io/htcosta/quarkos-installer` (the installer images) are accepted only with a cosign signature (`sigstoreSigned`, signatures read from the registry through `/etc/containers/registries.d/quarkos.yaml`). The key is the **stable** key `/etc/pki/containers/quarkos-cosign.pub`, except for the tag `testing` of each of the two repositories, which is accepted when it is signed with the stable key **or** the testing key `/etc/pki/containers/quarkos-cosign-testing.pub` (`keyPaths`): an image signed only with the testing key is refused on `stable` and on every version tag. The testing key is for the candidates of a release, which are published on `testing` and are promoted to `stable` after two days of use (`quarkos update channel testing` follows it; nothing is published on `testing` yet, because the candidate jobs of the pipeline stay off until the channels are first used). Local transports (`containers-storage`, `oci-archive`, `oci`, `dir`, `docker-archive`) are accepted, because they are files you chose. No registry has `insecureAcceptAnything`. Rootless podman reads `~/.config/containers/policy.json` first, so to pull other images you write your own |
| J2 | The pipeline signs every released image with cosign (an EC P-256 key; the private half and its password are repository secrets) and attaches the SBOM as a signed attestation, before the `stable` tag moves. See [Pipeline](/build/pipeline/) |
| J3 | There is no automatic update with a reboot: `bootc-fetch-apply-updates.timer` and `.service` are masked. `quarkos-os-status.timer` looks daily for a newer image and stages it without rebooting, and `fwupd-refresh.timer` refreshes firmware metadata. See [Updates](/use/updates/) |

## K. Desktop

| ID | Item |
|---|---|
| K1 | No X server: the Xwayland package is not installed our niri is built without X11 support, and its config switches off the helper that would start an X server. Every program of the image speaks Wayland |
| K2 | No thumbnailers: the user unit `tumblerd.service` is masked and no PDF or video thumbnailer is installed |

## L. Display wires

| ID | Item |
|---|---|
| L1 | The user logged in at the screen may use the I2C buses of the video connectors. `quarkos-control` uses them to set the brightness of an external monitor over DDC/CI (VCP feature `0x10`); a built-in panel has a backlight that `brightnessctl` drives, but a monitor has none. quarkos talks DDC/CI itself and does not ship `ddcutil` |

L1 is made of two files:

- `/usr/lib/udev/rules.d/60-quarkos-ddc.rules`: `SUBSYSTEM=="i2c-dev", ATTRS{class}=="0x03*", TAG+="uaccess"`. The `uaccess` tag gives the user of the active seat a read and write ACL on the device file, only for buses whose parent is a display-class PCI device (class `0x03...`), the same condition as ddcutil's own rule.
- `/usr/lib/modules-load.d/quarkos-i2c-dev.conf`: loads `i2c-dev` at boot, so the `/dev/i2c-N` files exist. `i2c-dev` is not in the module blacklist.

**What it grants.** Read and write on `/dev/i2c-N` for the buses of the graphics card: the DDC and DisplayPort AUX buses of every connector. A program running as you can send DDC/CI messages to a monitor and read its EDID, which means it can change a monitor's brightness, contrast, input source and power, and on some monitors reset it to factory settings. These are the powers `ddcutil` gives to any user in its `i2c` group, and they reach the monitor only.

**What it does not grant.** Every other I2C bus stays `root:root` mode `0600`, because the system management bus is not display class. The ACL follows the seat: a session that is not at the screen (an SSH login, a service) gets nothing. `quarkos check audit` checks that the rule file restricts access to display-class buses, that `i2c-dev` loads at boot, and, on a running system, that no bus outside a graphics card carries a user ACL.

**Turning it off.** An empty file of the same name in `/etc` masks the one in `/usr`:

```bash
run0 touch /etc/udev/rules.d/60-quarkos-ddc.rules          # the user loses access to the buses
run0 touch /etc/modules-load.d/quarkos-i2c-dev.conf        # optional: stop loading i2c-dev at boot
run0 udevadm control --reload && run0 udevadm trigger --subsystem-match=i2c-dev --action=add
```

`quarkos-control` then says that the monitor does not answer on its DDC wires, and the backlight of a built-in panel keeps working. A monitor with DDC/CI switched off in its own menu answers the same way.

## T. Tooling

| ID | Item |
|---|---|
| T1 | `quarkos check audit` is a read-only command that checks every item above (kernel arguments on `/proc/cmdline`, sysctl values, modprobe lines, setuid files, units, the firewall table, the resolver, SELinux modules, mise settings) and prints `OK`, `FAIL` or `SKIP`. `quarkos check audit --static` runs at the end of the image build and fails the build when something is missing |

## Service sandboxing

systemd can run a service with most of the system hidden from it: no access to homes, no kernel modules, no clock, no new privileges, no foreign address families. `systemd-analyze security` turns what a unit allows into one score, from 0 (nothing allowed) to 10 (everything). The packages ship most services unsandboxed, with scores of 8.7 to 9.6. quarkos adds a drop-in, `10-quarkos-sandbox.conf` (in `/usr/lib/systemd/system/<unit>.service.d/`), to every service where that is safe, and `quarkos check audit` fails if the score of one is 7.0 or higher (7.5 for `udisks2`).

| Service | What stays allowed, and why |
|---|---|
| `systemd-rfkill` | only `/dev/rfkill` and its own state folder |
| `thermald` | `/sys` writes, the model-specific registers and the capabilities it needs for them. It does not run in a virtual machine |
| `udisks2` | it mounts disks for you, and a mount made inside a service with its own mount namespace is invisible to everyone else, so `ProtectHome`, `PrivateTmp`, `ProtectKernelModules`, `ProtectKernelLogs` and `ProtectControlGroups` are not used. No `NoNewPrivileges` either: the helpers it starts change SELinux domain. This is why its limit is 7.5 |
| `bootc-generic-growpart` | the block devices (it runs only in a virtual machine, at the first start) |
| `dbus-broker` | no `NoNewPrivileges`: it starts the bus daemon with a change of identity and SELinux domain |
| `systemd-ask-password-console`, `-plymouth`, `-wall` | the password request folder and the terminal |
| `plymouth-start` | the display, the terminal and `/sys` (it switches the console cursor) |
| `quarkos-os-status` | it runs as root and talks to the registry and to GitHub (release notes, over https only, also through a redirect). Homes, the kernel and the clock are closed, and so are address families other than the network ones. `/sysroot`, `/boot` and namespaces are left open: bootc needs them to stage an image |

### What cannot be sandboxed

| Service | Why |
|---|---|
| `greetd`, `getty@tty3`, `user@1000` | they start your sessions, and a session inherits the sandbox of the service that starts it: a restriction here would be a restriction on every program you run |
| `ostree-finalize-staged-hold` | its command runs with the `+` prefix, which ignores the sandbox settings, and it holds the boot partition open for an update |

These stay at scores of 9.4 to 9.8. They are listed so that nobody mistakes them for forgotten items.

To undo a drop-in, override it with an empty setting in `/etc/systemd/system/<unit>.service.d/`. To change one for every machine, edit its file in the image source.
