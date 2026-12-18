---
title: "Troubleshooting"
description: "Symptoms you may meet on quarkos, what causes them, and the command that fixes or confirms each."
sidebar:
  order: 60
---

Most of these are the hardening doing its job. Each entry says what is behind it, so you can decide whether to relax it.

## A USB device does nothing

USBGuard blocked it. A notification names the id.

```bash
usbguard list-devices -b
usbguard allow-device <id> -p      # -p remembers it
```

Behind a docking station or hub, allow the **hub first**; devices behind a blocked hub do not appear at all. See [USBGuard](/guide/security/usbguard/).

## No DNS on a hotel, airport or captive-portal network

DNS over TLS is strict: if the network blocks port 853, there is no DNS at all (by design, there is no plain fallback).

```bash
run0 quarkos-dns off          # use the network's own DNS, sign in to the portal
run0 quarkos-dns strict       # then back to the default
```

`opportunistic` uses TLS when it can and plain DNS to the same servers otherwise. See [Network, DNS and time](/guide/security/network/).

## A name inside a private network does not resolve

Internal zones must be claimed by their link, or they go to the public servers, which do not know them. Give the connection a routing domain:

```bash
nmcli connection modify "<connection>" ipv4.dns-search '~example.internal'
```

then reconnect. A VPN that claims `~.` takes over **all** lookups and bypasses DNS over TLS; `resolvectl status` shows who claims what.

## Brave cannot upload or save a file

Brave is confined and may only use `~/downloads` and its own profile. Copy or move the file into `~/downloads`, or save into it. See [SELinux](/guide/security/selinux/). To confirm it is the policy and not something else:

```bash
journalctl -b | grep "avc:  denied" | grep brave_t
```

## A program says "Permission denied" when it starts

If it needs a **user namespace** (bubblewrap, `unshare`, headless Chromium or Playwright from mise, Electron apps), SELinux refuses it for unconfined programs. Look for
`avc: denied { create } ... tclass=user_namespace` in `journalctl`. Brave, podman and containers are exempt; nothing else is. Decide per tool whether to keep it that way.

## The journal says "Glycin running without sandbox"

Glycin, the image loader of GTK programs (the lock screen, the wallpaper), tries to decode images inside a `bwrap` sandbox. That needs a user namespace, which quarkos refuses on purpose (see above), so Glycin decodes without the sandbox and says so. Nothing is broken and nothing needs fixing. There is no setting that silences the warning (`GLYCIN_DISABLE_SANDBOXWARNING` and `GLYCIN_DISABLE_SANDBOX` were tried, with no effect), so each start of the lock screen or the wallpaper program logs it. The matching SELinux denials are marked expected in quarkos-control.

## `systemd-rfkill.service` is failed after a suspend

When the machine suspends, NetworkManager switches the radios off and that starts `systemd-rfkill` just as the system freezes. Now and then the start does not finish and times out after 90 seconds. The next start works at once and Wi-Fi and Bluetooth are not affected; the unit restarts itself on failure. `run0 systemctl reset-failed systemd-rfkill` clears the mark.

## The log is full of `Bluetooth: hci0: urb ... submission failed (-27)`

Seen with a Broadcom BCM2070-class USB Bluetooth adapter while earbuds were in a call (the headset profile with the mSBC codec): the driver reports a failed transfer for every audio frame, tens of thousands of lines in a day. Quarkos-control's Logs section shows it as **one problem flagged as a flood**, not as thousands of errors. Music (A2DP) is not affected. A possible fix is `bluez5.enable-msbc = false` in a WirePlumber drop-in, which makes calls use the narrower CVSD codec; this is not tested yet.

## `sudo: command not found`

There is no sudo, on purpose. Use `run0` (in zsh `sudo` is an alias for it). Scripts of yours that call `sudo` need changing. `passwd` alone fails because it is no longer setuid: `run0 passwd <user>`.

## "Permission denied" to attach `strace` or `gdb` to a running process

Ptrace is limited: attaching to a process that is not your child needs root, and with `deny_ptrace` on even root is refused. `strace <cmd>` and `gdb ./prog` still work. To allow it while you debug:
`run0 setsebool deny_ptrace off`, and turn it back on afterwards.

## The account is locked

Ten wrong passwords within 15 minutes lock the account for 15 minutes (the greeter, the lock screen and `run0` all count). From a working account or another terminal:

```bash
faillock --user <name>            # show the failures
run0 faillock --user <name> --reset
```

The counter lives in `/run`, so a reboot clears it.

## A new password is refused

Passwords need at least 14 characters (no symbol requirement).

## After an update: colours look wrong, or the status box says "not in your mise lock file"

An image update replaces `/usr` as a whole, but **never rewrites your home folder**: the kitty colours, the mise tool list and lock file and the other starting files in your home were copied from `/etc/skel` when the account was made.
A home that is several images old can therefore disagree with the new image. The status box of a new shell says so, in two lines, and names the fix:

```bash
quarkos-theme-switch --update-themes   # the kitty (colours and the square tab bar), Atuin and Yazi theme files of the image over your copies (--dry-run shows what would change)
quarkos-mise lock                      # check your tool list against your provenance policy and write the lock file
quarkos-home status                    # and, if it lists something, quarkos-home apply: the folder layout
```

If `quarkos-mise lock` says a tool is "NOT accepted", that tool is weaker than the policy you set (a tool such as starship now comes with the image and should be removed from `~/.config/mise/config.toml`, others can be accepted
in `provenance.toml` with a reason). Until the lock is complete, mise keeps its warnings out of your shell (they used to print one line per tool each time mise looked at the tool list, at the start of a shell and after a `cd`) and the status box counts the tools that are missing.

## A tool from mise says it is "not in the lockfile"

Global tools install only from the lock. Add the tool to `~/.config/mise/config.toml`, then `quarkos-mise lock` and `mise install`. If `quarkos-mise lock` refuses, the tool is weaker than your provenance policy: read the table it prints, then either pick another source or add an exception with a reason to `provenance.toml`. See [mise tools and provenance](/guide/security/developer-tools/).

## `systemctl status` says "degraded": bootloader-update.service failed

`bootupd` updates the boot loader (shim and GRUB) at boot. It **refuses** when Secure Boot is on and the firmware's key database lacks Microsoft's *UEFI CA 2023* certificate, because a boot loader signed only by the new
certificate would not start on that machine. The unit then fails at every boot, harmlessly (the old boot loader keeps working; nothing was changed), and the system shows "degraded". The Security section of
[quarkos-control](/guide/using/control/) shows it as "Boot loader: updates are blocked".

```bash
journalctl -b -u bootloader-update.service     # the reason is the last line
fwupdmgr get-devices                          # look for "UEFI db": a Secure Boot key update the vendor offers
fwupdmgr update                               # install it (the Hardware section does the same), then reboot
```

A virtual machine whose firmware has only the 2011 keys shows this too. On a real machine the fix is the firmware's own key update (through `fwupd`, or the vendor's firmware update), not a quarkos setting.

## `Failed to open directory "/boot/efi": Permission denied` in the log, and an SELinux denial for systemd-logind

On a machine installed before the installer labelled it, the empty folder `/boot/efi` (where the EFI partition is mounted for a boot loader update) has no SELinux label. It is harmless, and it shows up in the Logs and
SELinux sections of quarkos-control. The installer labels it now; on an existing machine:

```bash
run0 mount -o remount,rw /boot && run0 restorecon -v /boot/efi && run0 mount -o remount,ro /boot
```

## A module will not load

About 740 kernel modules are blocked on purpose. A module you need can be allowed with a one-line file in `/etc/modprobe.d` (an `install` line in `/etc` overrides the one in `/usr/lib`). Blocks show in the journal as `/bin/false` lines from udev.

## The screen went black after a display change

Use `quarkos-control` for display changes: it reverts a setting that you do not confirm within 10 seconds. If you changed it by hand, switch to another terminal (`Ctrl+Alt+F3`) and run `swaymsg output <name> enable`.

## The lock screen will not unlock

Keep a second terminal open (`Ctrl+Alt+F3`) when changing anything about passwords or PAM. The lock screen checks your password through `unix_chkpwd`, which now has a file capability instead of the setuid bit.

## The bar shows a VPN entry in red or grey

The bar has two entries, NB for NetBird and TG for Twingate, and `quarkos-vpn status` says the same in words. Red means the service is not running: `run0 systemctl status netbird.service` (or `twingate.service`) shows why. Grey means the service runs but is not connected: log in with `netbird up` or `twingate setup` (Twingate stays grey until the account is set up, and that is expected). Yellow means the login failed or expired.

## A VPN service says the client is too old

The clients are updated with the image: `run0 bootc upgrade` stages the newest one (every image build takes the vendors' newest release), and the next reboot runs it.

## `run0 chronyc tracking` prints nothing

`chronyc` has no network command port here (`cmdport 0`): it talks to chrony through a socket that only root and `chrony` can reach, so it works only as root, `run0 chronyc tracking`. On images before the one after 2026-12-16 the command printed **nothing** and `journalctl` showed an SELinux denial (`entrypoint` on `chronyc_exec_t`, and `sendto` from `chronyd_t`): the image's policy now allows both. The time service itself logs to `journalctl -u chronyd`.

## Checking what is going on

```bash
quarkos-audit                         # is the hardening really in effect?
systemctl --failed                    # failed units
journalctl -b -p warning              # warnings and worse since boot
journalctl -t quarkos-session         # the sway session's output
journalctl -b -t quarkos-greeter      # the greeter's
run0 bootc status                     # booted, staged and rollback images
```

If a boot goes wrong after an update, choose the previous entry in the boot menu, or `run0 bootc rollback` from a working one.
