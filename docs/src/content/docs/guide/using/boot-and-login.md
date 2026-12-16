---
title: "Boot and login"
description: "What happens from power on to a sway session: the disk passphrase, the greeter, the session, and the services that run at boot."
sidebar:
  order: 5
---

quarkos boots one way and has no choices in it: signed shim and GRUB, the disk unlock, `greetd` with a login screen of its own, then sway. There is no display manager to pick and no boot menu to read.

## From power on to the passphrase

1. **Firmware and GRUB** start the kernel with the arguments from `/usr/lib/bootc/kargs.d/` (the quiet-boot ones and the [hardening](/guide/security/overview/) ones). Fedora's shim and kernel are signed, so Secure Boot works.
2. **The initramfs** unlocks the disk. It is rebuilt at image build time with Plymouth and the TPM libraries and token plugin added, and `clevis`, `lvm`, `mdraid` and `dmraid` left out: the disk is unlocked by the passphrase, by the TPM with a PIN, or by the TPM alone (see [Disk unlock](/guide/security/disk-unlock/)), and never over the network.
3. **Plymouth** draws the boot splash and the unlock screen: a script theme (`quarkos.script`) with quarkos graphics, a box in the style of the login screen with a line under it that says "TPM PIN" or "Disk passphrase", drawn on the firmware framebuffer through simpledrm first (so something is on the screen at once) and then on the real display once the graphics driver loads after the unlock. No graphics driver is in the initramfs (it is built once for every machine), so before the unlock the screen has the mode the firmware picked: native on most UEFI laptops, a low mode on some old ones such as the ThinkPad X220.
   If Plymouth cannot draw, the text console takes over in the quarkos colours and a large font, and the passphrase prompt still works.
4. **The root filesystem** is the bootc deployment: a read-only composefs, with `/etc` and `/var` writable and kept across updates.

## The keyboard layout

The installer asks for the layout once and applies it in all three places where you type: the **passphrase prompt** (the kernel argument `vconsole.keymap=<layout>`, which the initramfs honours because it carries all console keymaps),
the **greeter** and the **sway session** (`/etc/quarkos/keyboard.conf` holds `XKB_DEFAULT_LAYOUT`, `XKB_DEFAULT_VARIANT` and `XKB_DEFAULT_OPTIONS`; `quarkos-greeter-session` (which starts the greeter) and `quarkos-sway-session` read it, and cage and sway
take them through libxkbcommon). `/etc/vconsole.conf` carries the console layout for the text consoles. To change it later: edit `/etc/quarkos/keyboard.conf` and `/etc/vconsole.conf`, and change the kernel argument
with `run0 rpm-ostree kargs --replace=vconsole.keymap=<layout>` (the passphrase prompt only follows the kernel argument). The command stages a new deployment (`Staging deployment...done`, "Changes queued for next boot") and takes effect at the next boot. It was verified on an installer-made system: `--replace=vconsole.keymap=us` changed the argument, and `--append`, `--append-if-missing` and `--delete-if-present` all work. `--append` does not remove duplicates (use `--append-if-missing`), and `rpm-ostree kargs` without options lists only the arguments of the booted deployment, not the staged ones.

## The greeter

greetd starts on the first virtual terminal as the unprivileged `greetd` user and runs `quarkos-greeter` inside **cage**, a Wayland compositor that shows one program and nothing else.
The greeter is a small GTK program: a square card with the wordmark, a user name field, a password field, a line kept free for the message, and the time and the date. It is always dark, on the wallpaper chosen with [`quarkos-wallpaper`](/guide/using/wallpaper/). It talks to greetd over its socket and, when the login succeeds, asks greetd to start `quarkos-sway-session`.

- It remembers no user name by default. `remember_user = true` in `/etc/greetd/greeter.conf` fills in the last name (kept in `/var/lib/greetd/last-user`) and puts the cursor in the password field.
- It is styled by `/etc/greetd/greeter.css` and scales with the panel width, because cage does not scale its clients.
- Account lockout applies here too: after 10 wrong passwords within 15 minutes the account is locked for 15 minutes (`faillock --user <name>` shows the state).

## The session

`quarkos-sway-session` is a short script. It clears the screen so nothing from the greeter or from startup shows between the two compositors, and sends everything that follows to the journal (`journalctl -t quarkos-session`). Then it:

1. exports the Wayland environment (`XDG_SESSION_TYPE=wayland`, `MOZ_ENABLE_WAYLAND`, `QT_QPA_PLATFORM`, `ELECTRON_OZONE_PLATFORM_HINT` and so on);
2. makes sure `~/.config/sway/config.d/` has a file (sway counts an include glob with no match as a config error and shows a red bar);
3. runs `quarkos-theme-switch --init`, which points the per-user theme links at the dark or light variant that matches the current colour scheme;
4. starts sway with `/etc/sway/config`.

sway then starts the `sway-session.target` user target, which brings up the desktop portals (file chooser, screen sharing), then waybar, mako, `quarkos-sway-scale` (the starting scale for the panel) and `quarkos-idle`. A few seconds later `quarkos-control apply` puts back the power profile and sound devices you chose.
A `~/.config/sway/config` of your own replaces the system configuration entirely; the local-overrides folder adds to it.

## Services that run at boot

| Unit | What it does |
|---|---|
| `quarkos-setup.service` | machine-state fixes that an image cannot carry; safe to repeat, runs at every boot of an image-based system. It comments out the installer's live `/` line in `/etc/fstab` (the image mounts `/` itself) and, once, deletes old Flatpak data on a machine that came from Silverblue |
| `quarkos-usbguard-init.service` | before the USBGuard daemon, on the first boot only: writes the rules that allow every USB device connected at that moment, see [USBGuard](/guide/security/usbguard/) |
| `nftables.service` | loads the firewall table `inet quarkos` |
| `quarkos-os-status.timer` | 3 minutes after boot and then daily: asks bootc whether a newer image exists, see [Updates](/guide/using/updates/) |
| `chronyd`, `systemd-resolved`, `NetworkManager` | time over NTS, DNS over TLS and the network, see [Network, DNS and time](/guide/security/network/) |

User units: `quarkos-motd.timer` (the status box data, 90 seconds after login and then four times a day; the slow scans inside it, grype and the secrets scan, run at most once in 23 hours) and `quarkos-usbguard-notify.service` (for members of `wheel` only).

## When it goes wrong

- A black screen after the passphrase: switch to another terminal with `Ctrl+Alt+F3` and read `journalctl -b -t quarkos-greeter -t quarkos-session`.
- The previous deployment stays in the boot menu as the rollback entry; `run0 bootc rollback` makes it the default.
- More cases are on [Troubleshooting](/guide/using/troubleshooting/).
