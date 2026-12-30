---
title: "Updates"
description: "How quarkos is updated with bootc, why nothing applies by itself, and what the status box tells you."
---

The whole operating system is one image. An update is a new image: it is downloaded and staged next to the running one, takes effect at the next reboot, and the previous image stays as the rollback entry. There is no package manager on the running system, so nothing is installed or changed package by package.

quarkos is a rolling release. A version is `YYYYMMDD.N` (for example `20261218.1`), and an image has two tags: the version and `stable`. Machines follow `stable`, which moves only to an image that passed every check and was signed. A release is a git tag cut by a person; a push to the main branch builds a candidate and releases nothing. How a release is made is on [The pipeline](/build/pipeline/).

## What happens by itself, and what never does

The machine **never reboots on its own and never applies an update unasked**: `bootc-fetch-apply-updates.timer` is masked. What runs by itself:

- `quarkos-os-status.timer` (3 minutes after boot, then daily) asks bootc whether a newer image exists and writes a small summary to `/var/lib/quarkos/os-status`. When there is one, it **downloads and stages it** (`bootc upgrade` without `--apply`). It does not on a metered connection (NetworkManager's setting), and not when `/etc/quarkos/updates.conf` says `stage=off`; then the update stays "available" until you stage it.
- `quarkos-update-notify.timer` (in your session, every half hour) shows **one notification per downloaded image**: "Update downloaded. It is used the next time you restart the computer."
- `fwupd-refresh.timer` refreshes the firmware metadata. Firmware updates themselves are yours to apply with `fwupdmgr`.

So an update is downloaded while you work, and takes effect when *you* restart. Until then the running system is unchanged.

## The status box

Every new interactive shell prints a status box, and `quarkos status` prints it on demand. It has the same look as every quarkos command: the title with the state of the whole machine at the right ("all good" or "needs attention"), a muted label for each row, a glyph for a state and, at the end of the line, the command that fixes it. It adapts to the width of the terminal: a row that does not fit goes on to a line under its values.

```text
quarkos  status                                needs attention

 disk     18G of 237G (8%)
 trash    empty
 image    quarkos 45 (45.20261209.0)
          ! update staged: reboot to apply
 rpm      767 installed · from the image
 etc      ✓ unchanged since the install
 tools    15 installed  ! 2 not installed  mise install
          ! 5 outdated  mise upgrade
 recipes  1 installed  ✓ no updates
 grype    ✓ 0 high · 0 critical
 secrets  ✓ 0 findings
 checked  3m ago
```

The box shows the machine as it is when it is drawn. It reads local files and asks `mise` offline, so it takes a fraction of a second and never waits for the network. A user timer collects only what needs the network or minutes of work (`quarkos-motd-gather`, 15 seconds after login and four times a day); without its first file (a new account, the first seconds) `quarkos status` says so and the shell start stays quiet (`quarkos status --quiet`). The **checked** line at the bottom is the age of the two scans.

| Row | How old it can be |
|---|---|
| disk, trash, rpm, recipes installed, tools installed and not installed, lock | read when the box is drawn (the packages are counted when the image is built) |
| image (the running version) | read when the box is drawn |
| image (is there a newer one) | the daily root check, first 3 minutes after a start |
| etc | the daily root check, first 4 minutes after a start |
| recipes with a newer release | the daily root check, first 5 minutes after a start |
| tools outdated | up to 6 hours; a tool you upgraded is no longer counted at once |
| grype, secrets | up to 12 hours: the scans run at most twice a day |

The **image** row is fed by the file above:

| It says | Meaning |
|---|---|
| up to date | the last check found nothing newer |
| new image available | there is one that was not downloaded (metered connection, `stage=off`, or the download failed); the row ends with `run0 bootc upgrade --apply` |
| update staged, reboot to apply | an update was downloaded and waits for a reboot |
| not checked | the check failed or has not run since this start (no network, registry unreachable, an archive that was moved). It is never shown as "up to date", and what a check before a restart found is not repeated |

The **tools** row counts the tools of your global list (mise): how many are installed, how many are **outdated** (`mise upgrade`) and how many are **not installed** yet (`mise install`). "Outdated" follows the 7 day rule: a release younger than `minimum_release_age` (7 days) is not newer for mise, so it is not counted. A tool that is not installed yet is counted on its own.

The **recipes** row appears only when something was installed with [`quarkos recipes`](/use/recipes/): how many are installed and how many have a newer release, with the command that updates them (`quarkos recipes update`). A **lock** row appears when tools of the image are not in your mise lock file yet (`quarkos tools lock`). The **etc** row comes from [`quarkos check etc`](/security/etc-drift/), and a **details** row names the state file when a scan found something. It is separate from the image: those updates do not need a reboot of the image.

## Updating

```bash
run0 bootc upgrade            # download and stage by hand (normally already done); takes effect at the next boot
run0 bootc upgrade --apply    # the same, and reboot into it
run0 bootc status             # booted, staged and rollback images
run0 bootc rollback           # make the previous image the next boot
```

**What is new in an update.** When an image is staged or available, the Updates section of quarkos-control offers **n**: the release notes of that version, scrolled a screen at a time. `quarkos-os-status` downloads `release-notes.md`, the file attached to the GitHub release of that version (`https://github.com/OWNER/REPO/releases/download/VERSION/release-notes.md`, with OWNER/REPO taken from the image `ghcr.io/OWNER/REPO`), and keeps the part under "Changes:" in `/var/lib/quarkos/os-notes`; the file is removed when there is nothing newer. That is one request to github.com per check, with no more than the version in it. Only a version of the form `YYYYMMDD.N` is looked up, so an image that is not a release, an image from another registry and a release without the file show no **n**.

The same actions are in the Updates section of [quarkos-control](/use/control/). The Restart entry of the [session menu](/use/keys/#the-session-menu) also boots into a staged image.

Your home folder and `/etc` are carried over; the image's own files under `/usr` are replaced as a whole. The files you got from `/etc/skel` when your account was made are yours and are never rewritten by an update. The colours of the themes are not among them: they are links into the image and change with it. After a large jump between images the status box tells you when the mise lock file is behind and names the command, see [Troubleshooting](/use/troubleshooting/#after-an-update-the-mise-lock-or-the-home-layout-is-behind).

## The channel

A machine follows one **channel** of the system image: `stable`, the release, which is what a new machine follows, or `testing`, the candidate of the next stable release, which becomes that release once it has been tried (the same image, signed again with the stable key). It might break: use it for testing only. `quarkos update channel` shows which one this machine follows, and what it runs.

```bash
quarkos update channel            # which channel, which version, what is staged
quarkos update channel testing    # follow the candidate of the next release
quarkos update channel stable     # follow the release again
```

Changing it is `bootc switch` to the other tag of the same image, so the updates of the machine, the daily check and the staging come from that tag from then on. The command asks for the administrator password and for your confirmation (`--yes` skips the question, `--apply` restarts into the image when it is ready), and nothing changes if you say no.

**Going back from `testing` to `stable` can be a step back**, because `testing` is ahead of `stable`: the command says so, with both versions when it can read them. Your files in `/home` and `/var` stay, but software that was upgraded may not like data that a newer one changed. This is at your own risk, as with the streams of Fedora CoreOS.

Following `testing` needs an image that carries the testing key and a policy that accepts it. A machine that does not (an older image) says so, and has to update on `stable` first. Nothing is published on `testing` yet: until the first candidate is cut, the tag does not exist and the switch fails without changing anything.

## Where the images come from

The image is published at **`ghcr.io/htcosta/quarkos`** by the GitHub workflow of the repository, which builds it, scans it, signs it with cosign and then sets the tags. A system made by the installer follows `ghcr.io/htcosta/quarkos:stable` from its first boot (`image.target` in an answers file gives another reference, see [The installer](/build/installer/)).

The machine accepts that repository **only with a valid signature** (`/etc/containers/policy.json`, see [Container images](/security/hardening/)): an unsigned image, an image signed with another key and an image from any other registry are refused. The installer images (`ghcr.io/htcosta/quarkos-installer`) are accepted the same way, with the same key. The tag `testing` of the two repositories is a second channel, for the release that is still being tried (it also accepts images signed with a separate testing key; [The channel](#the-channel)). Archives you load by hand (`run0 bootc switch --transport oci-archive <file>`) and the local image store are accepted, because they are files you chose.

A system that follows something else, for example a lab image named `localhost/quarkos:dev`, is pointed at the registry with one command:

```bash
run0 bootc switch ghcr.io/htcosta/quarkos:stable
```

The pull is checked like every other: the policy comes with the image the machine runs, so an unsigned image is refused. How staging works inside is on [Updates and staging](/build/updates/).

## Firmware

`fwupd` handles UEFI and device firmware from LVFS: `fwupdmgr refresh`, `fwupdmgr get-updates`, `fwupdmgr update`. If `bootloader-update.service` fails because the firmware lacks the Microsoft UEFI CA 2023 key, update the firmware with `fwupdmgr`, see [Troubleshooting](/use/troubleshooting/).

## The recipes

The VPN clients and the password manager command lines that you chose are installed and updated by `quarkos recipes`, not by the image: `quarkos recipes update`, see [Recipes](/use/recipes/). They survive an image update and a rollback.

## The mise tools

Tools in your home folder are separate from the image: `quarkos tools lock --bump` and `mise install`, see [mise tools and provenance](/security/developer-tools/).
