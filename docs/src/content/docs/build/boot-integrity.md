---
title: "Boot integrity"
description: "Why /boot is not encrypted, what that exposes and what it does not, what quarkos checks, and why the boot chain is GRUB under Secure Boot."
---

The data on the disk is encrypted. The small part that starts the machine is not, and cannot be with the tools quarkos is built on. That part holds no secret, but it is the one place where someone with the machine in their hands could plant something that captures your passphrase.

Encrypting `/boot` does not fix that well. What fixes it is a boot chain that verifies the initramfs, which means a signed unified kernel image (UKI), and that is not available on the ostree backend quarkos uses. So quarkos detects a changed boot file after the boot, and Secure Boot and the choice of unlock decide how much more protection you get.

## What is on the disk

The installer lays the disk out as follows ([The installer](/build/installer/)):

| Partition | Encrypted | What is in it |
|---|---|---|
| EFI system partition (FAT, 512 MiB) | no, never | `shim`, `grubx64.efi` and a small `grub.cfg` that only finds `/boot` |
| `/boot` (ext4, 1 GiB) | no | `grub2/grub.cfg`, the boot entries (which carry the kernel command line), the kernel and the initramfs of each deployment |
| Root (btrfs inside LUKS2, `aes-xts-plain64`, key derivation `argon2id`) | yes | the system, `/etc`, `/var` and your home |

The firmware reads only the EFI partition, so that one can never be encrypted. Everything after it is a choice.

## Why `/boot` is not encrypted

1. **The boot loader has to read the kernel before anything is unlocked.** The firmware starts shim, shim starts GRUB, GRUB loads the kernel and the initramfs, and the initramfs asks for your passphrase. An encrypted `/boot` would have to be unlocked by GRUB first.
2. **GRUB cannot unlock the root volume.** Stock GRUB 2.12 reads LUKS2 only with the `pbkdf2` key derivation, not `argon2id` (support is in out-of-tree patches and upstream work, see the [Libreboot note](https://libreboot.org/news/argon2.html) and the [Gentoo wiki](https://wiki.gentoo.org/wiki/Encrypted_bootable_media_with_SecureBoot/GRUB/LUKS)). The root volume uses `argon2id`, the stronger choice. An encrypted `/boot` would be a second LUKS volume with the weaker derivation and a second passphrase prompt, unless the key is embedded in the initramfs, which then sits on the encrypted `/boot`.
3. **bootc and bootupd assume a plain `/boot`.** bootupd installs GRUB and writes the small `grub.cfg`, bootc writes the boot entries with `root=` and `boot=` UUIDs, and every update regenerates both. Any other layout would have to be repaired by hand at each update, and a mistake there is an unbootable machine.
4. **The TPM cannot help GRUB.** GRUB does not talk to the TPM, so a TPM-sealed key cannot unlock a `/boot` that GRUB reads. TPM unlock works for the root volume only, in the initramfs ([Disk unlock](/security/disk-unlock/)).

## What an unencrypted `/boot` exposes

| Someone with the disk can | Matters? |
|---|---|
| Read the kernel and the initramfs | No secret in them: they are the public Fedora kernel and the public build, and the initramfs holds no key (the file is mode 0600 anyway) |
| Read the kernel command line and the root UUIDs | It shows which hardening is on. It gives no way in |
| Read your files | No. They are in the LUKS volume |
| Replace the initramfs, `grub.cfg` or the entries | Yes, this is the risk. A changed initramfs can copy the passphrase you type, store it, and hand it over later |
| Replace shim or GRUB | Only with Secure Boot on does the firmware refuse unsigned binaries. With it off nothing stops it |

This is the "evil maid" attack. It needs physical access while the machine is off. You then type the passphrase into the modified boot, and the attacker needs a second visit or a network path to collect it. It does not work against a stolen, switched-off machine that is never returned.

Secure Boot covers part of the chain: the firmware checks shim, shim checks GRUB, and GRUB through shim checks the kernel. It does not check the initramfs, `grub.cfg` or the boot entries. That gap is the point of this page. The kernel arguments `lockdown=integrity` and `module.sig_enforce=1` stop a running system from being used to rewrite the kernel, but that is about the running system, not about the files at rest.

## What quarkos checks

The section Boot files of `quarkos check audit --root` ([Verification](/build/verification/)) reads the unencrypted part from the running system:

- ostree names every boot folder after the SHA-256 of the kernel followed by the initramfs. The audit hashes each folder and compares the result with its name. A changed kernel or initramfs fails.
- The kernel and initramfs that are running must be identical to the copies in `/usr/lib/modules/<version>/`, which ostree protects and a changed `/boot` does not touch.
- No boot entry may carry `init=`, `rd.break`, `rd.shell` (other than `rd.shell=0`), `single`, `emergency`, `systemd.unit=`, `systemd.debug_shell`, `selinux=0`, `enforcing=0`, `module.sig_enforce=0` or `lockdown=none`. `rd.shell=0` and `rd.emergency=halt` are quarkos's own and are the safe values.
- GRUB runs `/boot/grub2/custom.cfg` as commands at every boot. The only thing allowed in it is the block `quarkos-grub-theme` writes for the boot menu theme (marked by `# BEGIN` and `# END` lines); any other command fails the audit.
- The Secure Boot state is shown, and `bootupctl validate` checks that the EFI partition holds what bootupd installed. It needs root and a real session.

This runs after the boot. If the initramfs was already modified and captured the passphrase, the check can tell you afterwards, but the capture has happened. Treat a failure as "change the passphrase, reinstall the boot files from the image, and find out how the disk was reached", not as protection. The reference the check compares against, `/usr` inside the image, is protected by ostree, so a changed `/boot` cannot also change what it is compared with.

## The options

| Option | Closes the initramfs gap? | Cost | State |
|---|---|---|---|
| Keep GRUB and check after the boot | detects, does not prevent | none | in the image |
| Secure Boot on | the kernel only | nothing to enroll: Fedora's shim and GRUB are accepted by stock firmware | supported on firmware that has it |
| Passphrase unlock instead of a TPM that releases the key by itself | no, but a TPM-only unlock hands the key to a modified boot chain as readily as to a good one, and a passphrase is typed only by you | typing it at every start | a choice at install time |
| TPM unlock sealed to PCR 7 (the Secure Boot state) | no: PCR 7 does not measure the initramfs | none | a choice at install time |
| TPM unlock sealed to measurements of the initramfs (`systemd-pcrlock`) | yes | re-sealing at every kernel update, TPM 2.0 needed | not used |
| Encrypted `/boot` with GRUB | no: GRUB, shim and the EFI partition stay readable and replaceable, and a changed GRUB asks for the passphrase | a second LUKS volume, `pbkdf2`, two prompts, hand-fixed updates | not used |
| Signed UKI | yes, with Secure Boot | see below | not used |
| systemd-boot instead of GRUB | not by itself | see below | not possible on the ostree backend |

## Signed UKI and systemd-boot

A unified kernel image bundles the kernel, the initramfs and the kernel command line into one EFI program. Secure Boot verifies the whole file, so a changed initramfs or command line fails to boot, and `grub.cfg` and the boot entries stop mattering. That is the real answer to the evil maid, and it needs no encrypted `/boot`. What stands between it and quarkos:

1. **It needs bootc's composefs backend**, not the ostree backend quarkos uses. That backend is marked experimental, with on-disk formats that may change. Fedora's sealed Atomic Desktop images (systemd-boot, UKI, composefs with fs-verity, Secure Boot required) are test images, not signed with Fedora's official keys.
2. **Whose key?** Fedora's systemd-boot is not signed for the stock shim: the firmware answers `Access Denied`, or shim a `Security Violation`. Either quarkos owns a signing key and every machine enrolls it, or each machine enrolls Fedora's signer certificate. With its own key, every kernel update must be signed at image build, and the key becomes the most valuable secret of the project. `bootc container ukify` builds and signs the UKI.
3. **Unfinished edges.** On the composefs layout `/etc` is unlabelled, so nobody can log in under enforcing SELinux until `restorecon` has run. bootc places no shim and handles no keys. The update path (`bootc upgrade`, rollback, a second deployment on the EFI partition) is not proven.
4. **Machines without Secure Boot gain nothing.** A UKI is checked only if the firmware checks it.

### Why GRUB

bootc supports systemd-boot only on its composefs backend, and `bootc install --bootloader systemd` on the ostree backend is refused because bootupd is required there. Fedora signs its systemd-boot, but not for the stock shim: shim 16.1 embeds the older Fedora CA as its vendor certificate, and the CA that signs systemd-boot is not in it. Every working setup enrolls a key or puts shim in front of systemd-boot. GRUB is dual-signed, so it works with stock firmware, bootupd keeps it up to date, and revocations (SBAT) arrive with Fedora's own updates. systemd-boot is a much smaller program than GRUB (no scripting language, no file system drivers, no network stack), but replacing GRUB would trade a maintained, vendor-signed boot path for one quarkos would assemble and maintain itself in the most security-critical place on the machine.

So the image keeps GRUB with the ostree backend and Secure Boot where the firmware has it, keeps the after-boot check, and leaves the choice of a passphrase or TPM unlock to you. The decision is revisited when bootc's composefs backend is no longer marked experimental, its update, rollback and labelling problems are closed, and either Fedora's shim trusts Fedora's systemd-boot or the project owns a boot signing key. The end state is then a sealed image: a UKI signed with the project's key, systemd-boot, its keys enrolled in the firmware, and a composefs root. It removes shim and GRUB, and it also removes the ability to run anything signed only by Fedora or Microsoft. See [Decisions](/decisions/).
