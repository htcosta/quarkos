---
title: "Install"
description: "Requirements, the installer medium, the eleven questions the installer asks, what it does to the disk and what to check afterwards."
---

quarkos has its own installer, `quarkos-install`: a full-screen terminal program that asks eleven short questions, shows a summary, and only then erases the disk you chose. It runs from a small live environment on the installer medium (a USB stick or an ISO). The quarkos image travels on the same medium, so **the installation needs no network**. Only the optional software of question 10 is downloaded, and only if you choose it.

:::caution
The installer erases the whole disk you choose. Read the summary page before you confirm.
:::

## Requirements

| Requirement | What it needs |
|---|---|
| Processor | x86-64, Intel or AMD. |
| Firmware | UEFI. BIOS boot is not supported. |
| Secure Boot | Recommended, not required. The installer medium boots through Fedora's signed shim and GRUB with a signed Fedora kernel, so no key has to be enrolled. The installer warns when Secure Boot is off. |
| TPM 2.0 | Optional. It enables [unlock of the disk by the TPM](/security/disk-unlock/) (alone or with a PIN), and the installer offers it only when a TPM 2.0 is present **and** Secure Boot is on. |
| Memory | 2 GiB for the installer, which runs from memory. |
| Disk | One disk of at least 30 GiB. It is erased completely. Dual boot, a second disk and other layouts are not offered. |
| Network | Not needed to install. Needed only for the optional software (question 10), which is downloaded from its vendors at the end. |

The image carries the drivers and firmware of common hardware:

| Hardware | What is included |
|---|---|
| Graphics | Mesa with `iris` (Intel), `radeonsi` (AMD) and `nouveau` (NVIDIA), and the firmware of all three (`intel-gpu-firmware`, `amd-gpu-firmware`, `nvidia-gpu-firmware`). OpenGL only, no Vulkan drivers. The proprietary NVIDIA driver is not offered: it cannot load under module signing and kernel lockdown. |
| CPU microcode | Intel (`microcode_ctl`) and AMD (`amd-ucode-firmware`). |
| Wi-Fi | NetworkManager with iwd; Intel (`iwlwifi`), Realtek, MediaTek and Atheros firmware, for the chips of laptops (the access point, router and phone chips in those packages are removed at build time, see [Decisions](/decisions/)). WPA2 and WPA3 personal. |
| Bluetooth | `bluez` with the Intel Bluetooth firmware; Realtek and MediaTek firmware ride along in their packages. |
| Sound | PipeWire and WirePlumber, SOF firmware, ALSA UCM, Intel audio and Cirrus amplifier firmware, and `linux-firmware` for the amplifiers and SoundWire audio that no vendor package carries. |
| Cameras | UVC webcams with the kernel; MIPI cameras through `libcamera` and the PipeWire camera portal. |
| Thunderbolt, power, firmware | `bolt`, `power-profiles-daemon`, `thermald`, `fwupd`. |

Not supported: mobile broadband modems, fingerprint readers, ARM.

## Get the medium

Every release publishes the installer as an image of its own, `ghcr.io/htcosta/quarkos-installer`, signed with the same key as the system. The ISO is about 2.7 GB, too big for a release file, so it travels as the one layer of that image. `flash.sh` takes the ISO out of the image, checks it against its checksum and writes it to a USB stick:

```bash
podman create --name quarkos-installer ghcr.io/htcosta/quarkos-installer:stable /flash.sh
podman cp quarkos-installer:/flash.sh .
podman rm quarkos-installer
lsblk                          # find the stick: the whole disk, for example /dev/sdb
bash flash.sh /dev/sdb
```

`flash.sh` refuses a device that is mounted, a device that holds the running system and one that is smaller than the ISO, and asks you to type the device name before it writes anything. Everything on the stick is erased. It uses podman, or docker when there is no podman, and writes with `sudo`, or with `run0` where there is no `sudo`, as on quarkos.

- **The ISO as a file.** `bash flash.sh --extract-only` leaves `quarkos-installer.iso` in the current folder, for any tool that writes an ISO to a stick. With `dd`: `sudo dd if=quarkos-installer.iso of=/dev/sdb bs=4M conv=fsync status=progress` (on quarkos, `run0` in place of `sudo`, and the full path of the file).
- **Another version.** `bash flash.sh --image ghcr.io/htcosta/quarkos-installer:<version> /dev/sdb`. The versions are the release tags, and `stable` is the newest. A candidate that is not promoted yet is fetched as `:testing`, not by its version: that is the only tag the testing key is accepted for.
- **Check the signature.** `flash.sh` does it itself when `cosign` is installed, with the key of the channel in the image reference (`--key FILE` for another key); without `cosign` it says that the signature was not checked, because the checksum of the ISO comes out of the same image and catches a damaged copy, not a replaced one. By hand: `cosign verify --key cosign.pub --insecure-ignore-tlog=true ghcr.io/htcosta/quarkos-installer:stable`. The public key is `etc/pki/containers/quarkos-cosign.pub` in the repository and in every installed system, and a quarkos machine checks it by itself when it pulls the image.
- **Build it yourself.** From an image archive, see [The installer](/build/installer/).

## The eleven questions

The screen is a block in the middle of the console, two thirds of its width and height (at least 104 by 36 characters, at most 150 by 46, and the whole console when it is smaller), drawn like [quarkos-control](/use/control/): a header with the image facts, the steps on the left (`[x]` done, `>` where you are, `[ ]` to come), the page in titled panels, and the keys on the last line. Under 100 columns the steps become a line at the top. The two password fields tell you at every key whether the two texts are the same. Every page checks its answers and says what is wrong in plain words. **Esc** goes back one page, **Ctrl+C** asks whether to quit. Nothing is written until the summary.

| # | Page | What it asks | What it checks |
|---|---|---|---|
| 1 | Keyboard layout | one of the console layouts (type to search), then a test field | the layout is loaded into the installer's console at once, so the passphrase you type next is the one you will type at boot |
| 2 | Disk | which disk to erase | the installer's own medium is never offered; a disk with something mounted cannot be taken; what is on the disk now is shown |
| 3 | Your account | user name, password twice | the rules of the installed system: 14 characters or more, no dictionary words, not containing the user name |
| 4 | How the disk unlocks | with a TPM 2.0 and Secure Boot on: the passphrase, the TPM and a PIN (recommended), or the TPM alone. Otherwise only the passphrase. Then the passphrase (the recovery passphrase when the TPM is used), the PIN if you chose one (6 to 64 characters), and whether to make a recovery key | the same password rules, and the passphrase must differ from your login password and from the PIN. What each way protects against is on [Disk unlock](/security/disk-unlock/) |
| 5 | Name of this computer | host name (default `quarkos`) | a valid host name label |
| 6 | Time zone | search by city or country | the zone exists |
| 7 | Network | wired (automatic), Wi-Fi, or wired with a fixed address | Wi-Fi: scan, pick, password, and it connects to prove the password is right; open and enterprise networks are refused with the reason |
| 8 | DNS servers | a preset: default (Cloudflare's family servers, then Quad9), Cloudflare, Quad9, or your own; then strict or opportunistic | server addresses, with `#name` for the certificate name |
| 9 | Time servers | the default NTS servers (time.cloudflare.com, ptbtime1.ptb.de, nts.time.nl) or your own, with or without NTS | host names or addresses |
| 10 | Software | optional software that is not in the image: the 1Password app, the 1Password, Bitwarden and Proton Pass command lines, the NetBird, Twingate and Tailscale VPN clients, and [extra fonts](/use/recipes/#extra-fonts). Tick what you want with the space bar; Enter with nothing ticked goes on. A second list then offers the official Brave extensions of the three password managers, each with or without its program | the names are fixed. Nothing is downloaded now, see [Optional software](#optional-software) |
| 11 | Summary | everything you chose, no secrets (the software included) | you must **type the disk name** to go on |

There is **one account**. It is the administrator (a member of `wheel`, it asks for its own password to change the system), and root has no password and is locked. The language is `en_US.UTF-8`.

## Optional software

The image carries no password manager, no VPN client apart from what the system itself needs, and no fonts for scripts beyond Latin, Greek and Cyrillic. The software of question 10 is installed on the new system by `quarkos recipes`, the tool that installs and checks software that is not part of the image: it downloads each program from its vendor and checks it the way its recipe says (a signature, or the checksum the vendor publishes). The installer runs it for what you ticked, in the installed system, at the end of the setup of the machine and before the labels are written. It needs a network connection **while the installer runs**: the live system uses the connection it has: a wired network with DHCP, or the Wi-Fi you connected to on the network page. A fixed address is only set up on the installed system, so with that choice the downloads work only if the wired network also hands out addresses.

- **No network, or a download that fails: the installation still succeeds.** Nothing is lost except the software. The last page lists what is missing, for example `Tailscale could not be installed (no network?). Install it later: quarkos recipes install tailscale`, and the same words are in the log.
- **The download uses the installer's own connection**: a cable, or the Wi-Fi set up in question 7. A password that did not connect can be kept with `s`, but then nothing is downloaded.
- **Install later.** On the installed system, `quarkos recipes install NAME` installs one (`1password`, `1password-cli`, `bitwarden-cli`, `proton-pass-cli`, `netbird`, `twingate`, `tailscale` or `extra-fonts`); `quarkos recipes install NAME --extension` also puts the official Brave extension of a password manager in place. Without a terminal and without the flag, no extension is installed. `quarkos recipes` asks for the administrator password itself, so there is no `run0` in front.
- **The extension is a choice of its own.** It is installed by a Brave policy from the Chrome Web Store, only for what you ticked in the second list, whether or not you ticked the command line program. The installer only writes the policy, so it works without a network; Brave downloads the extension when it has one. Later, `quarkos recipes extension NAME on` does the same.

## What it does to the disk

The layout is fixed and the whole disk is erased.

| Partition | Size | What |
|---|---|---|
| EFI system partition | 512 MiB | the boot loader (shim and GRUB, installed by `bootupd`) |
| `/boot` | 1 GiB, ext4 | kernels and boot entries. It is not encrypted: GRUB cannot open argon2id LUKS2 |
| encrypted volume | the rest, LUKS2 with argon2id | btrfs, holding the whole system and your home folder |
| scratch | 12 GiB, at the end | temporary: the system image is unpacked here during the installation, then it is wiped, removed, and the encrypted volume grows into its place |

The root file system is btrfs, mounted with zstd compression (level 1) and no access times. The disk is **always encrypted**. It unlocks by the passphrase typed at every start, by the TPM and a PIN, or by the TPM alone ([Disk unlock](/security/disk-unlock/)); the passphrase is a key of the disk in every case. If you chose a **recovery key**, a further key is added to the volume and shown once on the last page, as eight groups of four letters and digits. Write it down and keep it away from the computer. It is not saved anywhere.

## The steps of the installation

The progress page shows nine steps: check the machine, verify the system image (every block of the image on the medium is hashed and compared with its name), partition, encrypt, create the file systems, unpack the image, install it with `bootc`, set up this machine (host name, keyboard, time zone, DNS, time servers, the network profile, the account, the optional software you chose, SELinux labels), and finish (sync, unmount, take the scratch partition away). It takes about ten minutes, plus the downloads if you chose software.

If a step fails, the page says which one and why, and the installer has already unmounted and closed what it opened: **r** tries again, **l** shows the log, **q** leaves to a shell. The log is copied to the new system as `/var/log/quarkos-install.log`; it never contains a password or a key.

When it is done, the last page offers **r** (or Enter) to restart and **p** to power off. Take the stick out first.

## Without the screen

```bash
quarkos-install --answers answers.toml --yes     # install from a file, no questions
quarkos-install --dry-run --answers answers.toml # print every command that would run, change nothing
quarkos-install check answers.toml               # only check the answers
quarkos-install disks                            # the disks it would offer
quarkos-install --demo                           # the screens with fake disks, touches nothing
```

The answers file is TOML with the tables `[image]`, `[disk]`, `[encryption]` (`unlock = "passphrase"`, `"tpm-pin"` with `pin` or `pin_file`, or `"tpm"`), `[user]`, `[host]`, `[locale]`, `[network]`, `[dns]`, `[time]` and `[software]`. Unknown keys are an error. `[software]` has two lists, both empty by default: `recipes` (names from `1password`, `1password-cli`, `bitwarden-cli`, `proton-pass-cli`, `netbird`, `twingate`, `tailscale`) and `brave_extensions` (the password managers whose Brave extension is turned on; they need not be in `recipes`). An unknown name, or an extension of a recipe that has none (a VPN client), is a problem that `quarkos-install check` reports.

```toml
[software]
recipes = ["bitwarden-cli", "tailscale"]
brave_extensions = ["bitwarden-cli"]
```

An unattended install prints a `warning:` line for every recipe that could not be installed and every extension that could not be turned on. Passwords can be given inline or as `password_file` and `passphrase_file`.

## After the install

1. The disk unlock screen on the quarkos boot screen: the passphrase or the PIN, typed on the layout you chose. With the TPM alone it does not appear.
2. The quarkos greeter, then the sway session, on the same layout.
3. `systemctl --failed` is empty and SELinux is enforcing. `quarkos check audit` confirms the rest.
4. The installed system follows `ghcr.io/htcosta/quarkos:stable` for updates, the tag of the newest signed release. `run0 bootc upgrade` and the daily staging pick up new releases, see [Updates](/use/updates/).

How boot and login work is on [Boot and login](/use/boot-and-login/). Continue with [First steps](/start/first-steps/).
