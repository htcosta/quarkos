---
title: "The installer"
description: "How quarkos-install is built: the engine, the interface, the live environment, and what each test in the virtual machine taught."
sidebar:
  order: 30
---

`quarkos-install` is a Go program in `installer/`, in the same style as [`quarkos-control`](/guide/using/control/): Bubble Tea, the quarkos palette, and it wraps the tools the system already trusts
(`sfdisk`, `cryptsetup`, `mkfs.*`, `podman`, `nmcli`) instead of reimplementing them. What it asks and what the person sees is on [Install](/guide/install/). This page is about how it works.

## Two layers

| Layer | Package | Job |
|---|---|---|
| Engine | `internal/engine` | takes one `Answers` structure, checks it, installs. Never asks anything |
| Interface | `internal/ui` | fills the structure in, page by page, then shows a summary that has to be confirmed |
| Rules | `internal/policy` | the checks an answer must pass: the same as on the installed system (length and user-name rule of `pwquality.conf.d`, `useradd`'s name rules, RFC 1123 host names, addresses) |
| Disks | `internal/disks` | the installable disks from `lsblk -J`, with the installer's own medium and anything mounted marked |
| Commands | `internal/sys` | every command goes through a `Runner`: the real machine, a dry run that prints, or a recorder in tests. Passwords are on stdin only and never printed |

An answers file (TOML) and the interface produce the same structure, so an unattended install (`--answers`) exercises exactly the engine the screens use. That is how most of the testing was done.

## How the screen is drawn

`internal/ui/chrome.go` is the frame: `panel` (a titled box, straight corners because the Linux console font has no rounded ones; the same font also has no check marks, arrows, dots or ellipsis, so only box lines, `•`, `█ ░`, `>` and `[x]` are used), `leadText` (paragraphs of at most 62 cells with a blank line between them), the steps list, the key line, and `frame`, which puts the header, steps, page and keys in a block of at most 104 x 36 and centres it. The pages only return their lead text and panels. Designed on a canvas first and approved before it was coded (2026-12-14). `QUARKOS_DUMP=1 go test ./internal/ui -run TestWholeFlow -v` prints every screen of the flow (`QUARKOS_SIZE=80x25` for another console).

## The install, step by step

1. **Check the machine**: root, UEFI, the tools exist, enough memory, Secure Boot state (a warning when it is off), the disk is a real, unused, big enough disk that is not the medium.
2. **Verify the image**: every blob of the OCI directory on the medium is hashed and compared with its file name.
3. **Partition**: `sfdisk` writes the GPT: EFI 512 MiB, `/boot` 1 GiB, the LUKS partition, and a 12 GiB scratch partition at the end.
4. **Encrypt**: `luksFormat --type luks2 --pbkdf argon2id`, the passphrase on stdin; with a recovery key, a generated second key (160 bits, no look-alike characters) from a key file in `/run`; then, for the TPM ways, `systemd-cryptenroll --tpm2-device=auto --tpm2-pcrs=7` (the passphrase is read from stdin, the PIN comes in the `NEWPIN` environment variable, so neither is on a command line); then open the volume. The TPM ways need a TPM 2.0 and Secure Boot on, checked in step 1; the passphrase way never touches the TPM.
5. **File systems**: vfat, ext4, btrfs, and mounts under `/run/quarkos-install/target`.
6. **Unpack the image**: `skopeo copy` from the OCI directory into container storage on the scratch partition, which is mounted at `/var/lib/containers`.
7. **Install**: `podman run` the quarkos image and run `bootc install to-filesystem` inside it, with the unlock (`rd.luks.uuid`, and `rd.luks.options=<uuid>=tpm2-device=auto` for the TPM ways) and keyboard (`vconsole.keymap`) kernel arguments added.
8. **Set up this machine**: write the host name, time zone, keyboard (`/etc/vconsole.conf` and `/etc/quarkos/keyboard.conf`), DNS and time-server files, the NetworkManager profile, create the account (uid 1000, `wheel`, `zsh`), lock root, copy `/etc/skel` into the home folder, and give everything it wrote its SELinux label (`setfiles` with the image's own file contexts).
9. **Finish**: sync, unmount the scratch partition, wipe it, delete it, grow the encrypted volume and btrfs into its space, unmount everything, close the volume.

If any step fails, the engine unmounts and closes what it opened, so the machine is left as clean as it can be, and the interface offers to try again.

## The live environment and the ISO

The medium holds a **small Fedora root** (`installer/live/Containerfile`: kernel, NetworkManager with the Wi-Fi firmware the ThinkPad needs, the disk tools, podman and skopeo, `libpwquality`), the quarkos image
**unpacked as an OCI directory**, and Fedora's signed shim and GRUB. `installer/build-iso.sh` assembles it: the root becomes a zstd squashfs that the dracut live module mounts with an overlay in memory, the
boot files go into an EFI image, and `xorriso` writes an ISO that is also a GPT disk (so `dd` to a stick works). The kernel command line carries the quarkos console palette and
`enforcing=0`, `consoleblank=0`, and what keeps the screen clean between GRUB and the welcome page (`rd.overlay`, the current name of the live overlay option; `systemd.show_status=false`; the resolver sockets masked; a `clear` in the GRUB entry). Console 1 runs the installer; console 2 is a root shell for looking around (the medium has no secrets, so no password).

The whole medium is about 2.7 GB, against 3.3 GB for the Anaconda ISO it replaces.

## What the tests found

### TPM unlock (2026-12-15, a software TPM in the test VM)

- The initramfs needs a replacement of dracut's `tpm2-tss` module: the original refuses to run without the `tpm2` command (tpm2-tools is not installed), and both the base image and `systemd-cryptsetup` ask for it by name. The image build checks that the token plugin and the TPM libraries are in the initramfs.
- TPM alone: the installed system starts without typing. A changed Secure Boot state (firmware without keys) makes the TPM refuse, the passphrase prompt appears, and the TPM key works again at the next normal start.
- `quarkos-tpm remove` and `enroll --pin` work on the installed system; the PIN unlocks. Three wrong PINs, then the prompt asks for the passphrase. A passphrase-only install has no TPM token, and `quarkos-tpm enroll` on it unlocks by itself at the next start without the `rd.luks.options` argument.
- The installer's step list hid the current step on an 80-column console; it now scrolls around the current one.


Each line is something that did not work in the virtual machine, and what it changed. The list is kept because most of these cannot be found by reading documentation.

| Found | Cause | Fix |
|---|---|---|
| The disk list missed every partition and mount point | `lsblk -J` prints a flat list unless the first column is `NAME` | `NAME` first; a test pins the argument |
| The highlighted list row had no text | a `pad(label, 0)` clipped it to nothing | plain bold render; the whole-flow test now checks the screen |
| `pwscore` refused every password | the live root had no cracklib dictionary | `cracklib-dicts` added; a missing dictionary no longer blocks (the Go rule still applies) |
| `bootc install` failed with "prepare-root.conf not found", on the host and in a container | `bootc` has to run **inside the image it installs** (it reads its own root for kernel arguments, boot loader files and the ostree configuration) | run it with `podman run <image>` |
| The image did not fit in memory | zram compressed it only 1.4:1 (it is mostly compressed files already); it needed over 4 GiB of RAM | unpack onto a scratch partition of the target disk instead |
| `cryptsetup open` hung | (container test only) the device-mapper udev semaphore is per IPC namespace | `--ipc=host` in the container test; not an issue in the live system |
| `skopeo` ran out of space writing a temporary file | it unpacks layers under `/var/tmp`, which is memory in the live system | `--tmpdir` on the scratch partition |
| podman said "overlay is not supported over overlayfs" and then **kept saying so** | one early use of the default store on the live root cached "unsupported" in `/run` for the rest of the boot | the store is mounted at `/var/lib/containers` **before** anything uses it; podman inside and outside the image then agree on the path |
| `bootc`: "Failed to enter install_t" | the live kernel has SELinux but no policy loaded | the live root has the targeted policy in **permissive** mode and `enforcing=0` (installing the policy by hand made it enforcing against an unlabelled root and broke the shell, which is why it is baked in) |
| `bootc`: "context_new() failed" | with no policy, every process context is just `kernel` | same fix: a loaded policy gives real contexts |
| `bootc`: no space left in `/var/tmp` | importing from container storage exports every layer to a temporary file | import straight from the OCI directory (`--source-imgref oci:/payload`, mounted into the container); it took 10 seconds |
| the new system was read-only when the installer tried to write the account | `bootc` mounts the target read-only when it finishes | `--skip-finalize` |
| `chpasswd --root` failed in PAM | it runs the PAM stack of an unbooted system | the installer hashes the password itself (`openssl passwd -6`, 200,000 rounds, stdin only) and writes the shadow entry; the system's `passwd` uses yescrypt afterwards |
| `setfiles` failed on `usbguard_tmpfs_t` | it checks contexts against the policy loaded in the live kernel, which does not know the types the image adds | `setfiles -c <the image's binary policy>` |
| `cryptsetup resize` failed ("Nothing to read on input") | it needs the key again | the passphrase on stdin; the volume and btrfs then grow to the whole disk |
| The login screen stayed on the US layout while sway and the passphrase prompt followed the choice | greetd starts the greeter with a clean environment, so a service `EnvironmentFile` has no effect | `quarkos-greeter-session`, the command greetd runs, sources `/etc/quarkos/keyboard.conf` before it starts cage |
| the console showed black after ten minutes | console blanking | `consoleblank=0` |
| choosing power off on the last page ended in a shell, and the machine stayed on | `systemctl poweroff` returns at once; the live session then went on to a bash shell, which ignores the shutdown signal, so the shutdown waited for it | the installer waits after queueing a restart or power off, and the last page has no way to a shell |
| the first line of the screen was cut off on the console | at 1280x800 with the large console font the screen is 80x25 | the body is fitted to the height, lists size themselves, the welcome text is short |

## Tests

```bash
mise run installer-test     # gofmt, vet, unit tests
mise run installer-demo     # the interface with fake disks and a simulated install
mise run installer-iso -- <image archive>
```

The unit tests cover the rules, the disk parsing, every generated file, the order of the commands of a whole install (with a recording runner), that no secret reaches the log or a command line, that a failure
unmounts and closes, that the installer refuses its own medium, and the whole interface driven by key presses against a fake backend (including a weak password, a wrong Wi-Fi password, a failing step and
a retry). The real run is the ISO booted in the rig under Secure Boot firmware, as a USB stick, with the keyboard driven through QEMU.
