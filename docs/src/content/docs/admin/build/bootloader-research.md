---
title: "Bootloader research: GRUB or systemd-boot"
description: "Can quarkos replace GRUB with systemd-boot and keep Secure Boot? Research, VM tests and a recommendation."
sidebar:
  order: 30
---

**Question (2026-12-12):** can GRUB be replaced by systemd-boot, and does it still work with Secure Boot?

**Short answer:** yes, it can be made to work, and it was booted end to end under enforcing Secure Boot in the virtual machine, but **not with what Fedora and bootc provide out of the box**. It needs a different bootc backend,
a shim we place ourselves, and a key enrolled on the machine. **Decision (2026-12-12): keep GRUB.** Recommendation: revisit when two upstream blockers move (see the end).

## What is in place today

GRUB 2.12 under Fedora's shim 16.1, installed and updated by bootupd, on bootc's ostree backend. Both GRUB and the kernel are signed so that stock firmware (Microsoft keys) accepts them through shim.
Until this research the image had **never been booted with Secure Boot enforcing** (the rig runs without it): that baseline now passes, `bootctl status` reports `Secure Boot: enabled (user)` and the kernel lockdown is `[integrity]`.

## What the research found

Sources: the [bootc bootloader man page](https://www.mankier.com/7/bootc-bootloaders), the Fedora bugs [2561554](https://bugzilla.redhat.com/show_bug.cgi?id=2561554) (systemd-boot signing),
[2268695](https://bugzilla.redhat.com/show_bug.cgi?id=2268695) (adding systemd-boot to the shim review) and [2020922](https://bugzilla.redhat.com/show_bug.cgi?id=2020922), bootc [PR 1809](https://github.com/bootc-dev/bootc/pull/1809)
and a [write-up on sealed Fedora Atomic images](https://planet.kde.org/siosms-blog-2026-04-27-sealed-fedora-atomic-desktop-bootable-container-images/). All three bugs were still open (status NEW) on 2026-12-06.

- **bootc supports systemd-boot only on its composefs backend**, not on the ostree backend that quarkos uses. If an image has no bootupd, bootc picks systemd-boot by default. bootc does not update the bootloader after install.
- **Fedora signs its systemd-boot, but not for the stock shim.** The signing key is `fedora-signer-20250530`, issued by `fedora-ca-20250530`. shim 16.1 embeds the older `fedoraca` as its vendor certificate, and the 2025 CA is not in it.
  A Fedora maintainer calls this intentional: "There was no agreement to sign systemd-boot with the real key integrated in the normal SecureBoot hierarchy." The shim review that would add systemd-boot is still open.
  GRUB, by contrast, is dual-signed and carries a signature from the older CA, which is why it works.
- **Everyone who has it working enrolls a key**, or puts shim in front of systemd-boot (`firmware, shim, systemd-boot, kernel`).

## What was tested

All in QEMU/KVM with OVMF Secure Boot enforcing and the Microsoft keys, the stock-laptop case. The test image was the quarkos image plus Fedora's `systemd-boot` binaries (our image has no package manager); nothing in the repository changed.

| # | Setup | Result |
|---|---|---|
| 1 | GRUB + shim, ostree (today) | boots; `Secure Boot: enabled (user)` |
| 2 | bootc `--composefs-backend --bootloader systemd`, Secure Boot off | installs and boots to the login screen |
| 2b | the same, Secure Boot on | **`Access Denied`** from the firmware. bootc installed Fedora's signed systemd-boot as `EFI/BOOT/BOOTX64.EFI`, with **no shim** |
| 3a | shim in front of Fedora's signed systemd-boot, nothing enrolled | **`Verification failed: (0x1A) Security Violation`** from shim |
| 3c | shim + systemd-boot signed with our own test key, the key enrolled as a Machine Owner Key | **boots**; `bootctl`: `systemd-boot 262.2-1.fc45`, `Secure Boot: enabled (user)`, the kernel logs `secureboot: Secure boot enabled` |
| 3d | shim + **Fedora's own signed** systemd-boot, Fedora's signer certificate enrolled as a MOK | **boots**; no private key of ours involved |
| 4 | `--bootloader systemd` on the **ostree** backend | refused: `error: Installing to disk: bootupd is required for ostree-based installs` |

The shim is Fedora's own `shimx64.efi` placed as `EFI/BOOT/BOOTX64.EFI`, with the signed systemd-boot as its second stage (`grubx64.efi`) and `mmx64.efi` next to it. The key was enrolled by writing the certificate into the firmware variable store (the same data `mokutil --import` and the blue MokManager screen produce).
On the laptop that is one reboot with a password. Nothing else in the chain is changed: the kernel is still the Fedora-signed one, vouched for by shim.

On the composefs layout that booted, with SELinux enforcing:

- `quarkos-audit`: **153 OK, 0 FAIL, 0 SKIP**. Every kernel argument, sysctl, unit and policy check holds, and no SELinux denials.
- `bootc status --json` has the same fields our update checker reads.
- One deployment (kernel and initramfs) takes 97 MB of the 2 GB ESP.
- `bootloader-update.service` fails, as it does in every VM run (bootupd's updater; the emulated firmware lacks the Microsoft 2023 certificate). It would be disabled with GRUB gone.

## Problems found

1. **The ostree backend cannot use it.** Even by hand, the ostree layout keeps the kernel and initramfs in `/boot` on the root filesystem (XFS), which systemd-boot cannot read, and ostree needs symlinks in `/boot`, which FAT cannot hold.
   The only supported route is the composefs backend, which stores the kernel on the FAT ESP: a different storage and update model, not a bootloader swap.
2. **`/etc` is unlabelled on the composefs backend.** On the first boot the files in `/etc` carry `unlabeled_t`, so with SELinux enforcing nobody can log in until `restorecon` has run. After relabelling, everything worked. A real install would have to fix this (bootc, or a first-boot step of ours). Our hardening depends on enforcing SELinux.
3. **No shim and no key handling from bootc.** bootc places the signed systemd-boot and nothing else. Shim, the fallback path, the MOK enrollment and every later update of the ESP would be ours to build and maintain, with bootupd out of the picture.
4. **A new trust anchor.** With GRUB, shim trusts Fedora's old CA. With systemd-boot, either **our own key** goes into the MOK list (we then own a signing key, sign every systemd-boot update at image build, and keep the key safe) or **Fedora's signer certificate** does (no key to guard, but the certificate name carries a date, `20250530`, so a Fedora rotation means enrolling again, and the signed binary lags the unsigned one: `262-1` against `262.2-1`).
5. **Untested:** the update path on the composefs backend (`bootc upgrade`, rollback, a second deployment on the ESP), enrollment on the real laptop's firmware, and `mokutil` (not in the image; the certificate can also be enrolled with MokManager from the ESP).

## Why systemd-boot at all

The honest case for it: a much smaller program than GRUB (no scripting language, no filesystem drivers, no network stack), native boot entries with boot counting, and it is where upstream is going (sealed images with a unified kernel image).
The honest case against it today: GRUB under shim already works with Secure Boot on stock hardware, is kept up to date by bootupd, and revocations (SBAT) arrive with Fedora's own updates. The change would trade a maintained, vendor-signed boot path for one we assemble and maintain ourselves in the most security-critical place on the machine.

## Recommendation

**Keep GRUB for now.** Revisit when one of these happens:

1. bootc supports systemd-boot on the ostree backend, or the composefs backend is ready for an unsealed desktop image (labels, updates, rollback tested), **and**
2. Fedora's shim trusts Fedora's systemd-boot (bug 2268695), or you decide to own a boot signing key.

If the goal is a boot chain **you control end to end**, the bigger project is a sealed image: a unified kernel image signed with your own key, systemd-boot, your own keys enrolled in the firmware (replacing the Microsoft keys), and a composefs root. It removes shim and GRUB entirely but also removes the ability to run anything signed only by Fedora or Microsoft, and every kernel update must be signed by you. That is a project of its own, not a bootloader change.

See also [Boot integrity](/admin/build/boot-integrity/): why `/boot` is not encrypted, what that exposes, and what a signed UKI would change.

## Reproducing the tests

Everything is in `/mnt/host/ublue-workstation/bootrig/sdboot/` (outside the repository): `Containerfile.sdboot` (the test image), `install.sh` (bootc install variants), `sb-boot.sh` (VM with Secure Boot firmware), `esp.sh` (edit the ESP of a disk image),
`keys/` (a **test-only** key), and the `vars-*.fd` firmware variable stores with the enrolled certificates. The disk images are kept only for `t3.img` (shim + systemd-boot, Fedora's certificate enrolled).
The test image replaced `localhost/quarkos:sway` in the root podman store; it contains the same image plus the systemd-boot binaries.
