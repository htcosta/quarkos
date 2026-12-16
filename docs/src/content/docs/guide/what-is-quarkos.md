---
title: "What is quarkos"
description: "A small, hardened sway workstation on Fedora bootc: one tool for each job, the whole system built as one image."
sidebar:
  order: 10
---

quarkos is a workstation operating system. It is a **bootc image**: the whole system, from the kernel to the theme of the terminal, is built from one repository into one container image, installed onto the disk and updated as a unit. There is no package manager on the running system, and nothing to repeat by hand after an install.

It is small and it is opinionated. It starts from `quay.io/fedora/fedora-bootc:45` (about 540 packages), removes what a workstation does not need, and ends at about 770 packages: the sway desktop, a browser, a terminal and the hardware support a laptop requires. For each job there is one tool, chosen for you: [How quarkos decides](/guide/philosophy/) lists them all.

## What you get

- **A tiling desktop without a desktop environment.** [sway](https://swaywm.org) with waybar, mako and a lock screen (gtklock), started by `greetd` through a login screen of its own. The keys are in [Key bindings](/guide/using/keys/).
- **One look.** A warm, earth-toned palette (brown-black and paper, clay and fig accents) is carried through the login screen, the wallpaper, the terminal, the editor, the file chooser and this site. Dark and light are one switch away. The design is documented in the [Admin guide](/admin/design/identity/).
- **A hardened base.** An encrypted disk that unlocks with a passphrase or the TPM, kernel arguments and sysctls, a module blacklist, no setuid root helpers, nftables instead of firewalld, DNS over TLS, authenticated time, USBGuard, SELinux enforcing with policy modules of its own, and a Brave browser confined to its own SELinux domain. See [Security](/guide/security/overview/).
- **Developer tools that stay out of the image.** Languages and cloud tools come from [mise](/guide/security/developer-tools/), installed per user from a lock file that records where each tool came from and how it was verified.
- **Hardware that works.** Sound, Wi-Fi, Bluetooth, the camera, Thunderbolt and firmware updates are kept on purpose, see [Hardware](/guide/hardware/).

## What it is not

- **Not a general-purpose distribution.** Every package has to earn its place, and a program that is not in the list is not in the image.
- **Not configurable by choice.** You do not pick a different terminal, firewall or desktop; if you need to, quarkos is the wrong base.

## Status

- quarkos is **pre-release**. The image installs and boots, and passes its own audit, in a virtual machine (QEMU/KVM, with Secure Boot firmware and a software TPM). It has also run on a ThinkPad X220, which has no Secure Boot, so Secure Boot and the TPM unlock are tested only in the virtual machine. The [hardware checklist](/admin/hardening/deferred/) lists what still needs real machines, and reports from yours are welcome.
- There is no image registry and no signing key yet, so an installed system has nothing to follow with `bootc upgrade` (see [Updates](/guide/using/updates/)). Images are built from the repository, see the [Admin guide](/admin/).
- The documentation is in two parts: this **User guide**, and the [Admin guide](/admin/) for people who build, verify and test the image.
