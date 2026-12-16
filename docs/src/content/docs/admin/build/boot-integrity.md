---
title: "Boot integrity: the unencrypted /boot, UKI and systemd-boot"
description: "Why /boot is not encrypted, what that exposes and does not, what a signed UKI or systemd-boot would change, and what quarkos checks today."
sidebar:
  order: 31
---

**Question (2026-12-15):** why is `/boot` not encrypted, and can the whole disk be encrypted?

**Short answer:** the data is encrypted. The small part that starts the machine is not, and cannot be with the tools quarkos is built on. That part holds **no secret**, but it is the one place where someone with the machine in their hands could plant something that captures your passphrase.
Encrypting `/boot` does not fix that well. What fixes it is a boot chain that **verifies** the initramfs, which is a signed unified kernel image (UKI), and that is not available on the ostree backend that quarkos uses.
Until then quarkos **detects** a changed boot file after the boot, and the Secure Boot and TPM choices below decide how much more you want.

## What is on the disk

Measured on the ThinkPad X220 (2026-12-15):

| Partition | Size | Encrypted | What is in it |
|---|---|---|---|
| EFI system partition (`sda1`, FAT) | 512 MB | **no, never** | `shim`, `grubx64.efi`, a 23-line `grub.cfg` that only finds `/boot` |
| `/boot` (`sda2`, ext4) | 1 GB (89 MB used) | **no** | `grub2/grub.cfg`, the boot entries (the kernel command line), the kernel and the initramfs of each deployment |
| Root (`sda3`) | the rest | **yes**, LUKS2, `aes-xts-plain64`, key derivation `argon2id` | the system, `/etc`, `/var` and your home |

The firmware reads only the EFI partition, so that one can never be encrypted. Everything after it is a choice.

## Why `/boot` is not encrypted

1. **The boot loader has to read the kernel before anything is unlocked.** The firmware starts shim, shim starts GRUB, GRUB loads the kernel and the initramfs, and the initramfs asks for your passphrase. If `/boot` were encrypted, GRUB would have to unlock it first.
2. **GRUB cannot unlock the root volume.** Stock GRUB 2.12 reads LUKS2 only with the `pbkdf2` key derivation, not `argon2id` (support is in out-of-tree patches and in upstream work not yet released, see the [Libreboot note](https://libreboot.org/news/argon2.html) and the [Gentoo wiki](https://wiki.gentoo.org/wiki/Encrypted_bootable_media_with_SecureBoot/GRUB/LUKS)). The root volume uses `argon2id`, which is the stronger choice.
   An encrypted `/boot` would therefore be a **second** LUKS volume with the weaker derivation and a **second** passphrase prompt, unless the key is embedded in the initramfs, which then sits on the encrypted `/boot`.
   (The Fedora `grubx64.efi` on the X220 contains the strings `cryptodisk`, `luks2` and `argon2`, so the modules are there. Whether it unlocks an `argon2id` volume was **not tried**.)
3. **bootc and bootupd assume a plain `/boot`.** bootupd installs GRUB and writes the small `grub.cfg`, bootc writes the boot entries with `root=` and `boot=` UUIDs, and every update regenerates both. An encrypted `/boot` is not a layout they support, so each update would have to be fixed by hand, and a mistake there is an unbootable machine.
4. **The TPM cannot help GRUB.** GRUB does not talk to the TPM, so a TPM-sealed key cannot unlock a `/boot` that GRUB reads. The TPM unlock only works for the root volume, in the initramfs.

## What an unencrypted `/boot` exposes

| Someone with the disk can | Matters? |
|---|---|
| Read the kernel and the initramfs | Not secret: they are the public Fedora kernel and our public build, and the initramfs holds no key (the file is mode 0600 anyway) |
| Read the kernel command line and the root UUIDs | It shows which hardening is on. It gives no way in |
| Read your files | **No.** They are in the LUKS volume |
| **Replace the initramfs, or `grub.cfg`, or the entries** | **Yes. This is the risk.** A changed initramfs can copy the passphrase you type, store it, and hand it over later |
| Replace shim or GRUB | Only with **Secure Boot on**: the firmware then refuses unsigned binaries. With Secure Boot off (the X220 cannot do it at all) nothing stops it |

This is the "evil maid" attack. It needs **physical access while the machine is off**, then you type the passphrase into the modified boot, and the attacker needs a second visit or a network path to collect it.
It does not work against a stolen, switched-off laptop that is never returned.

What Secure Boot covers on a machine that has it: the firmware checks shim, shim checks GRUB, GRUB (through shim) checks the **kernel**. It does **not** check the initramfs, `grub.cfg` or the boot entries. That gap is the point of this page.
Kernel lockdown is `integrity` (`lockdown=integrity` is in the kernel arguments, and `module.sig_enforce=1`), so a running system cannot be used to rewrite the kernel, but that is about the running system, not about the files at rest.

## What quarkos does today

`run0 quarkos-audit` has a section **Boot files** (new 2026-12-15) that reads the unencrypted part from the running system:

- ostree names every boot folder after the **SHA-256 of the kernel followed by the initramfs**. The audit hashes each folder and compares it with its name. A changed initramfs fails (verified on the X220 with a modified copy).
- The kernel and initramfs that are running must be **identical to the copies in `/usr/lib/modules/<version>/`**, which ostree protects and which a changed `/boot` does not touch.
- No boot entry may carry `init=`, `rd.break`, `rd.shell`, `single`, `emergency`, `systemd.unit=`, `systemd.debug_shell`, `selinux=0`, `enforcing=0`, `module.sig_enforce=0` or `lockdown=none`. (`rd.shell=0` and `rd.emergency=halt` are ours and are the safe values.)
- Secure Boot state is shown, and `bootupctl validate` checks that the EFI partition holds what bootupd installed (that one needs root and a real session: it cannot be started from the debug container. On the X220 it **passed** in a real `run0 quarkos-audit` on 2026-12-16: 316 OK, 0 FAIL, 2 skipped: Secure Boot and the restic backup).

**What this cannot do:** it runs **after** the boot. If the initramfs was already modified and captured the passphrase, the check can tell you afterwards, but the capture has happened. Treat a failure as "change the passphrase, reinstall the boot files from the image, and find out how the disk was reached", not as protection.
The reference it compares against (`/usr` inside the image) is protected by ostree, so a changed `/boot` cannot also change what it is compared with.

The `/boot` mount is **read-only** after boot (it is mounted `ro`, seen on the X220), so a program on the running system cannot rewrite it without a remount.

## The options, honestly

| Option | Closes the initramfs gap? | Cost | State |
|---|---|---|---|
| **Keep it as it is** and check after the boot (today) | detects, does not prevent | none | in the image |
| **Secure Boot on** (machines that support it: newer ones such as the X1 usually do, the X220 does not: `mokutil` says so) | the kernel only | enrolling nothing (Fedora's shim and GRUB are accepted by stock firmware) | works, untested here on real hardware with the final image |
| **Passphrase only** (what the X220 uses: its TPM is version 1.2 and is not used) instead of a TPM that releases the key by itself | no, but a TPM-only unlock hands the key to a modified boot chain as readily as to a good one, and a passphrase is only typed by you | typing it | in use on the X220 |
| **TPM measurements** (seal the key to the boot state, so a modified initramfs gets no key) | **yes** | re-sealing at every kernel update (`systemd-pcrlock` automates it), TPM 2.0 needed | cannot be tried on the X220 (TPM 1.2); not tried on an X1 |
| **Encrypted `/boot` with GRUB** | no: GRUB, shim and the ESP are still readable and replaceable, and a changed GRUB asks for the passphrase | a second LUKS volume, `pbkdf2`, two prompts, hand-fixed updates | **not recommended**, not tried |
| **Signed UKI** (kernel, initramfs and command line in one file on the ESP, signed) | **yes, with Secure Boot** | see the next section | upstream is experimental |
| **systemd-boot instead of GRUB** | not by itself | see the [bootloader research](/admin/build/bootloader-research/) | not possible on the ostree backend |

## Signed UKI and systemd-boot

A unified kernel image bundles the kernel, the initramfs and the kernel command line into one EFI program. Secure Boot verifies **the whole file**, so a changed initramfs or command line fails to boot. `grub.cfg` and the boot entries stop mattering. That is the real answer to the evil maid, and it needs no encrypted `/boot`.

What stands between this and quarkos (state of 2026-12-15, from [the Fedora sealed images post](https://fedoramagazine.org/sealed-atomic-desktops-test-images/), the [bootc composefs page](https://bootc-dev.github.io/bootc/experimental-composefs.html) and the [bootc sealed images man page](https://www.mankier.com/7/bootc-sealed-images), and our own VM tests):

1. **It needs bootc's composefs backend**, not the ostree one quarkos uses. That backend is **marked experimental**, with on-disk formats that may change. Fedora 44 ships sealed Atomic Desktop **test images** (systemd-boot, UKI, composefs with fs-verity, Secure Boot required); Fedora says they are tests, not signed with its official keys, and an option beside the normal images, not a replacement.
2. **Whose key?** Fedora's systemd-boot is not signed for the stock shim (the VM test gave `Access Denied` and a shim `Security Violation`). Either **we own a signing key** and enroll it on every machine, or the machine enrolls Fedora's signer certificate. With our own key, **every kernel update must be signed by us** at image build, and the key becomes the most valuable secret of the project. `bootc container ukify` builds and signs the UKI.
3. **Unfinished edges found in the VM:** on the composefs layout `/etc` was unlabelled (nobody could log in under enforcing SELinux until `restorecon`), bootc places no shim and handles no keys, and the update path (`bootc upgrade`, rollback, a second deployment on the ESP) was not tried. Details in the [bootloader research](/admin/build/bootloader-research/).
4. **Machines without Secure Boot gain nothing.** A UKI is only checked if the firmware checks it. The X220 has no Secure Boot, so a signed UKI would change nothing there.

**Recommendation:** do not change the boot chain now. Keep GRUB with the ostree backend, keep the after-boot check, and use Secure Boot where the machine has it, and keep a passphrase (not a TPM-only unlock) on machines where the threat matters.
Revisit when bootc's composefs backend is no longer marked experimental **and** the update, rollback and labelling problems above are closed. Then the project is "sealed image with our own key" as described in the bootloader research, in a VM first.

## What would be tried next, in this order

1. ~~Run `bootupctl validate` in a real session~~ Done 2026-12-16 (passed, see above).
2. An experiment in the VM rig: a sealed composefs image built with `bootc container ukify` and a test key, boot it with Secure Boot enforcing, change one byte of the initramfs inside the UKI and see the firmware refuse it. Then the update and rollback path.
3. On an X1 with a TPM 2.0: `systemd-pcrlock` with the root volume sealed to the boot state, and what a kernel update does to it.
4. The GRUB question only if there is a reason the other three do not cover: an `argon2id` unlock test of `/boot` in the VM.
