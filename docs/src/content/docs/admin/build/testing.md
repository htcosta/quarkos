---
title: "Testing in a virtual machine"
description: "The bootrig: boot an image under QEMU/KVM, look at it, run the audit."
sidebar:
  order: 20
---

Plymouth, the greeter, the boot console and SELinux in enforcing mode cannot be judged in a container. The **bootrig** boots a built image under QEMU/KVM with OVMF (UEFI, with or without Secure Boot, the Microsoft keys enrolled as on a laptop) and, when asked, a software TPM 2.0 (`swtpm`), takes
screenshots, types into the guest and runs commands over a serial console.

## The loop

1. Load the image into the **root** podman store (bootc needs it under `/var/lib/containers`).
2. Install it to a sparse disk image with `bootc install to-disk --via-loopback`.
3. Add a test user to the deployment (the image has no sshd).
4. Boot the disk. A monitor socket takes screenshots and key presses; a serial socket runs commands as root in the guest.
5. Run `quarkos-audit` in the guest and read the journal for denials and failures.

The installer ISO is tested the same way: an empty disk, the ISO attached as a USB stick, Secure Boot firmware with the Microsoft keys enrolled (as on a laptop), and the installer driven through the monitor socket with key presses and screenshots: [The installer](/admin/build/installer/). The installed disk is then booted and logged into.

## What the rig can and cannot show

It can show: boot, greeter, sway, SELinux denials, services, the audit, the installer flow, a USB device being blocked and allowed, Secure Boot on and off, and the disk unlock by the TPM (a changed Secure Boot state is made by booting with firmware variables that hold no keys). The software TPM keeps its state between boots, so a key sealed in the live installer is opened by the installed system on the same virtual machine.

It cannot show: real Wi-Fi and Bluetooth, a camera and microphone call, a hardware TPM and a vendor's firmware, Thunderbolt docks, suspend and resume, and the performance of the real CPU. Everything that depends on those is on the
laptop list in [Decisions, tests and open items](/admin/hardening/deferred/).

## A rule that came from experience

Unit tests are not enough. Running the real binary in the rig found bugs that all unit tests missed. Risky or unverifiable changes are written down with the exact test, run in the rig or on the laptop,
and only then move into the image.

## Script tests

`mise run script-test` (`tests/test_scripts.sh`) runs the shell scripts of the image against fake programs and fake folders, without touching the machine: `quarkos-idle` (the arguments swayidle gets, on
mains power and on battery, and the dim and undim steps), `quarkos-os-status` (check, stage, metered connection, `stage=off`, a failed download or check) and `quarkos-update-notify` (one
notification per staged image). The Go tools have their own tests: `mise run control-test` and `mise run installer-test`.

These tests exist because real hardware found two faults that every earlier check had passed: swayidle refused its arguments when an option came after a timeout, and a bash redirection inside
`$(< file)` made the charger state always empty, so a laptop never used its mains settings. A test for each was added; each was checked to fail when the fault is put back.
