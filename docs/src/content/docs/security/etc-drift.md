---
title: "Changes in /etc"
description: "quarkos-etc-drift: which files of /etc differ from the image since the install, and which of them sit in places that matter."
---

The system image is read-only, and `/etc` is the one place where a program, or you, can change how the machine behaves. `quarkos-etc-drift` tells you what changed there.

```bash
quarkos-etc-drift               # the files that changed since the baseline; * marks the ones in places that matter
run0 quarkos-etc-drift accept   # take the present state as the new baseline
```

In `quarkos-control` the Security section shows the same: a row "/etc" in the list of this machine, one finding per changed file (red for a place that matters), a badge on the section, and `a` to accept the present state (it asks for your password).

## How it works

- `ostree admin config-diff` lists the files of `/etc` that differ from the image's own defaults. Every machine has some: the host name, the keyboard, the network profiles and the account, written by the installer.
- A timer (`quarkos-etc-drift.timer`) scans 4 minutes after each start and then daily. It records the list with a SHA-256 hash of each file. The first scan after the install is the **baseline**; later scans report only what differs from it, by content and not by date.
- "Places that matter" are PAM and `security/`, ssh, sudoers and polkit, systemd units, `ld.so` and `profile.d`, cron, kernel module and sysctl settings, SELinux, USBGuard, the crypto policy, container policy, the firewall, dracut, NetworkManager's `conf.d`, `environment`, the account files (`passwd`, `shadow`, `group`, `gshadow`), `fstab`, `crypttab`, `ostree`, `shells` and the browser policy folder: where a hidden change would decide how the machine behaves.
- The status box shows a row: quiet when nothing changed, yellow for a change, red (and the box turns "attention") for a change in a place that matters.

## What it is, and is not

It is a way to notice something nobody asked for. It is not a defence: anyone who is root can change the baseline too, because it lives in `/var/lib/quarkos`. An attacker who is not root cannot change `/etc` at all; one who is root can do far more than edit a file. After you change something on purpose (a network profile, a policy file of your own), run `accept`.
