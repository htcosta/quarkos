---
title: "First steps"
description: "What to do on a freshly installed quarkos: tools, theme, home folder, checks."
sidebar:
  order: 30
---

## Log in and open a terminal

Log in at the greeter. `Super+Space` opens kitty with zsh and the starship prompt. `Super+Return` opens the browser (there is no program launcher: start programs from the terminal). The gear at the right end of the bar opens [quarkos-control](/guide/using/control/). kitty keeps its tabs at the bottom of the window. The full list is in [Key bindings](/guide/using/keys/).

## Install your tools

The tool list lives in `~/.config/mise/config.toml`, copied from `/etc/skel` when your account was made. The first install is one command, and it installs exactly what the lock file next to it holds:

```bash
mise install
```

The list is short on purpose: `kubectl`, `sofka`, `fnox`, `talosctl` and `openbao`. Language runtimes, linters and language servers go in the `mise.toml` of the project that needs them. Nothing installs by surprise: auto-install is off. How the lock works, and how to add or update a tool, is on [mise tools and provenance](/guide/security/developer-tools/).

## Check the hardening

```bash
quarkos-audit
```

The audit is read only. It checks, one line each, that the settings the image promises are really in effect on this machine (kernel arguments, sysctls, units, firewall, DNS, SELinux and more) and ends with a count of OK and FAIL.

## Switch between dark and light

`Super+Shift+t` flips the theme: the terminal, editor, file chooser, bar, notifications and wallpaper follow. `quarkos-wallpaper list` shows the wallpapers and `quarkos-wallpaper set NAME` chooses one for the desktop, the lock screen and the login screen. `quarkos-theme-switch --update-themes` copies updated theme files from
the image to your home when the image has changed them, see [Commands](/guide/using/commands/).

## Check the state of the system

Every new interactive shell prints a short status box: disk, the size of your trash (`rm` moves things to `~/.trash`, see [The trash](/guide/using/trash/)), whether a newer OS image is available, packages, mise tools and the result of the vulnerability scan. It is collected by a timer, never on shell start. How updates work is on [Updates](/guide/using/updates/); what happens at boot and login is on [Boot and login](/guide/using/boot-and-login/).

## Set up devices

- **The whole machine (network, firewall, traffic, power, security, logs, updates, backup and more):** `Super+n` opens [`quarkos-control`](/guide/using/control/) (`qctl`), one terminal interface for all of them.
- **There is no fingerprint login**, on purpose: the password and the YubiKey are the ways in. See the [hardware policy](/guide/hardware/).
- **A USB device that does not work** may have been blocked by USBGuard: a notification tells you the command to allow it, see [USBGuard](/guide/security/usbguard/) and [Troubleshooting](/guide/using/troubleshooting/).
