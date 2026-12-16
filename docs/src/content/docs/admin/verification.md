---
title: "Verification: quarkos-audit"
description: "What the audit checks, the two ways it runs, how to read its output, and how to add a check."
sidebar:
  order: 3
---

`quarkos-audit` is the proof that the image does what its documentation says. It is a read-only shell script, shipped in the image (`/usr/bin/quarkos-audit`), run twice:

| Mode | When | What it checks |
|---|---|---|
| `quarkos-audit --static` | at the end of every image build | the files of the image: that each promised setting exists, is well formed and agrees with the others. A failure fails the build |
| `quarkos-audit` | on a running system (as your user, or with `run0` for the checks that need root) | the live state: the kernel command line, sysctl values, blocked modules, masked units, the firewall table, the resolver, the SELinux mode, service scores. A check that needs root is skipped when you are not root |

`QUARKOS_ROOT=/path` points either mode at another file tree.

## Output

One line per check: `OK`, `FAIL` or `SKIP` (a check that does not apply here or needs more rights), grouped by section, and a total at the end. The exit status is 1 when anything failed. The numbers move as checks are added; the current ones are in [Current state](/admin/project/current-state/).

## No second list

The settings are read from the files that define them: the kernel arguments from `kargs.d`, the sysctl values from `sysctl.d`, the blocked modules from `modprobe.d`, the masked and disabled units from the lists under `usr/share/quarkos/hardening`. There is no copy of a setting inside the audit to keep in step. A change in the defining file is checked by the audit with no change to it, and a removed setting makes its check fail until the check is removed too.

## What it covers

Kernel arguments, kernel settings, blocked modules, masked and disabled units, the firewall, name resolution and DNS over TLS, time, the home folder layout and the browser's confinement, mise provenance, accounts, packages that must and must not be in the image, privilege (no setuid files, `run0`), SELinux modules and booleans, USBGuard, Wi-Fi, the quarkos tools and their units, the installer's results, the initramfs (TPM unlock, the unlock screen, the drivers that were left out), the sandbox scores of the services, the browser policy files, the theme files and the wallpaper links.

## Add a check

Each section is a block of shell using four helpers: `ok "text"`, `fail "text"`, `skip "text"` and `section "title"`. Rules:

- read the value from its defining file or from the system, never from a literal copy;
- do not use `cmd | grep -q` (with `pipefail`, a successful match can look like a failure when `grep` closes the pipe); capture the output first;
- a check that needs root or a running system is guarded (`[ "$STATIC" = 1 ]`, or a test for the right to read) and says `skip` when it cannot run, so the same script serves both modes;
- put the check next to the others of its section, and add a line for it in the record of the change ([log](/admin/project/log/)).

## What it does not prove

The audit shows that the configuration is in place and, on a running system, in effect. It does not prove that nothing is wrong: it knows only what the project promised. Behaviour that needs a person or hardware (a video call, suspend and resume, a real Wi-Fi network) is on the [hardware checklist](/admin/hardening/deferred/).
