---
title: "First steps"
description: "What to do on a freshly installed quarkos: open a terminal, install your tools, check the hardening, set the look."
---

## Log in and open a terminal

Log in at the greeter. `Super+Space` opens kitty with zsh and the starship prompt. `Super+Return` opens the browser. There is no program launcher: you start programs from the terminal. The gear at the right end of the bar, or `Super+n`, opens [quarkos-control](/use/control/). The full list of keys is in [Key bindings](/use/keys/).

## Point the system at its updates

A system made by the installer follows a local name that exists nowhere. Point it at the registry once:

```bash
run0 bootc switch ghcr.io/htcosta/quarkos-tst:stable
```

From then on the system stages new images by itself, see [Updates](/use/updates/).

## Install your tools

The tool list is `~/.config/mise/config.toml`, copied from `/etc/skel` when your account was made. It holds kubectl, sofka, fnox, talosctl and openbao. One command installs exactly what the lock file next to it holds:

```bash
mise install
```

Nothing installs by surprise: auto-install is off. Language runtimes, linters and language servers go in the `mise.toml` of the project that needs them. How the lock works and how to add or update a tool is on [mise tools and provenance](/security/developer-tools/).

## Log in to the VPN

NetBird and Twingate are installed and their services run, idle until you log in:

```bash
netbird up
twingate setup
```

The bar shows `NB` and `TG` while a client is installed, and `quarkos-vpn status` says in words what each shows. The 1Password CLI is `op`.

## Check the hardening

```bash
quarkos-audit
```

The audit is read only. It checks, one line each, that the settings the image promises are in effect on this machine (kernel arguments, sysctls, units, firewall, DNS, SELinux and more) and ends with a count of OK and FAIL.

## Choose the look

`Super+Shift+t` flips between dark and light: the terminal, editor, file chooser, bar, notifications and wallpaper follow, and Brave after you type the administrator password. `quarkos-wallpaper list` shows the wallpapers and `quarkos-wallpaper set NAME` chooses one for the desktop, the lock screen and the login screen. See [Look](/use/look/).

## Read the status box

Every new interactive shell prints a short status box: disk, the size of your trash (`rm` moves things to `~/.trash`, see [Files](/use/files/)), whether a newer image is available, changes in `/etc`, packages, mise tools and the result of the vulnerability and secrets scans. A timer collects it, never the shell start. See [Updates](/use/updates/).

## Devices

- **Network, Bluetooth, sound, displays, power, firewall, backup and more:** [quarkos-control](/use/control/).
- **A USB device that does not work** may have been blocked by USBGuard: a notification names the command to allow it, see [USBGuard](/security/usbguard/) and [Troubleshooting](/use/troubleshooting/).
- **There is no fingerprint login.** You log in with your password. The image carries the YubiKey tools (`pcscd`, `ykman`, `pam_u2f`) for hardware security keys; no PAM configuration uses them by default.
