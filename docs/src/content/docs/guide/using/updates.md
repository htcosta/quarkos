---
title: "Updates"
description: "How quarkos is updated with bootc, why nothing updates by itself, and what the status box tells you."
sidebar:
  order: 6
---

The whole operating system is one image. An update is a new image: it is downloaded and staged next to the running one, takes effect at the next reboot, and the previous image stays as the rollback entry.
There is no package manager on the running system, so nothing is installed or changed package by package.

## What happens by itself, and what never does

The machine **never reboots on its own and never applies an update unasked**: `bootc-fetch-apply-updates.timer` is masked. What runs by itself:

- `quarkos-os-status.timer` (3 minutes after boot, then daily) asks bootc whether a newer image exists and writes a small summary to `/var/lib/quarkos/os-status`.
  When there is one, it **downloads and stages it** (`bootc upgrade` without `--apply`). Not on a metered connection (NetworkManager's setting), and not when `/etc/quarkos/updates.conf`
  says `stage=off`; then the update stays "available" until you stage it.
- `quarkos-update-notify.timer` (in your session, every half hour) shows **one notification per downloaded image**: "Update downloaded. It is used the next time you restart the computer."
- `fwupd-refresh.timer` refreshes the firmware metadata (firmware updates themselves are yours to apply with `fwupdmgr`).

So an update is downloaded while you work, and takes effect when *you* restart. Until then the running system is unchanged.

## The status box

Every new interactive shell prints a status box (`quarkos-motd`) with a **bootc** row, fed by the file above:

| It says | Meaning |
|---|---|
| up to date | the last check found nothing newer |
| new image available | there is one that was not downloaded (metered connection, `stage=off`, or the download failed); the box prints `run0 bootc upgrade --apply` |
| update staged, reboot to apply | an update was downloaded and waits for a reboot |
| not checked | the check failed or has not run (no network, registry unreachable, an archive that was moved). It is never shown as "up to date" |

## The mise row of the status box

`mise` shows the tools of your global list: how many are installed, how many are **outdated** and, only when there are some, how many are **not installed** yet (`mise install`). "Outdated" follows the 7 day rule: a release that is younger than `minimum_release_age` (7 days) is not newer for mise, so it is not counted, and
the tool waits until it is old enough. A tool that is not installed yet is not "outdated"; it is counted on its own.

## Updating

After a **large jump** between images, also bring your home folder along: it is never rewritten by an update. The status box of a new shell tells you when the theme files or the mise lock file are behind and names the commands, see [Troubleshooting](/guide/using/troubleshooting/).

```bash
run0 bootc upgrade            # download and stage by hand (normally already done); takes effect at the next boot
run0 bootc upgrade --apply    # the same, and reboot into it
run0 bootc status             # booted, staged and rollback images
run0 bootc rollback           # make the previous image the next boot
```

Your home folder and `/etc` are carried over; the image's own files under `/usr` are replaced as a whole. Settings you copied from `/etc/skel` are yours and are not rewritten: to refresh the theme files, see [Theme switching](/guide/using/theme-switching/).

## Where the images come from

The image is published at **`ghcr.io/htcosta/quarkos-tst`** (tag `latest`) by the GitHub workflow of the repository, which builds it, pushes it and signs it with cosign. The machine only accepts that repository **with a valid signature** (`/etc/containers/policy.json`, see [Container images](/admin/hardening/inventory/#j-supply-chain-the-image-and-what-it-runs)); an unsigned image, an image signed with another key and an image from any other registry are refused. Archives that you load by hand (`run0 bootc switch --transport oci-archive <file>`) and the local image store are accepted: they are files you chose.

A machine installed from the installer ISO still follows `localhost/quarkos:latest`, which exists nowhere. Point it at the registry once:

```bash
run0 bootc switch ghcr.io/htcosta/quarkos-tst:latest
```

After that `bootc upgrade` (and the daily staging described above) follow the registry. The first switch is made by a machine that has no policy yet, so it is the one pull that is not signature checked; the image it brings has the policy, and every later pull is.

## Firmware

`fwupd` handles UEFI and device firmware from LVFS: `fwupdmgr refresh`, `fwupdmgr get-updates`, `fwupdmgr update`. One known harmless message on some machines: `bootloader-update.service` can fail when the firmware lacks the Microsoft UEFI CA 2023 key; update the firmware with `fwupdmgr` instead.

## The mise tools

Tools in your home folder are separate from the image: `quarkos-mise lock --bump` and `mise install`, see [mise tools and provenance](/guide/security/developer-tools/).
