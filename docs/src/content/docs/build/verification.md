---
title: "Verification: quarkos check audit"
description: "What the audit checks, the two ways it runs, how to read its output, and how to add a check."
---

`quarkos check audit` checks that the image does what its documentation says. It is a read-only shell script, shipped in the image as `/usr/libexec/quarkos/cmd/audit`, and it runs in two modes:

| Mode | When | What it checks |
|---|---|---|
| `quarkos check audit --static` | at the end of every image build, and on the image the pipeline pushes (the `audit` stage) | the files of the image: each promised setting exists, is well formed and agrees with the others. A failure fails the build |
| `quarkos check audit` | on a running system, as your user, or with `--root` (it asks for the administrator password itself) for the checks that need root | the live state: the kernel command line, sysctl values, blocked modules, masked units, the firewall table, the resolver, the SELinux mode, the boot files, the service scores. A check that needs root is skipped when you are not root |

`QUARKOS_ROOT=/path` points either mode at another file tree.

## Output

The audit prints a title, a summary of three lines and then only what failed:

```text
Audit                                          the running system

ok 302 passed
! 2 skipped     some need root: quarkos check audit --root
x 1 failed

x /etc/brave/policies/managed/20-quarkos-defaults.json has no NewTabPageLocation
  why   the layout of the home folder and what Brave may reach
  fix   it is a file of the image: change it in the repository and rebuild

next
  quarkos check audit --all    every check, one line each
```

A failure gives its text, why the check exists and how to put it right (on a running system: what changed since the image, `quarkos check etc`; in the image build: the file to change). A skipped check does not apply in this mode or needs more rights. A resolver left in `opportunistic` or `off` mode is a failure, not a skip: the promise of DNS over TLS is broken until `quarkos system dns strict`. When `rpm` cannot read the package database (a host without `rpm`, a tree without a database), the package checks of a section are one skipped line, and no package is reported as absent from a database that was never read. The exit status is 1 when anything failed. Colour is used only on a terminal and is off when `NO_COLOR` is set.

| Option | What it does |
|---|---|
| `--all` | every check, one line each, grouped by section, before the summary |
| `--root` | runs the audit again as root, after asking for the administrator password (a check that needs root is skipped otherwise) |
| `--static` | the files of the image instead of the running system |
| `--plain` | the list that programs read: `  OK`, `  FAIL` or `  SKIP` lines under the section names and a last line `N OK, N FAIL, N SKIP`, without colour. The `audit` stage of the pipeline greps ` 0 FAIL` in it, and `quarkos-control` reads it |

## Where the settings come from

The settings are read from the files that define them: the kernel arguments from `usr/lib/bootc/kargs.d`, the sysctl values from `usr/lib/sysctl.d`, the blocked modules from `usr/lib/modprobe.d`, the masked and disabled units from the lists in `usr/share/quarkos/hardening`. The audit does keep one short list of its own, for the two groups that matter most: the promised kernel arguments and the promised sysctl settings (`MUST_KARGS` and `MUST_SYSCTL` in `cmd/audit`). It fails when a promised entry is not in the file, so deleting a line from the file removes the setting and fails the build instead of making its check disappear. A new setting is added to the file and to that list together; the script test `tests/test_scripts.sh` pins both lists against the real files.

## What it covers

| Section | Checks |
|---|---|
| Kernel arguments, kernel settings, blocked modules | every argument is on the command line, every sysctl value is set, every module is blocked (on a running system `modprobe -c` is asked for each one, and the first install line of a module is the one that counts) |
| Disk unlock and the initramfs | the TPM token plugin and libraries, the Plymouth label plugin and font, and no `lvm`, `mdraid` or `dmraid` dracut module (`lsinitrd -m`) |
| Masked and disabled units | the lists under `usr/share/quarkos/hardening`, and that `pcscd.socket`, `quarkos-os-status.timer`, `quarkos-motd.timer` and `quarkos-setup.service` are enabled |
| Firewall, name resolution, DNS over TLS, time | the input chain's `policy drop` on its own line, the `nftables.service` drop-in that keeps other tables, resolved and NetworkManager settings (no fallback servers, `Domains=~.`, `DNSSEC=allow-downgrade`), three NTS time sources, `minsources 2` and `noclientlog` |
| Home folder layout, accounts | the starting folders, Brave's confinement, the account rules, the values of `faillock` (10 failures, 15 minutes) and `pwquality` (14 characters, root too) |
| mise provenance | the lock file and policy of a new account, `paranoid`, the 7 day release age, no automatic installs, a global list of at most eight tools whether pinned or `latest` |
| Packages | those that must be in the image (Brave and mise among them), and those that must not (ModemManager, firewalld, Xwayland, LVM, mdadm, sudo, a fingerprint stack) |
| Privilege | no setuid or setgid files, `run0` instead of `sudo` |
| SELinux and USBGuard | SELinux enforcing and targeted in `/etc/selinux/config`, and on a running system enforcing now and not turned off on the kernel command line; the quarkos modules and booleans, the USB rules and their service |
| Wi-Fi, backups | iwd instead of wpa_supplicant, NetworkManager leaving the MAC address to iwd, the backup key handling of `quarkos-control` |
| Recipes (`quarkos recipes`) | the tool, its recipes, the update timer and the unit generator are in place; every recipe parses and a recipe with a key names its fingerprint; the Brave extension ids have the shape Brave takes; the VPN clients and password manager command lines are **not** packages of the image; `/var/lib/quarkos/recipes` is labelled executable and, on a running system, belongs to root, and `quarkos recipes verify` finds every installed file as installed ([Recipes](/use/recipes/)) |
| Boot files | the hashes and copies of the kernel and initramfs, the boot entries (an empty folder is a skip, not a pass), Secure Boot, `bootupctl validate` ([Boot integrity](/build/boot-integrity/)) |
| Tools | the five tools from their developers and `tools.lock.json`, the eight Fedora tools (nine packages, with `helix-parsers`) and the two vendor packages (Brave and mise) ([Command-line tools](/build/tools/)) |
| Container image policy | the signature policy for the quarkos image |
| Fresh install | what a first boot needs: tmpfiles entries, labels and folders that must exist |
| Installer results | the keyboard layout the installer writes |
| Initramfs, services, browser, themes, displays | the TPM unlock pieces, the unlock screen, the sandbox scores of the services, the Brave policy files, the theme folders (every theme has its files, its wallpapers and a dark and a light Brave theme) and the wallpaper links, and the DDC/CI brightness setup |

The letters in the section titles (A, B, C, G, H, I, F, J) refer to the entries of the [hardening inventory](/security/hardening/).

## Add a check

Each section is a block of shell that uses four helpers: `ok "text"`, `fail "text"`, `skip "text"` and `section "title"` (the audit keeps the results and prints them at the end; the `why` and the `fix` of a failure come from the title of its section, in `why_of` and `fix_of` at the top of the file). The rules:

- Read the value from its defining file or from the system, never from a literal copy.
- Do not use `cmd | grep -q`. With `pipefail`, a successful match can look like a failure when `grep` closes the pipe. Capture the output first.
- A check that needs root or a running system is guarded (`[ "$STATIC" = 1 ]`, or a test for the right to read) and says `skip` when it cannot run, so one script serves both modes.
- Put the check next to the others of its section. A check for the root of the tree must use `$ROOT`, so `QUARKOS_ROOT` keeps working.
- The `lint` stage reports shellcheck findings for the audit. To see a new check pass, run the image build, or run `quarkos check audit` on a running system (`--all` shows the passing lines too).

## What it does not prove

The audit shows that the configuration is in place and, on a running system, in effect. It knows only what the project promises, so it does not prove that nothing else is wrong. Behaviour that needs a person or hardware (a video call, suspend and resume, a real Wi-Fi network) is outside it ([Testing](/build/testing/)).
