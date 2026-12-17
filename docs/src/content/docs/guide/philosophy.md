---
title: "How quarkos decides"
description: "quarkos is opinionated: one tool for each job, chosen for you. The rules it follows, and the table of which tool does what."
sidebar:
  order: 15
---

quarkos is an opinionated operating system. It does not offer you a choice between five terminals, three firewalls and two ways to unlock a disk. It picks one tool for each job, configures it, tests it, and removes the others. You get one good tool instead of ten, and you can learn the system once.

If you want to choose your own tools, quarkos is not for you, and that is a fair answer. If you want a workstation that is the same on every machine, small enough to read, and hard to misconfigure, read on.

## The rules

1. **One tool for each job.** If two programs do the same thing, one of them is not in the image. The table below is the list.
2. **Everything is in the image.** The system, from the kernel to the theme of the terminal, is built into one image, installed as a unit and updated as a unit. There is no package manager at runtime and no step to repeat after an install.
3. **A setting has one place.** The wallpaper is one setting for the desktop, the lock screen and the login screen. The theme is one switch. The disk unlock is one command. If a choice has to be made twice, the system is wrong.
4. **Secure by default, and the default is the only mode.** Disk encryption, Secure Boot, SELinux enforcing, DNS over TLS and a firewall that drops everything not allowed are not options you turn on.
5. **Say what it protects against, and what it does not.** Each hardening page lists the threat, the measure and what stays open. A measure with no stated threat is not kept.
6. **Tested before it is claimed.** A feature is described as working only if it ran in a virtual machine, and the page says what was run. What has not run is marked as not tried.
7. **You can read it.** Every command in `/usr/bin` starts with a comment that says what it does. The generators for the themes, the build and the audit are in the repository.

## One tool for each job

| Job | The tool | What is deliberately not there |
|---|---|---|
| Install | [`quarkos-install`](/guide/install/), a terminal installer | Anaconda, a graphical installer, disk layouts to choose from |
| Update the system | `bootc` (the whole image, rolled back with one command) | the package manager at runtime, Flatpak, toolbox |
| Unlock the disk | [`systemd-cryptsetup`](/guide/security/disk-unlock/): a passphrase, the TPM and a PIN, or the TPM alone | clevis, key files on `/boot`, FIDO2 unlock |
| Start the session | `greetd` with `quarkos-greeter` | GNOME, GDM, display managers of any other kind |
| Desktop | `sway` | any other compositor or desktop environment |
| Lock the screen | `gtklock`, started by `quarkos-lock` | a second locker |
| Bar and notifications | `waybar` and `mako` | other bars and notification daemons |
| Start a program | the terminal, and Super+Return for the browser | a program launcher |
| Terminal | `kitty` | Alacritty, GNOME Terminal, tmux |
| Shell | `zsh` with `starship`, `atuin` and `fzf` | bash dot files in a new account |
| Editor | `helix` | vim, Neovim, nano |
| Files | `yazi` | a graphical file manager |
| Delete a file | `trash-it` (`rm` is an alias for it in zsh) | a trash that only a desktop environment can see |
| Browser | Brave Origin, confined by [SELinux](/guide/security/selinux/) | a second browser |
| Look | [`quarkos-theme-switch`](/guide/using/theme-switching/): one switch, dark or light, for everything | per-program themes |
| Wallpaper | [`quarkos-wallpaper`](/guide/using/wallpaper/): one wallpaper for the desktop, the lock screen and the login | a different picture on each screen |
| Network | NetworkManager | other network managers |
| Firewall | `nftables` | firewalld, iptables |
| Names | `systemd-resolved`, DNS over TLS (`quarkos-dns` to change the mode) | plain unencrypted DNS as the default |
| Time | `chrony` with NTS | unauthenticated time |
| VPN | [`quarkos-recipes`](/guide/using/recipes/), which installs NetBird, Twingate, Tailscale and the password manager CLIs outside the image | clients baked into the image |
| USB | USBGuard: a new device is blocked until you allow it | trusting every device that is plugged in, automounting |
| Access control | SELinux, enforcing | AppArmor, permissive mode |
| Escalate | `run0` (polkit); in zsh `sudo` is an alias for it | `sudo`, `su`, `pkexec` and the other setuid helpers |
| Containers | `podman` | a second container engine |
| Developer tools | [`mise`](/guide/security/developer-tools/), per user, from a lock file that records where each tool came from | tools installed into the system |
| Screenshots | `quarkos-screenshot` (grim and slurp) | a screenshot application |
| Clipboard | the last thing you copied, nothing else | a clipboard history that records passwords |
| Settings and monitoring | [`quarkos-control`](/guide/using/control/) (`qctl`), one terminal interface | a settings application for each subsystem |
| Check the hardening | `quarkos-audit`, run in the image build and on your machine | a checklist you follow by hand |
| Notice a change in `/etc` | [`quarkos-etc-drift`](/guide/security/etc-drift/), against the install-time baseline | a separate intrusion-detection database |

## What you give up

- **Choice.** You cannot swap the terminal for another one and have the rest follow. If you do, the theme, the audit and the docs no longer describe your machine.
- **Programs outside the list.** Not in the table means not in the image. Developer tools come through mise, and VPN clients and password manager CLIs through `quarkos-recipes`. Anything else is a request to change the image.
- **Speed of change.** A change goes through the build, the audit and a virtual machine before it ships, so new things arrive slowly.

## Who it is for

quarkos is for people who want a workstation that is the same on every machine, small enough to read, and hard to misconfigure, and who are happy to let the choices be made for them. It targets laptops and desktops with UEFI, ideally with Secure Boot and a TPM 2.0; [Hardware](/guide/hardware/) says what is supported and what is not. Other x86-64 machines work to the extent that Fedora's kernel supports them.

It is pre-release software tested in a virtual machine and on one older laptop. The things that only real hardware can show are tracked in the [hardware checklist](/admin/hardening/deferred/), and the decisions behind each choice in the [hardening records](/admin/hardening/inventory/).
