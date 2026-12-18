---
title: "Current state"
description: "What quarkos is made of today, what has been verified, and where the details are."
sidebar:
  order: 5
---

This page is the short, maintained answer to "what is the state of the project". The history is in the [project log](/admin/project/log/) and the [GNOME-era archive](/admin/project/archive-gnome-era/); where they disagree with this page, this page is right.

## The image

| | |
|---|---|
| Base | `quay.io/fedora/fedora-bootc:45`, trimmed |
| Identity | `ID=quarkos`, `ID_LIKE=fedora` (the Fedora release packages are removed and the identity files are written by `build.sh`) |
| Target | ThinkPad-class laptops with UEFI, Intel graphics, Wi-Fi and Bluetooth, ideally with Secure Boot and a TPM 2.0. See the [hardware policy](/guide/hardware/) |
| Package manager | none at runtime: `dnf5`, its repositories and `rpm-ostree` layering are gone; `rpm` stays (the status box and the vulnerability scan read it) |
| Updates | `bootc`, from the registry `ghcr.io/htcosta/quarkos-tst` (machines follow the tag `stable`). `policy.json` rejects everything by default and accepts that repository only with the project's cosign signature. A staging timer runs `bootc upgrade` and the machine never reboots by itself. A machine has not yet been switched to the registry image and seen to stage an update: [the open list](/admin/hardening/deferred/) |
| Build and release | GitHub Actions builds the image, scans it, gates it on High and Critical findings that have a fix, audits it and signs it ([pipeline](/admin/build/pipeline/)). A push to `main` makes a candidate; a release is a tag cut with `mise run release` (version `YYYYMMDD.N`). The first run of the pipeline with this release scheme has not been seen yet |
| Last tested | installed by `quarkos-install` and booted in the VM under Secure Boot firmware with a software TPM: disk unlock by the TPM, by the TPM and a PIN, and by the passphrase (2026-12-15). A ThinkPad X220 (no Secure Boot) has run the image: the full audit on 2026-12-16 gave 316 OK, 0 FAIL, 2 skipped. Nothing with Secure Boot and a TPM has run on real hardware |

## What runs

| Area | What is in the image |
|---|---|
| Boot | GRUB, then **Plymouth** (a script theme with quarkos graphics, drawn through simpledrm first, then on the real display once the driver loads after the unlock: no graphics driver is in the initramfs); the disk unlock screen is part of it (a box with a line saying "TPM PIN" or "Disk passphrase"). The disk unlocks with the passphrase, the TPM and a PIN, or the TPM alone: [Disk unlock](/guide/security/disk-unlock/). If Plymouth cannot draw, the text console wears the quarkos colours in a large font. The initramfs is rebuilt by `build.sh` with `lvm`, `mdraid` and `clevis` left out and the TPM libraries in |
| Login | greetd with `quarkos-greeter` (a small GTK program inside the `cage` kiosk compositor): the wordmark, a user name field, a password field. It starts `quarkos-sway-session` |
| Session | sway, with the bar (waybar: workspaces, clock, one entry per installed VPN client, battery, the control center button), mako, gtklock (`quarkos-lock`) and `quarkos-idle`. Xwayland is disabled and its package removed |
| Terminal and shell | kitty, zsh and the command-line tools ([Command-line tools](/admin/build/tools/)): atuin, btop, eza, fd, fzf, lazygit, restic, ripgrep and yq are Fedora packages; starship, age, grype and betterleaks come from their developers' releases, verified before the build. The 1Password CLI (`op`) and the VPN clients come from their vendors' repositories. No tmux: kitty has the panes and tabs on the same Alt keys |
| Editor and files | Helix (Fedora package), Yazi (from its developer's release), and the image's own file chooser portal |
| Browser | Brave Origin, confined in the SELinux domain `brave_t`, with a managed policy that installs the quarkos theme, dark and light (the theme switch swaps the policy after asking for the administrator password) |
| Network | NetworkManager with iwd as the Wi-Fi backend, nftables, systemd-resolved with DNS over TLS, chrony with NTS. The VPN clients NetBird and Twingate are in the image (packages from their vendors' repositories, enabled, idle until you log in), with a bar entry each |
| Tools | `quarkos-control` / `qctl` (Go: all 15 sections of the design: dashboard, Wi-Fi, Bluetooth, network, firewall, traffic, sound, displays, power, security, SELinux, logs, hardware, updates, backup), the MOTD status box, `quarkos-audit`, `quarkos-mise`, `quarkos-dns`, `quarkos-home`, `quarkos-theme-switch`, `quarkos-wallpaper`, `quarkos-tpm`, `trash-it` |
| User tools | mise installs languages and cloud tools per user from a lock file, checked against a provenance policy |
| Hardening | kernel arguments and sysctls, a 738-module blacklist, no setuid, four SELinux modules, USBGuard, masked units and sockets, crypto policy: [overview](/guide/security/overview/) |
| Design | one palette in `design/earth.py`, every theme file and this site generated from it: [identity](/admin/design/identity/) |
| Install | `quarkos-install`, our own full-screen installer on a live ISO (UEFI, Secure Boot, encrypted btrfs, one account): [Install](/guide/install/), [The installer](/admin/build/installer/) |

## Decisions that still hold

- **The OS does not set up your home.** Starting configs come from `/etc/skel` when the account is created; after that the files are yours and only `quarkos-theme-switch --update-themes` refreshes the theme files, on request.
- **Languages and project tools are yours, not the image's.** The image carries only the command-line tools of the [list](/admin/build/tools/): ten from Fedora's packages, five from their developers' releases where Fedora lacks the tool or is too far behind, and NetBird, Twingate and the 1Password CLI from their vendors' repositories.
- **Nothing untested goes into the image.** Unsure items are tracked in [Decisions, tests and open items](/admin/hardening/deferred/) with the exact test.
- **Hardware is never trimmed**, with two exceptions decided by the maintainer (the modem stack and the fingerprint stack): [hardware policy](/guide/hardware/).
- **Administration is `run0`.** There is no sudo.
- **No GNOME, no Flatpak, no toolbox.** The GNOME image (Aurora) is a separate repository and is history now.
- **Text style of this documentation:** no em-dashes, say what is verified and how.

## What is open

The full list, with the tests, is in [Decisions, tests and open items](/admin/hardening/deferred/). In short:

- the laptop checklist, and the installer on real hardware (it has run end to end in the VM only);
- the held-back items: network sysctls, IOMMU, 9p, the NetworkManager sandbox;
- switching a machine to the registry image and seeing the staging timer fetch a newer one;
- a full pipeline run with the release-by-tag scheme;
- **not yet seen:** the pipeline's image gate (the vulnerability scan) on the Fedora packages of the command-line tools, and NetBird and Twingate running on a booted image. The image builds and its audit passes (built locally on 2026-12-18).

## Where to find things

| You want | Go to |
|---|---|
| How to install and what to do first | [Install](/guide/install/), [First steps](/guide/first-steps/), [Boot and login](/guide/using/boot-and-login/) |
| Something does not work | [Troubleshooting](/guide/using/troubleshooting/) |
| How updates work | [Updates](/guide/using/updates/) |
| What a key or command does | [Key bindings](/guide/using/keys/), [Commands](/guide/using/commands/) |
| Why a hardening choice was made, and what is tested | [Hardening overview](/guide/security/overview/), [VM test record](/admin/hardening/test-record/) |
| How to build and test | [Building](/admin/build/building/), [VM testing](/admin/build/testing/) |
| What happened and when | [Project log](/admin/project/log/) |
