---
title: "User guide"
description: "How to install and use quarkos: what it offers, why it is built the way it is, and how to do everyday things."
sidebar:
  order: 1
---

This is the guide for people who use quarkos. It explains what quarkos is, the thinking behind it, how to install it, and how to do the everyday things: log in, start programs, switch the theme, update the system, fix a problem.

If you build the image, test it, or change how it is made, read the [Admin guide](/admin/) instead.

## What quarkos is, in four lines

- A small, hardened Linux workstation with a tiling desktop (sway), installed from one image and updated as one unit.
- **One tool for each job**, chosen for you, instead of a choice of five. [Philosophy](/guide/philosophy/) lists them and says why.
- **Secure by default**: an encrypted disk, Secure Boot, SELinux enforcing, a firewall, DNS over TLS, a confined browser. None of it is an option you turn on.
- Developer tools stay out of the system and come per user, from a lock file ([Developer tools](/guide/security/developer-tools/)).

## What you need

| | |
|---|---|
| Computer | x86-64 with UEFI. Secure Boot and a TPM 2.0 are used when present and not required |
| Memory | 2 GiB at least for the installer; more for a comfortable desktop |
| Disk | at least 18 GiB; it is erased completely and encrypted (the installer sets up the whole disk, there are no other layouts) |
| Graphics | Intel is tested. AMD and NVIDIA (open driver only) are in the image and not yet tried on that hardware: see [Hardware](/guide/hardware/) |
| Network | not needed to install (the image is on the installer medium); needed afterwards for updates |

## Where to start

1. [What is quarkos](/guide/what-is-quarkos/) and [Philosophy](/guide/philosophy/): what you get and why.
2. [Install](/guide/install/), then [First steps](/guide/first-steps/).
3. [Using quarkos](/guide/using/boot-and-login/): boot and login, keys, programs, commands, the control center, themes, updates and troubleshooting.
4. [Security](/guide/security/overview/): what protects you and what each protection costs you.
5. [Hardware](/guide/hardware/): what is supported, and what was removed on purpose.
