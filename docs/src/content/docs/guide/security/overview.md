---
title: "Hardening overview"
description: "The layers of protection in the quarkos image, what each one does, and what is still waiting for a test on real hardware."
sidebar:
  order: 10
---

The hardening started from a study of [secureblue](https://secureblue.dev) (its feature list and repository). Every item got an ID, each one was approved or declined, and anything unsure
was tested in a virtual machine before it went into the image. The IDs below (A1, F3, H6 and so on) are the ones used in the [inventory](/admin/hardening/inventory/) and in
[Decisions, tests and open items](/admin/hardening/deferred/).

:::note[Verified how]
Everything on this page was checked inside the image build (`quarkos-audit --static`, 217 checks) and on a booted image in QEMU/KVM with SELinux enforcing (`quarkos-audit`, 259 checks, 0 failed).
A ThinkPad X220 (no Secure Boot) has also run the image; what only a machine with Secure Boot and a TPM can show is listed in [Decisions, tests and open items](/admin/hardening/deferred/).
:::

## The layers

| Layer | What is in place |
|---|---|
| **Boot and kernel** | Kernel arguments: `init_on_free=1`, `vsyscall=none`, `vdso32=0`, `pti=on`, `spectre_v2=on`, `spec_store_bypass_disable=on`, `random.trust_cpu=off`, `random.trust_bootloader=off`, `module.sig_enforce=1`, `slab_nomerge`, `page_alloc.shuffle=1`, `randomize_kstack_offset=on`, `hash_pointers=always`, `lockdown=integrity`, `rd.shell=0`, `rd.emergency=halt`, `systemd.ssh_auto=no`. Sysctls for kernel information leaks, ptrace scope, io_uring, files and memory. The initramfs omits clevis, tpm2-tss, LVM and RAID tools. |
| **Modules** | A generated blacklist of 738 modules (unused network protocols, legacy filesystems, DMA buses such as FireWire, IPsec and tunnel modules, debug modules, hardware a laptop does not have). A one-line file in `/etc/modprobe.d` allows any of them again. |
| **Privilege** | The setuid bit is removed from everything under `/usr` (with a short allow list and file capabilities where a helper still needs privilege). `sudo`, `su`, `pkexec`, `chsh` and `chfn` are gone: administration uses `run0`. Core dumps are off. Account lockout and password-quality rules are set. |
| **Services** | A list of units is masked or disabled: homed, the systemd report and sysupdate-notify sockets, the usage counter, LVM and RAID monitors, sysext and confext, the emergency and rescue shells. Nine services run in a sandbox, each scored below 7.0 by `systemd-analyze security`: [Service sandboxing](/admin/hardening/services/). |
| **Network** | One host firewall in nftables (no firewalld), DNS over TLS to Cloudflare (Quad9 second), authenticated time (NTS), NetworkManager privacy settings. See [Network, DNS and time](/guide/security/network/). |
| **Disk** | LUKS2 on every install; unlocked by a passphrase, by the TPM and a PIN, or by the TPM alone, sealed to the Secure Boot state. See [Disk unlock](/guide/security/disk-unlock/). |
| **Devices** | [USBGuard](/guide/security/usbguard/): a USB device that is neither storage nor present at first start is blocked, with a notification that names the command to allow it. The user at the screen may use the I2C buses of the video connectors, only to set the brightness of an external monitor (DDC/CI): [display wires, L1](/admin/hardening/inventory/). |
| **SELinux** | Enforcing, with four policy modules of our own: no AF_ALG, CAN, XDP or MCTP sockets (only Bluetooth and the Wi-Fi daemon keep AF_ALG); no user namespaces for unconfined programs; Brave and the Wi-Fi daemon (iwd) in confined domains. See [SELinux](/guide/security/selinux/). |
| **Configuration** | `quarkos-etc-drift` reports files of `/etc` that changed since the install, and the status box shows it: [Changes in /etc](/guide/security/etc-drift/). Brave's managed policy sets privacy and safety defaults and leaves video calls alone: [Browser policy](/guide/security/browser/). |
| **Crypto** | The `FUTURE` crypto policy with a module that still accepts 2048-bit RSA keys. |
| **User tools** | mise installs only from a lock file, checked against a provenance policy. See [mise tools and provenance](/guide/security/developer-tools/). |
| **Proof** | `quarkos-audit` checks all of the above from the same config files the image ships, so it cannot drift from them. |

## Decided against, or waiting for a test

Some changes are deliberately **not** in the image. Each has a reason and a test written down:

- **Network sysctls (B1)** such as `rp_filter` and ARP hardening: wait for a test with NetBird, Twingate and Tailscale, which can break on them.
- **IOMMU strict mode (A8)**: wait for real hardware; the cost is small but the quirks are device specific.
- **The `9p` filesystem** stays allowed until its use with virtual machines is tested.
- **hardened_malloc (E1)**: measured at 10 to 30 percent slower on the workloads tested, so it is kept in the repository but not enabled. See [hardened_malloc](/admin/hardening/hardened-malloc/).
- **The NetworkManager sandbox (H5)**: wait for a test with real Wi-Fi.
- **Bluetooth, thunderbolt and the modem:** the modem stack (ModemManager) is removed, because the phone is used as a hotspot over Wi-Fi; Thunderbolt and USB stay allowed.

## Check it yourself

```bash
quarkos-audit            # on the running system: one line per check, a count at the end
quarkos-audit --static   # the same checks against the files only (this runs inside the image build)
quarkos-mise audit       # the provenance of every mise tool against your policy
```
