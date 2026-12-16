---
title: "How changes reach installed systems"
description: "What an image update replaces, what it keeps, and the rule that makes every improvement arrive."
sidebar:
  order: 15
---

A system that is installed is never reinstalled. It gets every improvement through `bootc upgrade`, so a change reaches it only if it is **in the image**. Anything
that the installer writes once, at install time, stays as it was on every system installed before.

## What an update does with each place

| Place | At an update | So |
|---|---|---|
| `/usr` | replaced as a whole | programs, units, sysctl, modprobe and udev files, the sway and Kitty defaults, the policies of Brave: all arrive |
| Kernel arguments in `usr/lib/bootc/kargs.d` | applied again by bootc: new ones are added, removed ones are dropped | the place for every argument that is the same on all machines |
| `/etc` | three-way merge: files that you did not change follow the image, new files appear, files that you changed are kept | a changed file hides the image's newer version; [`quarkos-etc-drift`](/guide/security/etc-drift/) shows which |
| `/var` and home folders | never touched | state only; nothing that must change belongs here |
| Boot loader on the EFI partition | updated by `bootloader-update.service` at start | blocked on firmware that lacks the 2023 Secure Boot certificate; qctl Security shows it |

## The rule

**The installer writes only what belongs to one machine:** which disk, the passphrase, the TPM slot, the keyboard, the account, the host name. Everything that is the
same on every machine is in the image. Two checks keep it so:

- `TestInstallerPassesOnlyMachineSpecificKernelArguments` fails when the installer puts any kernel argument on the command line other than `rd.luks.uuid`,
  `rd.luks.options` and `vconsole.keymap`.
- `quarkos-audit` reads the kernel arguments from the files in `kargs.d` and checks that each one is on the running command line. An installed system that has not
  yet rebooted into an image with a new argument fails that line with "booted before the update? reboot", which is the whole message: nothing else is out of order.

The first miss of this rule was the compressed root file system: it was an installer argument, so a system installed earlier did not get it. It is now
`usr/lib/bootc/kargs.d/30-quarkos-storage.toml`.

## What a change that must reach old systems needs

1. **Put it in the image.** A file under `/usr`, a line in `kargs.d`, a unit with its preset. Not in a script that runs once.
2. **If it needs state that only exists on the machine** (a key slot, a partition), the image ships the tool and the audit reports when the state is missing. The
   tool (`quarkos-tpm`, `quarkos-etc-drift`) is how the state is made, with a visible result in qctl.
3. **Add the check to `quarkos-audit`** with the same data that defines the setting, so the check and the setting cannot drift apart.

## How an installed system gets the update

`quarkos-os-status.timer` runs `bootc upgrade --check` (the manifest only, no layers) a few minutes after boot and daily. When a newer image exists, the same service
**downloads and stages it** (`bootc upgrade`, without `--apply`), unless the connection is metered or `/etc/quarkos/updates.conf` says `stage=off`. It records the result in
`/var/lib/quarkos/os-status` (`update=staged`, `staged=<digest>`, `stage_note=metered|failed`). `quarkos-update-notify.timer` in the user's session then shows one
notification per staged image, and the login shell and qctl Updates show "update staged, reboot to apply". The update is used when the user restarts. There is no automatic reboot, and
`bootc-fetch-apply-updates` is masked on purpose: a workstation restarts when its user decides.

Staging needs an image source that can change: a registry. An image loaded from an archive (`bootc switch --transport oci-archive`) has no newer version to find.
