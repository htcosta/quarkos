---
title: "Boot and login"
description: "What happens from power on to a niri session: the disk unlock, the greeter, the session, and the services that run at boot."
---

quarkos boots one way: signed shim and GRUB, the disk unlock, `greetd` with a login screen of its own, then niri. There is no display manager to pick.

## From power on to the passphrase

1. **Firmware and GRUB** show the boot menu: the wordmark above it and the selected entry marked by a 3 px bar at its left, with a gap of 9 px before the text. The boot screens (this menu, the disk unlock and the splash) are neutral: the dark ground, the wordmark and the bar in the text colour, and greys, with no accent. They are the same for every theme and for the light variant, because the unlock and the splash live in the initramfs and cannot follow a change of theme. The theme starts at the login screen ([Look](/use/look/#the-boot-screens-have-no-theme)). The menu is files on `/boot/grub2`: the installer writes them, and `quarkos-grub-theme.service` copies the image's own again at every boot, so an updated image brings its menu along. The font is the one built into GRUB. They start the kernel with the arguments from `/usr/lib/bootc/kargs.d/`: the quiet-boot ones, the [hardening](/security/overview/) ones and the btrfs mount options. Fedora's shim and kernel are signed, so Secure Boot works.
2. **The initramfs** unlocks the disk. It is built with Plymouth and the TPM libraries and token plugin, and without `clevis`, `lvm`, `mdraid` and `dmraid`. The disk is unlocked by the passphrase, by the TPM with a PIN, or by the TPM alone (see [Disk unlock](/security/disk-unlock/)), and never over the network.
3. **Plymouth** draws the boot splash and the unlock screen: a script theme (`quarkos.script`): the wordmark, a hairline with a grey segment sweeping, and, when the disk asks, a question ("TPM PIN" or "Disk passphrase") above a line field with round dots and a caret. Plymouth lives in the initramfs, so it cannot follow a theme: it draws the same neutral screen for every theme, and a theme you choose later starts at the login screen. It draws on the firmware framebuffer through simpledrm first, so something is on the screen at once, and moves to the real display once the graphics driver loads after the unlock. No graphics driver is in the initramfs, so before the unlock the screen has the mode the firmware picked. If Plymouth cannot draw, the text console takes over in the quarkos colours and a large font, and the passphrase prompt still works. The kernel argument `fbcon=nodefer` makes the text console take the screen as soon as there is one. Without it, a quiet boot never writes to the console, its framebuffer keeps the last splash frame, and that picture shows again for a moment at login and logout, when no compositor holds the screen.
4. **The root file system** is the bootc deployment: a read-only composefs, with `/etc` and `/var` writable and kept across updates.

## The keyboard layout

The installer asks for the layout once and applies it in all three places where you type:

| Where | How the layout is set |
|---|---|
| the passphrase prompt | the kernel argument `vconsole.keymap=<layout>` (the initramfs carries all console keymaps) |
| the text consoles | `/etc/vconsole.conf` |
| the greeter and the niri session | `/etc/quarkos/keyboard.conf` with `XKB_DEFAULT_LAYOUT`, `XKB_DEFAULT_VARIANT` and `XKB_DEFAULT_OPTIONS`, read by `quarkos-greeter-session` and `/usr/libexec/quarkos/niri-session` |

To change it later, edit the two files and change the kernel argument, because the passphrase prompt only follows the argument:

```bash
run0 rpm-ostree kargs --replace=vconsole.keymap=<layout>
```

The command stages a new deployment and takes effect at the next boot. `--append` does not remove duplicates (use `--append-if-missing`), and `rpm-ostree kargs` without options lists only the arguments of the booted deployment, not the staged ones.

## The greeter

greetd starts on the first virtual terminal as the unprivileged `greetd` user and runs `quarkos-greeter` inside **cage**, a Wayland compositor that shows one program and nothing else. The greeter is a small GTK program: one square box with the time and the date at the top, a user name field and a password field (each an underlined line, not a box) and a line kept free for the message, which is centred. The wordmark is not in the box: it floats over the bottom of the screen. It wears the theme you chose, dark or light like your last change of variant ([Look](/use/look/#the-login-screen-and-the-lock-screen)), and it shows the wallpaper chosen with [`quarkos theme wallpaper`](/use/look/), the dark or the light picture to match. It talks to greetd over its socket and, when the login succeeds, asks greetd to start `/usr/libexec/quarkos/niri-session`.

- With a [security key](/use/security-key/) plugged in and set up for the user name in the box, the field asks for the key's PIN: the PIN, Enter and a touch log in, and the link **Use password** (or Esc) changes to the password. A key that is set up for exactly one user fills in that name by itself, so the PIN can be typed at once; unplug the key and the box goes back to an empty name, unless you typed it. With keys for several users, or none, you type the name as before.
- With a second screen attached, the login box is on one screen only, the one connected last (usually the external one), and the other stays dark until you are logged in. Unplug it and the box moves back.
- It remembers no user name by default. `remember_user = true` in `/etc/greetd/greeter.conf` fills in the last name (kept in `/var/lib/greetd/last-user`) and puts the cursor in the password field.
- It is styled by the `greeter.css` of the theme in use and the variant of the last change (`/usr/share/quarkos/themes/NAME/MODE/greeter.css`, chosen by `quarkos-greeter-session` from `/etc/quarkos/theme.conf`), and scales with the panel width, because cage does not scale its clients.
- Each step of the conversation with greetd has 60 seconds. If greetd stops answering, the box says "Login service not available" and the fields work again, instead of waiting for good.
- Account lockout applies here too: after 10 wrong passwords within 15 minutes the account is locked for 15 minutes (`faillock --user <name>` shows the state).

## The session

`/usr/libexec/quarkos/niri-session` is a short script. It clears the screen so nothing from the greeter shows between the two compositors, and sends everything that follows to the journal (`journalctl -t quarkos-session`). Then it:

1. exports the Wayland environment (`XDG_SESSION_TYPE=wayland`, `MOZ_ENABLE_WAYLAND`, `QT_QPA_PLATFORM`, `ELECTRON_OZONE_PLATFORM_HINT` and so on) and the keyboard layout;
2. runs `quarkos theme init`, which points the per-user theme links at the folder of the theme of the machine and the mode that matches the current colour scheme;
3. starts niri with `/etc/niri/config.kdl`. When your own settings have a mistake, niri would fall back to settings of its own, without our lock key. So the script checks them first, starts the session without them if it has to, and a notification says so.

niri then runs `/usr/libexec/quarkos/niri-startup`, which starts the `quarkos-session.target` user target, which brings up the desktop portals (file chooser, screen sharing), then the wallpaper, waybar, mako and `/usr/libexec/quarkos/idle`. Eight seconds later `quarkos-control apply` puts back the power profile and sound devices you chose.

A `~/.config/niri/config.kdl` of your own replaces the system configuration entirely. To add to it instead, write `~/.config/niri/local.kdl`, which the system configuration reads last.

## Services that run at boot

| Unit | What it does |
|---|---|
| `quarkos-usbguard-init.service` | before the USBGuard daemon, on the first boot only: writes the rules that allow every USB device connected at that moment, see [USBGuard](/security/usbguard/) |
| `getty@tty3.service` | the one text login, on `Ctrl+Alt+F3`, for when the desktop does not work. It asks for your password; `Ctrl+Alt+F1` goes back. The other terminals have no login |
| `nftables.service` | loads the firewall table `inet quarkos` |
| `quarkos-os-status.timer` | 3 minutes after boot and then daily: asks bootc whether a newer image exists, see [Updates](/use/updates/) |
| `quarkos-etc-drift.timer` | 4 minutes after boot and then daily: compares `/etc` with the baseline, see [Changes in /etc](/security/etc-drift/) |
| `quarkos-addons-update.timer` | 5 minutes after boot and then daily: looks for new releases of the software installed with `quarkos addons` and updates only what you switched on, see [Add-ons](/use/addons/). The services of the VPN clients you installed (`netbird.service`, `twingate.service`, `tailscaled.service`) are made at boot by a generator from `/var/lib/quarkos/addons`, and a new install is not started at boot unless you turn that on (`quarkos addons boot NAME on`) |
| `chronyd`, `systemd-resolved`, `NetworkManager` | time over NTS, DNS over TLS and the network, see [Network, DNS and time](/security/network/) |

User units: `quarkos-motd.timer` collects the slow part of the status box 15 seconds after login and then four times a day: newer tool releases, and the grype and secrets scans, which run at most once in 11 hours (the rest of the box is read when it is drawn). `quarkos-update-notify.timer`, `quarkos-battery-notify.timer` and `quarkos-wifi-notify.service` send [notifications](/use/notifications/), and `quarkos-usbguard-notify.service` (members of `wheel` only) tells you when USBGuard blocks a device.

## When it goes wrong

- A black screen after the passphrase: switch to another terminal with `Ctrl+Alt+F3` and read `journalctl -b -t quarkos-greeter -t quarkos-session`.
- The previous deployment stays as the rollback entry. `run0 bootc rollback` makes it the default for the next boot.
- More cases are on [Troubleshooting](/use/troubleshooting/).
