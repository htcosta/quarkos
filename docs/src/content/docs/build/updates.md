---
title: "How changes reach installed systems"
description: "What an image update replaces, what it keeps, and the rule that makes every improvement arrive."
---

An installed system is never reinstalled. It gets every change through `bootc upgrade`, so a change reaches it only if it is in the image. Anything the installer writes once, at install time, stays as it was on every system installed before. [Updates](/use/updates/) describes the update from your side.

## What an update does with each place

| Place | At an update | So |
|---|---|---|
| `/usr` | replaced as a whole | programs, units, sysctl, modprobe and udev files, the sway and Alacritty defaults, the policies of Brave: all arrive |
| Kernel arguments in `usr/lib/bootc/kargs.d` | applied again by bootc: new ones are added, removed ones are dropped | the place for every argument that is the same on all machines |
| `/etc` | three-way merge: files you did not change follow the image, new files appear, files you changed are kept | a changed file hides the image's newer version; [`quarkos check etc`](/security/etc-drift/) shows which |
| `/var` and home folders | never touched | state only; nothing that must change belongs here |
| Boot loader on the EFI partition | updated by `bootloader-update.service` at start | refused on firmware that lacks Microsoft's 2023 Secure Boot certificate, see [Troubleshooting](/use/troubleshooting/) |

## The rule

The installer writes only what belongs to one machine: the disk, the passphrase, the TPM slot, the keyboard, the account and the host name. Everything that is the same on every machine is in the image. Two checks keep it so:

- `TestInstallerPassesOnlyMachineSpecificKernelArguments` (`installer/internal/engine/engine_test.go`) fails when the installer puts any kernel argument on the command line other than `rd.luks.uuid`, `rd.luks.options` and `vconsole.keymap`.
- `quarkos check audit` reads the kernel arguments from the files in `kargs.d` and checks that each one is on the running command line. A system that has not yet restarted into an image with a new argument fails that line with "booted before the update? reboot", and nothing else is out of order.

For example, the btrfs mount options of the root file system are in `usr/lib/bootc/kargs.d/30-quarkos-storage.toml`, not in the installer, so a system installed earlier gets them too.

## What a change that must reach old systems needs

1. **Put it in the image.** A file under `/usr`, a line in `kargs.d`, a unit with its preset. Not in a script that runs once.
2. **If it needs state that exists only on the machine** (a key slot, a partition), the image ships the tool and the audit reports when the state is missing. The tool (`quarkos system disk`, `quarkos check etc`) is how the state is made, with a visible result in `qctl`.
3. **Add the check to `quarkos check audit`** with the same data that defines the setting, so the check and the setting cannot drift apart ([Verification](/build/verification/)).

## How an installed system gets the update

`quarkos-os-status.timer` starts `quarkos-os-status` as root three minutes after boot and then daily. It runs `bootc upgrade --check`, which reads the manifest only and no layers. When a newer image exists, the same service downloads and stages it (`bootc upgrade`, without `--apply`), unless the connection is metered or `/etc/quarkos/updates.conf` says `stage=off`. It records the result in `/var/lib/quarkos/os-status` (`update=staged`, `staged=<digest>`, `stage_note=metered|failed`).

`quarkos-update-notify.timer`, a user timer that runs every half hour, then shows one notification per staged image in the session of an administrator. The login shell shows "update staged, reboot to apply", and `qctl` Updates shows the state. The update is used when you restart. Nothing restarts the machine by itself, and `bootc-fetch-apply-updates` is masked on purpose: a workstation restarts when its user decides.

A machine accepts an image only if it is signed ([Pipeline](/build/pipeline/)). Staging needs an image source that can change, which means a registry. A machine installed from the ISO follows `ghcr.io/htcosta/quarkos:stable`; one that follows something else is pointed at it with `run0 bootc switch ghcr.io/htcosta/quarkos:stable`. An image loaded from an archive has no newer version to find.
