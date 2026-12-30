---
title: "Troubleshooting"
description: "Symptoms you may meet on quarkos, what causes them, and the command that fixes or confirms each."
---

Most of these are the hardening doing its job. Each entry says what is behind it, so you can decide whether to relax it.

## A USB device does nothing

USBGuard blocked it. A notification names the id.

```bash
usbguard list-devices -b
usbguard allow-device <id> -p      # -p remembers it
```

Behind a docking station or hub, allow the **hub first**; devices behind a blocked hub do not appear at all. See [USBGuard](/security/usbguard/).

## No DNS on a hotel, airport or captive-portal network

DNS over TLS is strict: if the network blocks port 853, there is no DNS at all (by design, there is no plain fallback).

```bash
quarkos system dns off          # use the network's own DNS, sign in to the portal
quarkos system dns strict       # then back to the default
```

`opportunistic` uses TLS when it can and plain DNS to the same servers otherwise. See [Network, DNS and time](/security/network/).

## A name inside a private network does not resolve

Internal zones must be claimed by their link, or they go to the public servers, which do not know them. Give the connection a routing domain:

```bash
nmcli connection modify "<connection>" ipv4.dns-search '~example.internal'
```

then reconnect. A VPN that claims `~.` takes over **all** lookups and bypasses DNS over TLS; `quarkos system dns` shows who claims what (a link that claims every name is flagged, and the bar shows an open lock next to the VPN shield), and [Network, DNS and time](/security/network/#vpn-clients-and-dns) says what each client does.

## Brave cannot upload or save a file

Brave is confined and may only use `~/inbox` and its own profile. Copy or move the file into `~/inbox`, or save into it. See [SELinux](/security/selinux/). To confirm it is the policy and not something else:

```bash
journalctl -b | grep "avc:  denied" | grep brave_t
```

## A program says "Permission denied" when it starts

If it needs a **user namespace** (bubblewrap, `unshare`, headless Chromium or Playwright from mise, Electron apps), SELinux refuses it for unconfined programs. Look for `avc: denied { create } ... tclass=user_namespace` in `journalctl`. Brave, podman and containers are exempt; nothing else is. Decide per tool whether to keep it that way.

## The journal says "Glycin running without sandbox"

Glycin, the image loader of GTK programs (such as the lock screen), tries to decode images inside a `bwrap` sandbox. That needs a user namespace, which quarkos refuses on purpose (see above), so Glycin decodes without the sandbox and says so. Nothing is broken and nothing needs fixing; there is no setting that silences the warning. The matching SELinux denials are marked expected in quarkos-control.

## The log is full of `Bluetooth: hci0: urb ... submission failed (-27)`

Some USB Bluetooth adapters report a failed transfer for every audio frame while a headset is in a call (the headset profile), tens of thousands of lines in a day. The Logs section of [quarkos-control](/use/control/) shows it as **one problem flagged as a flood**, not as thousands of errors. Music (A2DP) is not affected. quarkos keeps headsets out of the headset profile by default, see the next entry.

## A Bluetooth headset sounds mono or plays in one ear during calls

By default WirePlumber switches a Bluetooth headset to its **headset mode** (HFP/HSP) as soon as an application records from its microphone. The sound then becomes mono and narrow, and some earbuds play that mode in one ear only.

quarkos keeps headsets in the stereo mode (`/etc/wireplumber/wireplumber.conf.d/50-quarkos-bluetooth.conf`, `bluetooth.autoswitch-to-headset-profile = false`). In a call the **computer's microphone** is used (choose it in the call if the headset shows up as the microphone) and the headset only plays. To use the headset's microphone, open the Sound page of [quarkos-control](/use/control/) and press <kbd>c</kbd>: the headset goes into call mode (its microphone on, mono sound) until you press <kbd>c</kbd> again. <kbd>Super</kbd> <kbd>m</kbd> does the same from anywhere, and a red microphone in the bar shows that it is on. To have it switch by itself whenever a program records, run `wpctl settings --save bluetooth.autoswitch-to-headset-profile true`.

## Everything on the screen is too small or too big

At login `/usr/libexec/quarkos/sway-scale` picks the scale from the panel's pixel width: 2 for 2800 px or more, 1.5 for 2000 px or more, otherwise it is left alone. External monitors are never touched. Change the scale of a screen in the Displays section of [quarkos-control](/use/control/) (<kbd>s</kbd>). To make a setting of your own stick, put an `output` line in a file in `~/.config/sway/config.d/`, for example `output eDP-1 scale 1.75`; the automatic scale then stays out of the way.

## `sudo: command not found`

There is no sudo, on purpose. Use `run0` (in zsh `sudo` is an alias for it). Scripts of yours that call `sudo` need changing. `passwd` alone fails because it is not setuid: `run0 passwd <user>`.

## "Permission denied" to attach `strace` or `gdb` to a running process

Ptrace is limited: attaching to a process that is not your child needs root, and with the SELinux boolean `deny_ptrace` on even root is refused. `strace <cmd>` and `gdb ./prog` still work. To allow it while you debug, `run0 setsebool deny_ptrace off`, and turn it back on afterwards.

## The account is locked

Ten wrong passwords within 15 minutes lock the account for 15 minutes (the greeter, the lock screen and `run0` all count). From a working account or another terminal:

```bash
faillock --user <name>            # show the failures
run0 faillock --user <name> --reset
```

The counter lives in `/run`, so a reboot clears it.

## A new password is refused

Passwords need at least 14 characters, not a dictionary word and not containing the user name. There is no symbol requirement.

## After an update, the mise lock or the home layout is behind

An image update replaces `/usr` as a whole, but **never rewrites your home folder**: the Helix and Atuin settings, the mise tool list and lock file and the other starting files were copied from `/etc/skel` when the account was made. A home that is several images old can therefore disagree with the new image. The colours are not part of this: the themes are links into the image and follow every update by themselves. The status box of a new shell says so in a line or two and names the fix:

```bash
quarkos tools lock                      # check your tool list against your provenance policy and write the lock file
quarkos system home status                    # and, if it lists something, quarkos system home apply: the folder layout
```

If `quarkos tools lock` says "not accepted", the tool is weaker than the policy you set. A tool that comes with the image (starship, for example) should be removed from `~/.config/mise/config.toml`; others can be accepted in `provenance.toml` with a reason. Until the lock is complete, mise keeps its warnings out of your shell and the status box counts the tools that are missing.

## A tool from mise says it is "not in the lockfile"

Global tools install only from the lock. Add the tool to `~/.config/mise/config.toml`, then `quarkos tools lock` and `mise install`. If `quarkos tools lock` refuses, the tool is weaker than your provenance policy: read the lines it prints (a cross marks the tool), then either pick another source or add an exception with a reason to `provenance.toml`. See [mise tools and provenance](/security/developer-tools/).

## `systemctl status` says "degraded": bootloader-update.service failed

`bootupd` updates the boot loader (shim and GRUB) at boot. It **refuses** when Secure Boot is on and the firmware's key database lacks Microsoft's *UEFI CA 2023* certificate, because a boot loader signed only by the new certificate would not start on that machine. It checks this before it looks for an update, so it happens on a new installation too. The unit then fails at every boot, harmlessly (the old boot loader keeps working; nothing was changed), and the system shows "degraded". The Security section of [quarkos-control](/use/control/) shows it as "Boot loader: updates are blocked".

```bash
journalctl -b -u bootloader-update.service     # the reason is the last line
fwupdmgr get-devices                          # look for "UEFI db": a Secure Boot key update the vendor offers
fwupdmgr update                               # install it (the Hardware section does the same), then reboot
```

The fix is the firmware's own key update, through `fwupd` or the vendor's firmware update, not a quarkos setting.

**Have your disk passphrase at hand before you update.** A change of the Secure Boot keys makes a disk that unlocks with the TPM ask for the passphrase at the next start. Type it, then run `quarkos system disk enroll` (add `--pin` if you used a PIN). See [disk unlock](/security/disk-unlock/).

## A module will not load

About 740 kernel modules are blocked on purpose (`/usr/lib/modprobe.d/quarkos-blacklist.conf`). A module you need can be allowed with a one-line file in `/etc/modprobe.d` (an `install` line in `/etc` overrides the one in `/usr/lib`). Blocks show in the journal as `/bin/false` lines from udev.

## The screen went black after a display change

Use `quarkos-control` for display changes: it reverts a setting that you do not confirm within 10 seconds. If you changed it by hand, switch to another terminal (`Ctrl+Alt+F3`) and run `swaymsg output <name> enable`.

## The lock screen will not unlock

Keep a second terminal open (`Ctrl+Alt+F3`) when changing anything about passwords or PAM. The lock screen checks your password through `unix_chkpwd`, which has a file capability instead of the setuid bit.

## The bar shows a VPN entry in red or grey

The bar has one VPN button when you installed a VPN client with [`quarkos recipes`](/use/recipes/): a shield and how many of them are connected. Hover to see each one by name, and the VPN section of `quarkos-control` or `quarkos recipes status` says the same in words. Red means a service is not running: `run0 systemctl status netbird.service` (or `twingate.service`, `tailscaled.service`) shows why, and `run0 systemctl daemon-reload` makes systemd read the units again. Grey means the service runs but is not connected: log in with `quarkos recipes login NAME` (`netbird`, `twingate` or `tailscale`; Twingate stays grey until the account is set up). Yellow means the login failed or expired.

## A VPN service says the client is too old

The clients are not part of the image: they are updated by `quarkos recipes`, which looks daily for a newer release. `quarkos recipes update` installs it now (`quarkos recipes update --check` says what is newer), and `quarkos recipes auto NAME on` lets the daily timer do it by itself.

## `run0 chronyc tracking` prints nothing, or `chronyc` fails

`chronyc` has no network command port here (`cmdport 0`): it talks to chrony through a socket that only root and `chrony` can reach, so it works only as root: `run0 chronyc tracking`. The time service itself logs to `journalctl -u chronyd`.

## Checking what is going on

```bash
quarkos check audit                         # is the hardening really in effect?
systemctl --failed                    # failed units
journalctl -b -p warning              # warnings and worse since boot
journalctl -t quarkos-session         # the sway session's output
journalctl -b -t quarkos-greeter      # the greeter's
run0 bootc status                     # booted, staged and rollback images
```

If a boot goes wrong after an update, choose the previous entry in the boot menu, or `run0 bootc rollback` from a working one.
