---
title: "The installer"
description: "How quarkos-install and its live ISO are built: the engine, the interface, the install steps and the live environment."
---

`quarkos-install` is a Go program in `installer/`, in the same style as [`quarkos-control`](/use/control/): Bubble Tea, the quarkos palette, and a thin layer over the tools the system already trusts (`sfdisk`, `cryptsetup`, `mkfs.*`, `podman`, `nmcli`) instead of reimplementations of them. What it asks and what you see is on [Install](/start/install/). This page is about how it works.

## Layers

| Layer | Package | Job |
|---|---|---|
| Answers | `internal/answers` | the one structure of everything the installer asks, with its defaults. Read from a TOML file or filled in by the interface. Unknown keys are an error |
| Engine | `internal/engine` | takes the answers, checks them, installs. Never asks anything |
| Interface | `internal/ui` | fills the answers in, page by page, then shows a summary that has to be confirmed |
| Rules | `internal/policy` | the checks an answer must pass, the same as on the installed system: the length rule of `pwquality.conf.d`, `useradd`'s user-name rules, RFC 1123 host names, addresses |
| Disks | `internal/disks` | the installable disks from `lsblk -J`, with the installer's own medium and anything mounted marked |
| Commands | `internal/sys` | every command goes through a `Runner`: the real machine, a dry run that prints, or a recorder in tests. Passwords go on stdin and are never printed |

An answers file and the interface produce the same structure, so an unattended install exercises exactly the engine the screens use.

## Command line

```
quarkos-install                          the interface
quarkos-install --answers FILE [--yes]   no questions: install from an answers file
quarkos-install --dry-run ...            print what would run, change nothing
quarkos-install --demo                   the interface with fake disks and a simulated install
quarkos-install --image REF              the image source, overriding the answers
quarkos-install disks                    list the disks it would offer
quarkos-install check FILE               check an answers file
```

`--log FILE` sets the installation log (default `/run/quarkos-install.log`). With `--answers` and no `--yes`, the installer shows what will be erased and waits for you to type the disk name.

The answers file has the sections `image`, `disk`, `encryption`, `user`, `host`, `locale`, `network`, `dns`, `time` and `software`. `image.source` is where the payload is read from (default `oci:/run/initramfs/live/quarkos-oci`, the unpacked image on the medium). `image.target` is the reference the installed system follows for `bootc upgrade`; when it is empty it is `ghcr.io/htcosta/quarkos:stable` (`answers.DefaultImageTarget`), so a new system follows the registry from its first boot ([Updates](/use/updates/)). A lab that has no registry sets it, for example to `localhost/quarkos:dev`. `encryption.unlock` is `passphrase` (the default), `tpm` or `tpm-pin`. `software.recipes` and `software.brave_extensions` name the optional software to install with `quarkos recipes` (empty by default); see [Optional software](#optional-software).

## The screen

`internal/ui/chrome.go` is the frame: `panel` (a titled box), `leadText` (paragraphs of 62 cells, up to 96 in a wide block, with a blank line between them), the list of steps, the key line, and `frame`, which puts the header, steps, page and keys in a block of two thirds of the console each way (from 104 x 36 to 150 x 46 cells) and centres it. Corners are straight and only symbols the Linux console font has are used (box lines, bullets, blocks, `>` and `[x]`), because the console has no rounded corners, check marks, arrows or ellipsis. A page only returns its lead text and panels. The block fits an 80 x 25 console.

`QUARKOS_DUMP=1 go test ./internal/ui -run TestWholeFlow -v` prints every screen of the flow, and `QUARKOS_SIZE=80x25` picks another console size.

## The install, step by step

1. **Check the machine.** Root, UEFI, the tools exist, at least 2 GiB of memory, Secure Boot state (a warning when it is off), and that the disk is a real, unused, big enough disk that is not the medium. The TPM ways also need a TPM 2.0 and Secure Boot on.
2. **Verify the image.** Every blob of the OCI directory on the medium is hashed and compared with its file name.
3. **Partition.** `sfdisk` writes a GPT: an EFI partition of 512 MiB, `/boot` of 1 GiB, the LUKS partition, and a scratch partition of 12 GiB at the end.
4. **Encrypt.** `cryptsetup luksFormat --type luks2 --pbkdf argon2id`, with the passphrase on stdin. With a recovery key, a generated second key (from a key file in `/run`). For the TPM ways, `systemd-cryptenroll --tpm2-device=auto --tpm2-pcrs=7`, with the passphrase on stdin and the PIN in the `NEWPIN` environment variable, so neither is on a command line. Then the volume is opened.
5. **File systems.** vfat for the EFI partition, ext4 for `/boot`, btrfs for the root, mounted under `/run/quarkos-install/target` with `compress=zstd:1,noatime`.
6. **Unpack the image.** The scratch partition gets an ext4 file system, mounted at `/var/lib/containers`, and `skopeo copy` puts the image from the OCI directory into container storage there.
7. **Install.** `podman run` starts the quarkos image and runs `bootc install to-filesystem` inside it, with the kernel arguments `rd.luks.uuid` and `vconsole.keymap`, and for the TPM ways `rd.luks.options=<uuid>=tpm2-device=auto`. The payload is read from the OCI directory, mounted into the container.
8. **Set up this machine.** Writes the host name, time zone, keyboard (`/etc/vconsole.conf` and `/etc/quarkos/keyboard.conf`), DNS and time-server files and the NetworkManager profile. Creates the account (uid 1000, in `wheel`, shell zsh), locks root, copies `/etc/skel` into the home folder, installs the optional software that was chosen (see below), and gives everything it wrote its SELinux label with `setfiles` and the image's own file contexts.
9. **Finish.** Syncs, unmounts the scratch partition, wipes and deletes it, grows the encrypted volume and btrfs into its space, unmounts everything and closes the volume.

If a step fails, the engine unmounts and closes what it opened, so the machine is left as clean as it can be, and the interface offers to try again.

### Optional software

The questions are in `internal/ui` (the `softwarePage`: a list with check boxes, then a second list with the Brave extensions of all the password managers, whatever was ticked in the first) and the answers in `internal/answers`. The recipes are listed once, in the table `answers.Recipes` (name, title, one line, and whether the recipe has an extension); the page, the checks and the engine all read it. `TestRecipeTableMatchesTheRecipeFiles` compares the table with `system_files/usr/share/quarkos/recipes/*.toml`: the same names, the same `title`, and an extension flag exactly where a recipe file has an `[extension]` table. A new recipe therefore needs a line in the table.

The engine's step (`internal/engine/recipes.go`) is part of "Set up this machine", after the account and before the relabel, so that the labels also cover what the recipes wrote. It does nothing when neither a recipe nor an extension was chosen. Otherwise:

1. When a program was chosen, a short HTTPS request (`curl -fsS --max-time 10 -o /dev/null https://proton.me`) from the live system. If it fails, no program is tried. The extensions need no network and are set anyway.
2. The deployment is made ready as a chroot: `/proc`, `/sys` and `/dev` are bind-mounted (recursively, as slaves), the stateroot's `var` directory is bind-mounted as `/var` (where the recipes keep what they install, and where it has to stay), a memory file system is mounted on `/tmp`, and the live system's `/etc/resolv.conf` replaces the deployment's for the time being (the link of the image is put back afterwards).
3. For each chosen extension `chroot <deployment> /usr/bin/quarkos recipes extension NAME on`, then for each chosen recipe `... recipes install NAME`, both in the order of the table and with `QUARKOS_RECIPES_NO_SYSTEMCTL=1`, so the tool writes files and does not touch systemd inside a chroot. The units are made at the first boot by the generator of the image.
4. Everything is undone, in reverse order, also when a step fails or the installation is cancelled.

This step **never fails the installation**. The system is complete without the software, and a download can fail for reasons the installer cannot fix, so a missing network or a failing recipe is logged and put in `Result.SoftwareFailed` (an extension that could not be set in `Result.ExtensionsFailed`). The last page and, for an unattended install, a `warning:` line say `X could not be installed (no network?). Install it later: quarkos recipes install NAME`, or for an extension how to turn it on later. The live environment carries `curl` for the check. A dry run prints every command and does not create or mount anything.

### Why it works this way

- **`bootc` runs inside the image it installs.** It reads its own root for kernel arguments, boot loader files and the ostree configuration, so on the live system it cannot run from the host.
- **The scratch partition holds the unpacked image.** The image does not fit in memory, and the layers are mostly compressed already. The store is mounted at `/var/lib/containers` before anything uses podman, so podman inside and outside the image agree on the path. `skopeo` gets `--tmpdir` there, because its default temporary folder is memory.
- **The payload is read from the OCI directory.** Importing from container storage exports every layer to a temporary file first, which takes more space than the scratch partition has and much longer.
- **The live system loads the SELinux policy in permissive mode.** `bootc` needs real process contexts to label the new system, and an enforcing policy against an unlabelled live root denies everything. `enforcing=0` is on the kernel command line too, and `BOOTC_SETENFORCE0_FALLBACK=1` tells `bootc` to carry on when it cannot enter its own SELinux type.
- **`bootc` runs with `--skip-finalize`.** By default it ends by mounting the new system read-only, and the installer still has to write the account and the settings.
- **The installer hashes the password itself.** `chpasswd --root` would run the PAM stack of a system that has not booted. The installer makes a SHA-512 crypt hash with `openssl passwd -6` (200,000 rounds, the password on stdin) and writes the shadow entry. The installed system's `passwd` uses yescrypt afterwards.
- **`setfiles` is given the image's binary policy** (`-c`), because the policy loaded in the live kernel does not know the types the image adds.
- **`cryptsetup resize` needs the key again**, so the passphrase goes on stdin once more before the volume and btrfs grow to the whole disk.
- **Only machine-specific kernel arguments come from the installer.** Everything else is in the image, so systems installed earlier get it too ([How changes reach installed systems](/build/updates/)).
- **The login screen follows the keyboard choice.** greetd starts the greeter with a clean environment, so `quarkos-greeter-session`, the command greetd runs, sources `/etc/quarkos/keyboard.conf` before it starts cage.
- **After a restart or power off is queued, the installer waits.** `systemctl poweroff` returns at once, and the last page offers no way to a shell.

## The live environment and the ISO

The medium holds three things: a small Fedora root, the quarkos image unpacked as an OCI directory, and Fedora's signed shim and GRUB.

The root is built from `installer/live/Containerfile`: the kernel, NetworkManager with Wi-Fi and wired firmware, the disk tools (`cryptsetup`, `btrfs-progs`, `e2fsprogs`, `dosfstools`, `efibootmgr`, `mokutil`), `podman` and `skopeo`, the SELinux tools and `libpwquality` with its dictionary. `installer/build-iso.sh` assembles the ISO:

1. builds `quarkos-install` with Go and puts it in the root;
2. exports the root and packs it into a zstd squashfs, which the dracut `dmsquash-live` module mounts with an overlay in memory;
3. copies shim, GRUB and the kernel of the live root, and writes a GRUB menu with two entries, the normal one and one with `nomodeset`. The menu is the neutral boot menu of the installed system: its files are copied next to `grub.cfg` in the EFI image, and the wordmark is drawn from its SVG with `rsvg-convert` (in the tools image). `grub.cfg` points at the theme with `($root)`, the partition GRUB started from, because under Secure Boot neither `$prefix` nor `$cmdpath` names it;
4. unpacks the image archive (or takes an OCI folder, which is what the pipeline gives it) into `quarkos-oci/` on the medium;
5. makes an EFI image and writes the ISO with `xorriso`. The ISO is also a GPT disk, so `dd` to a stick works.

The kernel command line carries the quarkos console palette, `enforcing=0`, `consoleblank=0`, and what keeps the screen clean between GRUB and the welcome page: `rd.overlay`, `systemd.show_status=false`, and the resolver and time services masked in the live root. Console 1 runs the installer, and when it ends it leaves a shell. Console 2 is a root shell for looking around. The medium holds no secrets, so it has no password.

## Publishing the installer

On a release, the `iso` stage of the pipeline (`ci/stages/iso.sh`) runs after the release stage:

1. it checks the signature of the released image against the key in the repository, and copies the image to an OCI folder with `skopeo`;
2. it builds `quarkos-install` and runs `installer/build-iso.sh` with that folder as the payload (`INSTALLER_BIN`, `ISO_VERSION` and `PAYLOAD_MOVE=1` tell the script that the program is built and the payload is moved, not copied, to save disk). Two more variables exist only for the [virtual machine test](/build/testing/#the-installer-in-the-pipeline) and a release never sets them: `ISO_EXTRA_CMDLINE` (more kernel arguments for the live system) and `LIVE_EXTRA_FILES` (a folder copied over the live root);
3. it makes an image `FROM scratch` that holds `/quarkos-installer.iso`, its checksum and `/flash.sh`, and pushes it as `ghcr.io/htcosta/quarkos-installer:candidate-<version>`. The layer is the ISO as it is, stored uncompressed: a registry layer can be up to 10 GB and the ISO is about 2.7 GB;
4. it signs that image with the release key, verifies the signature, and only then sets the tags `<version>` and `stable`;
5. the release page gets the checksum of the ISO and the commands that get the ISO and write it to a stick ([Install](/start/install/)).

The stage runs in the pipeline's privileged Wolfi container with `podman` and `buildah` in it, with the scratch space on the volume and chroot isolation, the same way the image build runs. The live environment and the tools that make the ISO (`installer/live/Containerfile` and `Containerfile.tools`) are Fedora images that `podman` builds inside it. For a local ISO, `installer/build-iso.sh` uses `sudo podman` and builds the program with Go itself.

`installer/flash.sh` is the other end: it takes the ISO out of an installer image, checks the checksum, and writes it to a stick only when the device is a whole disk that is not mounted, not the running system and big enough, after you type its name.

## Tests

```bash
mise run installer-test     # gofmt, vet, unit tests
mise run installer-demo     # the interface with fake disks and a simulated install
mise run installer-iso -- <image archive>
```

The unit tests are listed in [Testing](/build/testing/). The whole install is tested by booting the ISO in a virtual machine under Secure Boot firmware, with the keyboard driven through QEMU. The ISO is attached as a USB stick on an xHCI controller in five of the six cases, so the firmware boots the GPT that the ISO carries, as it does from a stick written with `dd`, and as a CD in the sixth, which boots through the boot record.
