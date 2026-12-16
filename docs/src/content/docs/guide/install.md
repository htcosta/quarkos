---
title: "Install"
description: "Installing quarkos from the installer medium: what it asks, what it does to the disk, what to check afterwards."
sidebar:
  order: 20
---

quarkos has its own installer, `quarkos-install`: a full-screen terminal program that asks ten short questions, shows a summary, and only then erases the disk you chose. It runs from a small live
environment on the installer medium (a USB stick or an ISO), and the quarkos image itself travels on the same medium, so **the installation needs no network**.

:::caution
The installer has been run end to end in a virtual machine (UEFI with Secure Boot firmware, the medium attached as a USB stick) and on a ThinkPad X220. That machine has no Secure Boot or TPM 2.0 unlock, so those two parts are tested only in the virtual machine. The
[hardware checklist](/admin/hardening/deferred/#checklist-for-real-hardware) has the items that only real hardware can answer. The installer erases the whole disk you choose: read the summary page before you confirm.
:::

## Get the medium

```bash
# from the repository root, with an image archive from the shared output folder
mise run installer-iso -- output/quarkos-sway-XXXXXXXX.oci.tar
```

The script builds the installer program, the live environment and the ISO (about ten minutes the first time, it downloads Fedora packages), and prints the path of
`quarkos-installer-<hash>.iso` with its `.sha256`. Write it to a USB stick with `dd if=quarkos-installer-<hash>.iso of=/dev/sdX bs=4M conv=fsync status=progress`, or attach the ISO to a virtual machine.

Boot it with **UEFI and Secure Boot on**. The medium is booted by Fedora's signed shim and GRUB and a signed Fedora kernel, so no key has to be enrolled. The installer needs 2 GiB of memory and a disk of at least 40 GiB.

## The ten questions

The screen is a block of 104 by 36 characters in the middle of the console, drawn like [quarkos-control](/guide/using/control/): a header with the image facts, the steps on the left (`[x]` done, `>` where you are, `[ ]` to come), the page in titled panels (a muted line, an accent line on the panel you are in), and the keys on the last line. Under 100 columns the steps become a line at the top; on an 80x25 console there is no frame. The two password fields tell you at every key whether the two texts are the same. Every page has its own checks and tells you what is wrong in plain words. **Esc** goes back one page, **Ctrl+C** asks whether to quit. Nothing is written until the summary.

| # | Page | What it asks | What it checks |
|---|---|---|---|
| 1 | Keyboard layout | one of the console layouts (type to search), then a test field | the layout is **loaded into the installer's console at once**, so the passphrase you type next is the one you will type at boot |
| 2 | Disk | which disk to erase | the installer's own medium is never offered; a disk with something mounted cannot be taken; what is on the disk now is shown |
| 3 | Your account | user name, password twice | the same rules as the installed system: 14 characters or more, no dictionary words, not containing the user name |
| 4 | How the disk unlocks | on a computer with a TPM 2.0 and Secure Boot on: the passphrase, the TPM and a PIN (recommended), or the TPM alone. Otherwise only the passphrase. Then the passphrase (the recovery passphrase, when the TPM is used), the PIN if you chose one, and whether to make a recovery key | the same rules, and the passphrase must differ from your login password. What each way protects against is on [Disk unlock](/guide/security/disk-unlock/) |
| 5 | Name of this computer | host name (default `quarkos`) | a valid host name label |
| 6 | Time zone | search by city or country | the zone exists |
| 7 | Network | wired (automatic), Wi-Fi, or wired with a fixed address | Wi-Fi: scan, pick, password, and it **connects** to prove the password is right; open and enterprise networks are refused with the reason |
| 8 | DNS servers | Cloudflare security (default), Cloudflare, Quad9 or your own, then strict or opportunistic | server addresses, with `#name` for the certificate name |
| 9 | Time servers | the three NTS servers (default) or your own, with or without NTS | host names or addresses |
| 10 | Summary | everything you chose, no secrets | you must **type the disk name** to go on |

There is **one account**: it is the administrator (member of `wheel`, it asks for its own password to change the system), and root has no password and is locked. The language is fixed to `en_US.UTF-8`.

## What it does to the disk

The layout is fixed and the whole disk is erased.

| Partition | Size | What |
|---|---|---|
| EFI system partition | 512 MiB | the boot loader (shim and GRUB, installed by `bootupd`) |
| `/boot` | 1 GiB, ext4 | kernels and boot entries. It is **not** encrypted: GRUB cannot open argon2id LUKS2 |
| encrypted volume | the rest, LUKS2 with argon2id | btrfs, holding the whole system and your home folder |
| scratch | 12 GiB, at the end | **temporary**: the system image is unpacked here during the installation, then it is wiped, removed, and the encrypted volume grows into its place |

The root file system is btrfs, mounted with zstd compression (level 1) and no access times, which saves space and writes. The disk is **always encrypted**. Unlocking is by the passphrase typed at every start, by the TPM and a PIN, or by the TPM alone ([Disk unlock](/guide/security/disk-unlock/)); the passphrase is a key of the disk in every case. If you chose a **recovery key**, a further key is added to the volume and shown once on the last page, as eight groups of
four letters and digits. Write it down and keep it away from the computer. It is not saved anywhere.

## The steps of the installation

The progress page shows nine steps: check the machine, verify the system image (every block of the image on the medium is hashed and compared with its name), partition, encrypt, create the file systems,
unpack the image, install it with `bootc`, set up this machine (host name, keyboard, time zone, DNS, time servers, the network profile, the account, SELinux labels), and finish (sync, unmount, take the scratch
partition away). It takes about ten minutes in the test machine. If a step fails, the page says which one and why, and the installer has already unmounted and closed what it opened: **r** tries again,
**l** shows the log, **q** leaves to a shell. The log is also copied to the new system as `/var/log/quarkos-install.log`; it never contains a password or a key.

When it is done, the last page offers **r** (or Enter) to restart and **p** to power off, and nothing else: take the stick out first. Alt+F2 is still a shell if you want to look around.

## Without the screen

```bash
quarkos-install --answers answers.toml --yes     # install from a file, no questions
quarkos-install --dry-run --answers answers.toml # print every command that would run, change nothing
quarkos-install check answers.toml               # only check the answers
quarkos-install disks                            # the disks it would offer
quarkos-install --demo                           # the screens with fake disks, touches nothing
```

The answers file is TOML (`[disk]`, `[encryption]` with `unlock = "passphrase"`, `"tpm-pin"` (with `pin` or `pin_file`) or `"tpm"`, `[user]`, `[host]`, `[locale]`, `[network]`, `[dns]`, `[time]`); unknown keys are an error. Passwords can be given inline or as `password_file` / `passphrase_file`.
This is how the engine is tested in the virtual machine.

## What you see after the install

1. The disk unlock screen on the quarkos boot screen (Plymouth): the passphrase or the PIN, typed on the layout you chose. With the TPM alone it does not appear.
2. The quarkos greeter, then the sway session, on the same layout.
3. `systemctl --failed` is empty and SELinux is enforcing. The installer log is in `/var/log/quarkos-install.log`.

How the boot and login work is on [Boot and login](/guide/using/boot-and-login/). Continue with [First steps](/guide/first-steps/). How the installer is built and what the tests found is on [The installer](/admin/build/installer/).

## Known gaps

- The Secure Boot path and the TPM choices of the installer have not run on physical hardware yet (see the checklist). The firmware's Secure Boot trust of the Fedora shim is the same as for the installed system.
- After an install the system follows `localhost/quarkos:sway` for updates, which does not exist anywhere, so `bootc upgrade` has nothing to follow until a registry exists (see [Updates](/guide/using/updates/)). Run
  `run0 bootc switch <registry>/quarkos:<tag>` once then.
- The Wi-Fi page handles networks with a password (WPA2/WPA3 personal). Open and enterprise networks are set up after the installation, with `quarkos-control` or `nmtui`.
- Only `en_US.UTF-8`, one user, and the one disk layout. A second disk, dual boot and other layouts are not offered, on purpose.
