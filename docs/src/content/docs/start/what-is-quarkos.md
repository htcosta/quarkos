---
title: "What is quarkos"
description: "A hardened sway workstation on Fedora bootc: one tool for each job, the whole system built as one image."
---

quarkos is a personal workstation operating system. It is a **bootc image**: the whole system, from the kernel to the theme of the terminal, is built from one repository into one container image, installed onto the disk and updated as a unit. There is no package manager on the running system and nothing to repeat by hand after an install.

It starts from `quay.io/fedora/fedora-bootc:45`, removes what a workstation does not need and adds a small sway desktop, a browser, a terminal and the hardware support a laptop or desktop requires. It is a rolling release: a version is `YYYYMMDD.N`, and machines follow the tag `stable`.

## Who it is for

quarkos is built for one person's workstation, a personal build with the choices already made. It does not offer five terminals, three firewalls or two ways to unlock a disk. It picks one tool for each job, configures it and removes the others, so the system is the same on every machine, small enough to read and hard to misconfigure.

If you want to choose your own tools, quarkos is the wrong base. That is a fair answer.

## What you get

- **A tiling desktop without a desktop environment.** [sway](https://swaywm.org) with waybar, mako and a lock screen, started through a login screen of its own. Wayland only, no Xwayland. See [Key bindings](/use/keys/).
- **One look.** One palette, carried through the login, the desktop, the terminal, the editor and this site, in a dark and a light variant with one switch, and a theme is a small file you can write yourself. See [Look](/use/look/) and [Your own theme](/use/your-own-theme/).
- **A hardened base.** An encrypted btrfs disk (LUKS2) that unlocks with a passphrase, the TPM, or the TPM and a PIN; Secure Boot; kernel arguments and sysctls; a module blacklist; no setuid helpers; an nftables firewall; DNS over TLS; authenticated time (NTS); USBGuard; SELinux enforcing with policy modules of its own; and Brave confined in its own SELinux domain. See [Security](/security/overview/).
- **A control center in the terminal.** `quarkos-control` (Super+n) drives Wi-Fi, Bluetooth, network, VPN clients, firewall, traffic, sound, displays, power, SELinux, logs, updates and backups. See [quarkos-control](/use/control/).
- **Command-line tools included.** From Fedora: atuin, bat, btop, eza, fd, fzf, helix, lazygit, ripgrep. From their developers, verified at build time: grype, betterleaks, age, starship, restic. See [Programs](/use/programs/).
- **VPN and passwords, if you want them.** Not in the image: the VPN clients NetBird, Twingate and Tailscale (each with an entry in the bar) the 1Password app and the 1Password, Bitwarden and Proton Pass command lines and browser extensions, and the Proton Drive command line, are installed on the machine by `quarkos recipes`, from the developer and checked, and updated without an image build. The installer offers them. See [Recipes](/use/recipes/).
- **Developer tools per user.** Languages and project tools come from [mise](/security/developer-tools/), installed from a lock file that records where each tool came from. The starting set is kubectl, sofka, fnox and yq.
- **Its own installer.** `quarkos-install` runs from a live ISO: UEFI, encrypted btrfs, one account. See [Install](/start/install/).
- **Updates as a unit.** `bootc` stages the next image next to the running one. The machine never reboots by itself, and the previous image stays as the rollback. See [Updates](/use/updates/).

## The principles

1. **One tool for each job.** If two programs do the same thing, one of them is not in the image. The table below is the list.
2. **Everything is in the image.** The system is built into one image, installed as a unit and updated as a unit.
3. **A setting has one place.** The wallpaper is one setting for the desktop, the lock screen and the login screen. The theme is one command, and dark or light is one key. The disk unlock is one command.
4. **Secure by default, and the default is the only mode.** Disk encryption, SELinux enforcing, DNS over TLS and a firewall that drops what is not allowed are not options you turn on.
5. **Every measure names its threat.** Each security page lists the threat, the measure and what stays open. A measure with no stated threat is not kept.
6. **You can read it.** Every command in `/usr/bin` starts with a comment that says what it does. The generators for the themes, the build and the audit are in the repository.

## One tool for each job

| Job | The tool | What is deliberately not there |
|---|---|---|
| Install | [`quarkos-install`](/start/install/), a terminal installer | Anaconda, a graphical installer, disk layouts to choose from |
| Update the system | `bootc`: the whole image, rolled back with one command | a package manager at runtime, Flatpak, toolbox |
| Unlock the disk | [`systemd-cryptsetup`](/security/disk-unlock/): a passphrase, the TPM and a PIN, or the TPM alone | clevis, key files on `/boot`, FIDO2 unlock |
| Start the session | `greetd` with `quarkos-greeter` | GNOME, GDM, any other display manager |
| Desktop | `sway` | any other compositor or desktop environment |
| Lock the screen | `quarkos-lock`, started by `quarkos lock` | a second locker |
| Bar and notifications | `waybar` and `mako` | other bars and notification daemons |
| Start a program | the terminal, and Super+Return for the browser | a program launcher |
| Terminal | `alacritty`; sway tiles, stacks and tabs the windows | GNOME Terminal, tmux |
| Shell | `zsh` with `starship`, `atuin` and `fzf` | bash dot files in a new account |
| Editor | `helix` | vim, Neovim, nano |
| Delete a file | `trash-it` (`rm` is an alias for it in zsh) | a trash that only a desktop environment can see |
| Browser | Brave Origin, confined by [SELinux](/security/selinux/) | a second browser |
| Look | [`quarkos theme`](/use/look/): one theme, in a dark and a light variant, for everything | per-program themes |
| Wallpaper | [`quarkos theme wallpaper`](/use/look/): one wallpaper for desktop, lock and login, drawn in the colours of the theme | a different picture on each screen |
| Network | NetworkManager, with iwd for Wi-Fi | other network managers |
| Firewall | `nftables` | firewalld, iptables |
| Names | `systemd-resolved` with DNS over TLS (`quarkos system dns` changes the mode) | plain unencrypted DNS |
| Time | `chrony` with NTS | unauthenticated time |
| VPN and password manager command lines | [`quarkos recipes`](/use/recipes/): NetBird, Twingate, Tailscale, the 1Password app, and the 1Password, Bitwarden and Proton Pass command lines and browser extensions, the Proton Drive command line, chosen by you, from the developer | the same software baked into the image, or taken through a third-party plugin |
| USB | USBGuard: a new device is blocked until you allow it | trusting every plugged-in device, automounting |
| Access control | SELinux, enforcing | AppArmor, permissive mode |
| Administration | `run0` (polkit); in zsh `sudo` is an alias for it | `sudo`, `su`, `pkexec` and the other setuid helpers |
| Containers and VMs | `podman`; QEMU/KVM without libvirt | a second container engine |
| Developer tools | [`mise`](/security/developer-tools/), per user, from a lock file | tools installed into the system |
| Backup | `restic` to S3, driven from `quarkos-control` | a backup application |
| Screenshots | `quarkos screenshot` (grim and slurp) | a screenshot application |
| Clipboard | the last thing you copied, nothing else | a clipboard history that records passwords |
| Settings and monitoring | [`quarkos-control`](/use/control/) (`qctl`) | a settings application for each subsystem |
| Check the hardening | `quarkos check audit`, run in the image build and on your machine | a checklist you follow by hand |
| Notice a change in `/etc` | [`quarkos check etc`](/security/etc-drift/), against the install-time baseline | a separate intrusion-detection database |

## What is left out

No sudo, no tmux, no Flatpak, no toolbox, no GNOME, no Xwayland, no program launcher, no man pages, no package manager on the running system. No mobile broadband stack (ModemManager and its libraries), no fingerprint stack, no LVM or software RAID, no Vulkan drivers and no proprietary NVIDIA driver. The reasons are on the pages of the sections they belong to.

## What you give up

- **Choice.** Swapping the terminal for another one does not make the theme, the audit and the documentation follow. They describe the image as built.
- **Programs outside the list.** Not in the table means not in the image. Developer tools come through mise. Anything else is a change to the image, see [Building](/build/building/).
- **Speed of change.** A change goes through the build, the audit and a test before it is released.

## Where to go next

| You want | Go to |
|---|---|
| To install it | [Install](/start/install/), then [First steps](/start/first-steps/) |
| To use it day to day | [Key bindings](/use/keys/), [Commands](/use/commands/), [quarkos-control](/use/control/) |
| To know what protects you | [Security overview](/security/overview/) |
| To build, test or change the image | [Building](/build/building/) |
| To see why something is the way it is | [Decisions](/decisions/) |
