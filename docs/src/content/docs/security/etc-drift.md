---
title: "Changes in /etc"
description: "quarkos check etc: which files of /etc differ from the image since the install, and which of them sit in places that matter."
---

The system image is read-only, and `/etc` is the one place where a program, or you, can change how the machine behaves. `quarkos check etc` tells you what changed there.

```bash
quarkos check etc          # the files that changed since the baseline
quarkos check etc accept   # take the present state as the new baseline (asks for the administrator password)
quarkos check etc scan     # compare now instead of waiting for the timer (asks for it too)
```

Listing is read-only and never asks for a password. This is what it prints after someone edited a PAM file and the hosts file:

```text
quarkos check etc               what changed since the install

x 2 changed since the baseline, 1 in places that matter

- hosts
! pam.d/system-auth (in a place that matters)

 checked       2026-12-21T22:16:59Z

next
  quarkos check etc accept    make this the new baseline
```

A file in a place that matters is marked `!`, the others are quiet; a file that was removed says so. On the Linux console the glyphs are letters (`x`, `!`, `-`).

In `quarkos-control` the Security section shows the same: a row "/etc" in the list of this machine, one finding per changed file (red for a place that matters), a badge on the section, and `a` to accept the present state (it asks for your password).

## How it works

- `ostree admin config-diff` lists the files of `/etc` that differ from the image's own defaults. Every machine has some: the host name, the keyboard, the network profiles and the account, written by the installer.
- A timer (`quarkos-etc-drift.timer`) runs `quarkos check etc scan` as root 4 minutes after each start and then daily. It records the list with a SHA-256 hash of each file. The first scan after the install is the **baseline**; later scans report only what differs from it, by content and not by date. If `ostree` cannot list the changes (it is not ready early in the boot, say), the scan fails with a message and keeps the last snapshot and the baseline as they were: an empty list is never taken for "nothing differs". File names with spaces are kept whole.
- "Places that matter" are PAM and `security/`, ssh, sudoers and polkit, systemd units, `ld.so` and `profile.d`, cron, kernel module and sysctl settings, SELinux, USBGuard, the crypto policy, container policy, the firewall, dracut, all of NetworkManager (its `conf.d`, the dispatcher scripts and the saved connections), `environment`, the account files (`passwd`, `shadow`, `group`, `gshadow`), `fstab`, `crypttab`, `ostree`, `shells`, the browser policy folder, the security-key logins (`u2f_mappings`), the login screen (`greetd`), `udev` rules, `tmpfiles.d`, the trust anchors (`pki`) and the autostart folder (`xdg/autostart`): where a hidden change would decide how the machine behaves.
- The status box (`quarkos status`) shows an `etc` row: a tick when nothing changed, `!` for a change, a red cross for a change in a place that matters, with `quarkos check etc` at the end of the line. Any change makes the box say "needs attention".

## What it is, and is not

It is a way to notice something nobody asked for. It is not a defence: anyone who is root can change the baseline too, because it lives in `/var/lib/quarkos`. An attacker who is not root cannot change `/etc` at all; one who is root can do far more than edit a file. After you change something on purpose (a network profile, a policy file of your own), run `quarkos check etc accept`.
