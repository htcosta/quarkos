---
title: "Commands"
description: "Reference for the quarkos-* commands that ship in the image."
sidebar:
  order: 20
---

These are the commands quarkos adds to Fedora's own. Each is the one tool for its job (see [How quarkos decides](/guide/philosophy/)); for everything else the standard tools are there. Everything here is a script or program in `/usr/bin`, written to be read: each one starts with a comment that says what it does.

| Command | What it does |
|---|---|
| [`quarkos-control`](/guide/using/control/) `[section]` (short: `qctl`) | terminal interface for the whole machine: network, firewall, traffic, power, security, logs, updates, backup and more. `quarkos-control backup run JOB` runs a backup job (the timer runs the same). `quarkos-control apply` puts back the power profile and sound devices it remembers (run at login). `quarkos-control dump <area>` prints what the backend sees, for debugging. |
| [`quarkos-theme-switch`](/guide/using/theme-switching/) | toggles dark and light for GTK, kitty, Helix, btop, Atuin, Yazi, the bar, notifications and wallpaper, and asks for the administrator password to switch Brave's theme (`--brave` repeats just that step). `--init` makes the per-user parts match the current scheme (run at login). `--update-themes [--dry-run]` copies the theme files of the image from `/etc/skel` over your copies. |
| `quarkos-screenshot area\|screen\|window` | saves a PNG to `~/downloads/screenshots`, copies it to the clipboard and notifies: `area` lets you drag a rectangle (Print), `screen` is the whole screen (Shift+Print), `window` is the focused window (Super+Print). |
| `quarkos-home [status\|apply]` | brings an **existing** home folder to the quarkos layout, see [Home folder layout](/guide/using/home-layout/). A new account already has it. |
| `quarkos-mise lock [--bump]`, `audit [DIR]`, `policy` | the gate between your mise tool list and its lock file, see [mise tools and provenance](/guide/security/developer-tools/). |
| `quarkos-dns [strict\|opportunistic\|off]` | shows or changes how names are resolved: DNS over TLS (default), TLS when possible, or the network's own DNS (for a captive portal). Changes need `run0`. |
| `quarkos-audit [--static]` | read-only check that the hardening is in effect. Runs inside the image build too (`--static`), and on the running system. |
| `quarkos-motd` | the status box of a new shell (see [Updates](/guide/using/updates/)), fed by `quarkos-motd-gather` (a user timer) and `quarkos-os-status` (a root timer that asks bootc whether a newer image exists). |
| `quarkos-etc-drift [status\|accept]` | the files of `/etc` that changed since the install, and the ones in places that matter; `run0 quarkos-etc-drift accept` takes the present state as the new baseline. See [Changes in /etc](/guide/security/etc-drift/). |
| `quarkos-tpm` | how the disk unlocks and how to change it: `quarkos-tpm status`, `enroll [--pin]`, `remove` (administrator password). See [Disk unlock](/guide/security/disk-unlock/). |
| `quarkos-wallpaper` | the one wallpaper of the desktop, the lock screen and the login screen: `quarkos-wallpaper list`, `current`, `set NAME` (administrator password: it is one setting for the machine). Two links in `/etc/quarkos/background` (dark and light) are all that sway, gtklock and the greeter read. |
| `trash-it` | what `rm` is in zsh: moves to `~/.trash` (`/root/.trash` for root) instead of deleting. `--list`, `--restore NAME`, `--purge NAME`, `--empty`, `--size`. `\rm` is the real one. See [The trash](/guide/using/trash/). |
| `quarkos-lock` | locks the screen: gtklock with one square card (user name, password field, time and date) over the wallpaper, in the colours of the current theme (Super+Ctrl+l, `quarkos-idle`, before suspend). |
| `quarkos-idle` | the session's idle handling: lock after 5 minutes and before suspend, display off after 10 minutes on real hardware. |
| `quarkos-sway-scale` | picks a starting scale for the panel at login from its pixel width. |
| `quarkos-setup` | machine-state fixes an image cannot carry, safe to repeat; runs at every boot. |
| [`quarkos-recipes`](/guide/using/recipes/) `list\|install\|verify\|update\|rollback\|auto\|remove\|status` | installs, checks (`verify`), updates and removes software outside the image from recipes: the VPN clients (NetBird, Twingate, Tailscale) and the password manager CLIs (1Password `op`, Bitwarden `bw`); feeds the bar's VPN entries. |

## Administration without sudo

`sudo`, `su`, `pkexec`, `chsh` and `chfn` are removed. Use `run0`, which asks for your password in the terminal. In zsh, `sudo` is an alias for `run0`.

```bash
run0 quarkos-dns off        # captive portal: use the network's DNS for a while
run0 bootc upgrade          # fetch the next OS image
```

## USB devices

[USBGuard](/guide/security/usbguard/) blocks a device that is neither storage nor present at the first start. A notification names the command:

```bash
usbguard list-devices -b          # what is blocked
usbguard allow-device 12          # allow once
usbguard allow-device 12 -p       # allow and remember
```
