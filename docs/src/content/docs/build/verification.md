---
title: "Verification: quarkos-audit"
description: "What the audit checks, the two ways it runs, how to read its output, and how to add a check."
---

`quarkos-audit` checks that the image does what its documentation says. It is a read-only shell script, shipped in the image as `/usr/bin/quarkos-audit`, and it runs in two modes:

| Mode | When | What it checks |
|---|---|---|
| `quarkos-audit --static` | at the end of every image build, and on the image the pipeline pushes (the `audit` stage) | the files of the image: each promised setting exists, is well formed and agrees with the others. A failure fails the build |
| `quarkos-audit` | on a running system, as your user, or with `run0` for the checks that need root | the live state: the kernel command line, sysctl values, blocked modules, masked units, the firewall table, the resolver, the SELinux mode, the boot files, the service scores. A check that needs root is skipped when you are not root |

`QUARKOS_ROOT=/path` points either mode at another file tree.

## Output

One line per check, grouped by section: `OK`, `FAIL`, or `SKIP` for a check that does not apply in this mode or needs more rights. The last line is the total, in the form `N OK, N FAIL, N SKIP`. The exit status is 1 when anything failed. Colour is used only on a terminal and is off when `NO_COLOR` is set.

## No second list

The settings are read from the files that define them: the kernel arguments from `usr/lib/bootc/kargs.d`, the sysctl values from `usr/lib/sysctl.d`, the blocked modules from `usr/lib/modprobe.d`, the masked and disabled units from the lists in `usr/share/quarkos/hardening`. There is no copy of a setting inside the audit to keep in step. A change in the defining file is checked with no change to the audit, and a removed setting makes its check fail until the check is removed too.

## What it covers

| Section | Checks |
|---|---|
| Kernel arguments, kernel settings, blocked modules | every argument is on the command line, every sysctl value is set, every module is blocked |
| Masked and disabled units | the lists under `usr/share/quarkos/hardening` |
| Firewall, name resolution, DNS over TLS, time | the nftables ruleset, resolved and NetworkManager settings, the NTS time sources |
| Home folder layout, accounts | the starting folders, Brave's confinement, the account rules |
| mise provenance | the lock file and policy of a new account |
| Packages | those that must be in the image, and those that must not (ModemManager, firewalld, Xwayland, LVM, mdadm, sudo, a fingerprint stack) |
| Privilege | no setuid or setgid files, `run0` instead of `sudo` |
| SELinux and USBGuard | the quarkos modules and booleans, the USB rules and their service |
| Wi-Fi, backups | iwd instead of wpa_supplicant, the backup key handling of `quarkos-control` |
| Recipes (`quarkos-recipes`) | the tool, its recipes, the update timer and the unit generator are in place; every recipe parses and a recipe with a key names its fingerprint; the Brave extension ids have the shape Brave takes; the VPN clients and password manager command lines are **not** packages of the image; `/var/lib/quarkos/recipes` is labelled executable and, on a running system, belongs to root, and `quarkos-recipes verify` finds every installed file as installed ([Recipes](/use/recipes/)) |
| Boot files | the hashes and copies of the kernel and initramfs, the boot entries, Secure Boot, `bootupctl validate` ([Boot integrity](/build/boot-integrity/)) |
| Tools | the five tools from their developers and `tools.lock.json`, the ten Fedora packages and the two vendor packages (Brave and mise) ([Command-line tools](/build/tools/)) |
| Container image policy | the signature policy for the quarkos image |
| Fresh install | what a first boot needs: tmpfiles entries, labels and folders that must exist |
| Installer results | the keyboard layout the installer writes |
| Initramfs, services, browser, themes, displays | the TPM unlock pieces, the unlock screen, the sandbox scores of the services, the Brave policy files, the theme folders (every theme has its files, its wallpapers and a dark and a light Brave theme) and the wallpaper links, and the DDC/CI brightness setup |

The letters in the section titles (A, B, C, G, H, I, F, J) refer to the entries of the [hardening inventory](/security/hardening/).

## Add a check

Each section is a block of shell that uses four helpers: `ok "text"`, `fail "text"`, `skip "text"` and `section "title"`. The rules:

- Read the value from its defining file or from the system, never from a literal copy.
- Do not use `cmd | grep -q`. With `pipefail`, a successful match can look like a failure when `grep` closes the pipe. Capture the output first.
- A check that needs root or a running system is guarded (`[ "$STATIC" = 1 ]`, or a test for the right to read) and says `skip` when it cannot run, so one script serves both modes.
- Put the check next to the others of its section. A check for the root of the tree must use `$ROOT`, so `QUARKOS_ROOT` keeps working.
- The `lint` stage reports shellcheck findings for the audit. To see a new check pass, run the image build, or run `quarkos-audit` on a running system.

## What it does not prove

The audit shows that the configuration is in place and, on a running system, in effect. It knows only what the project promises, so it does not prove that nothing else is wrong. Behaviour that needs a person or hardware (a video call, suspend and resume, a real Wi-Fi network) is outside it ([Testing](/build/testing/)).
