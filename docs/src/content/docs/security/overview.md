---
title: "Security overview"
description: "The layers of protection in the quarkos image, what each one does, and how to check that they are in place."
---

quarkos is a hardened workstation: a small set of programs, no way to install software on the running system, and a stack of settings that close what a single user does not need. The hardening follows the feature list of [secureblue](https://secureblue.dev), item by item. Every item has an ID (A1, F3, H6 and so on) that the [hardening reference](/security/hardening/) explains and that the configuration files and `quarkos check audit` cite.

## The layers

| Layer | What is in place |
|---|---|
| **Boot and kernel** | Seventeen kernel arguments, among them `init_on_free=1`, `vsyscall=none`, `vdso32=0`, `pti=on`, `spectre_v2=on`, `spec_store_bypass_disable=on`, `random.trust_cpu=off`, `random.trust_bootloader=off`, `module.sig_enforce=1`, `slab_nomerge`, `page_alloc.shuffle=1`, `randomize_kstack_offset=on`, `hash_pointers=always`, `lockdown=integrity`, `rd.shell=0`, `rd.emergency=halt` and `systemd.ssh_auto=no`. Sysctls for kernel information leaks, ptrace scope, io_uring, files and memory. The initramfs has no clevis, LVM or RAID tools. |
| **Modules** | A generated blacklist of 738 modules: unused network protocols, legacy and network filesystems, FireWire, IPsec and tunnel modules, debug modules, hardware that a workstation does not have. A one-line file in `/etc/modprobe.d` allows any of them again. |
| **Privilege** | The setuid bit is removed from everything under `/usr`, with file capabilities where a helper still needs privilege. `sudo`, `su`, `pkexec`, `chsh` and `chfn` do not exist: administration uses `run0`. Core dumps are off. Failed logins lock the account for a while, and passwords need 14 characters. |
| **Services** | A list of units is masked or disabled: homed, the systemd report and sysupdate-notify sockets, the usage counter, the emergency and rescue shells and more. Nine services run in a sandbox, each scored below 7.0 (udisks2 below 7.5) by `systemd-analyze security`. See [service sandboxing](/security/hardening/#service-sandboxing). |
| **Network** | One host firewall in nftables (no firewalld), DNS over TLS to Cloudflare's family servers with Quad9 second, authenticated time (NTS), a random Wi-Fi MAC address per network. See [Network, DNS and time](/security/network/). |
| **Disk** | LUKS2 on every install, unlocked by a passphrase, by the TPM and a PIN, or by the TPM alone. See [Disk unlock](/security/disk-unlock/). |
| **Devices** | [USBGuard](/security/usbguard/) blocks every USB device that is neither storage, built in, nor present at the first start, and notifies you with the command that allows it. The user at the screen may use the I2C buses of the video connectors, only to set the brightness of an external monitor (item L1). |
| **SELinux** | Enforcing, with six policy modules of the image: nothing executed from `~/inbox`; a viewer domain with no network for images, videos and PDFs; no AF_ALG, CAN, XDP or MCTP sockets (only Bluetooth and the Wi-Fi daemon keep AF_ALG); no user namespaces for unconfined programs; Brave and `iwd` in confined domains. See [SELinux](/security/selinux/). |
| **Configuration** | `quarkos check etc` reports files of `/etc` that changed since the install: [Changes in /etc](/security/etc-drift/). Brave's managed policy sets privacy and safety defaults and leaves video calls alone: [Browser policy](/security/browser/). |
| **Crypto** | The `FUTURE` crypto policy with a module that still accepts 2048-bit RSA keys (`FUTURE:RSA2048`). |
| **Supply chain** | Images are built, scanned and signed with cosign by the GitHub Actions pipeline, and the container policy on the machine accepts only that signature for the quarkos registry. Tools that Fedora lacks are downloaded and verified at build time, and no release is used before it has been public for 5 days ([why](/decisions/)). mise installs your tools only from a lock file, checked against a provenance policy: [mise tools and provenance](/security/developer-tools/). |
| **Proof** | `quarkos check audit` checks all of the above from the same configuration files the image ships, so the check and the settings cannot drift apart. |

## What is left out on purpose

Some protections are not in the image, each for a stated reason:

- **Network sysctls (B1)** such as strict `rp_filter` and ARP filtering: they can break the return path of the VPN clients you can install as [recipes](/use/recipes/) (NetBird, Twingate, Tailscale).
- **Strict IOMMU mode (A8)**: it has device-specific quirks, so the kernel default stays.
- **SMT stays on (A4)**: turning off hyperthreading halves the thread count.
- **hardened_malloc (E1)**: 10 to 30 percent slower on typical workloads. Nothing in the repository builds it.
- **A sandbox for NetworkManager (H5)**: it can break the VPN plugins and dispatcher scripts.
- **Bluetooth, Thunderbolt, squashfs, udf, 9p and joydev** stay allowed, because headsets, docks, AppImages, UDF sticks, virtual machine shares and game controllers need them.
- **The modem stack (ModemManager)** is not installed: a phone is used as a hotspot over Wi-Fi.

The reasons are recorded in [Decisions](/decisions/).

## Check it yourself

```bash
quarkos check audit            # on the running system: a count, and what failed with its fix
quarkos check audit --all      # every check, one line each
quarkos check audit --static   # the same checks against the files only (the image build runs this)
quarkos tools audit       # the provenance of every mise tool against your policy
```

`quarkos check audit` counts the checks that passed, were skipped and failed, spells out each failure with why and how to fix it, and exits with status 1 when anything failed. Some checks need root to read their files and are skipped otherwise: `quarkos check audit --root` asks for the administrator password and runs it again.
