---
title: "Service sandboxing"
description: "Which system services run inside a sandbox, which cannot, and how the score of each is checked."
sidebar:
  order: 24
---

systemd can run a service with most of the system hidden from it: no access to homes, no kernel modules, no clock, no new privileges, no foreign address families. `systemd-analyze security` turns what a unit allows into one score, from 0 (nothing allowed) to 10 (everything). The packages ship most services unsandboxed (scores of 8.7 to 9.6). quarkos adds a drop-in, `10-quarkos-sandbox.conf`, to every service where that is safe, and the audit fails if a score goes back above 7.0 (7.5 for `udisks2`, see below).

## What is sandboxed

| Service | Score before | Score after | What stays allowed, and why |
|---|---|---|---|
| `systemd-rfkill` | 9.2 | 3.2 | only `/dev/rfkill` and its own state folder |
| `thermald` | 9.4 | 5.8 | `/sys` writes, the model-specific registers and the capabilities it needs for them |
| `udisks2` | 9.4 | 7.2 | it mounts disks for you, and a mount made inside a service with its own mount namespace is invisible to everyone else, so `ProtectHome`, `PrivateTmp`, `ProtectKernelModules`, `ProtectKernelLogs` and `ProtectControlGroups` are not used (found in the VM: "Mounted /dev/sda" and nothing there); no `NoNewPrivileges` either, the helpers it starts change SELinux domain. The audit allows below 7.5 for this one |
| `bootc-generic-growpart` | 9.4 | 5.9 | the block devices (it runs only in a virtual machine, on the first start) |
| `dbus-broker` | 8.7 | 6.6 | no `NoNewPrivileges`: it starts the bus daemon with a change of identity and SELinux domain |
| `systemd-ask-password-console`, `-plymouth`, `-wall` | 9.2 to 9.4 | 5.8 to 5.9 | the password request folder and the terminal |
| `plymouth-start` | 9.4 | 5.9 | the display, the terminal and `/sys` (it switches the console cursor) |

The scores are `systemd-analyze security --offline=true` on the image, before and after the drop-ins.

## What is masked

`emergency.service` and `rescue.service` ask for the root password, and there is no root account: they could not be used. `systemd-bsod.service` draws a boot error in full screen; the text console shows the errors. A boot that fails stops there, as it did before.

## What cannot be sandboxed

| Service | Why |
|---|---|
| `greetd`, `getty@tty1`, `user@1000` | they start your sessions, and a session inherits the sandbox of the service that starts it: a restriction here would be a restriction on every program you run |
| `ostree-finalize-staged-hold` | its command runs with the `+` prefix, which ignores the sandbox settings, and it holds the boot partition open for an update |

These stay at 9.4 to 9.8 and are listed so that nobody mistakes them for forgotten items.

## Not tested on real hardware

`thermald` does not run in a virtual machine, so its drop-in is tested only by loading; `udisks2` was tested with a USB disk attached to the virtual machine (mount, unmount, a loop device from a file in the home folder), not with a physical stick. Both are on the [checklist](/admin/hardening/deferred/). To undo one, delete its file under `/usr/lib/systemd/system/<unit>.service.d/` in the image source, or override it with an empty setting in `/etc/systemd/system/<unit>.service.d/`.
