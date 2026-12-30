---
title: "Security key"
description: "Use a YubiKey or any FIDO2 key for the login screen, the lock screen and run0, let USBGuard accept it, and lock the screen when it is unplugged."
---

A hardware security key can stand in for typing your password. Nothing uses one until you ask: the image carries the tools (`pcscd`, `ykman`, `pam_u2f`, `pamu2fcfg`) and a way to set a key up, and every account keeps its password as before.

```bash
quarkos system key               # the key that is plugged in, and what it is used for
quarkos system key enroll        # use it for the login screen, the lock screen and run0
quarkos system key remove        # stop: the password again
quarkos system key usbguard allow
quarkos system key lock on
quarkos system key report        # what the system sees of the key, to paste in a bug report
```

## What a key replaces

With a key set up, the **login screen**, the **lock screen** and **run0** ask for the key's **PIN** and a **touch** instead of the password. The password is not given up:

- With no key plugged in, nothing changes: the password is asked.
- A wrong PIN or a key that is not touched falls through to the password.
- Only the PIN of the key and a touch open anything. A key without its PIN opens nothing, so a lost key is not a way in.

The key never replaces the password for `passwd`, for the disk unlock or for anything else that is not the three places above. This is deliberate: one PAM file, `/usr/lib/pam.d/quarkos-key`, is included first by the login screen, the lock screen and polkit, and `system-auth` is untouched.

The login screen asks for the password field as always. When a key is set up and plugged in, the first thing PAM asks is the key's PIN, so the field turns into "Security key PIN" and says so. Type the PIN and touch the key. **Esc** (or Enter with nothing typed) goes on with the password you already typed: it does not try a PIN, because every wrong PIN counts against the eight tries the key allows.

In a terminal (`run0`) the PIN is asked first as well. To use the password instead of the key, unplug the key. A wrong PIN costs one of its tries and the password prompt follows.

## The lock screen

The lock screen (`quarkos-lock`) works like the login screen: type your password and press Enter; with a key set up and plugged in, the field turns into "Security key PIN" first, so you type the PIN and touch the key. **Esc** (or Enter with nothing typed) goes on with the password, and never sends an empty PIN. This is why quarkos has a lock screen of its own: a locker with one field, like `gtklock` or `swaylock`, would answer the key's PIN prompt with the password, and eight such wrong PINs would block the key. See [the lock screen design](/build/lock-screen/) for how it locks with `ext-session-lock-v1` and runs PAM as you.

## Set up a key

1. **Give the key a PIN**, once: `ykman fido access change-pin`.
2. **`quarkos system key enroll`** with the key plugged in. It asks for the PIN, then a touch, then for the administrator password to write the list of keys (`/etc/u2f_mappings`, public data only). Run it again with a second key: keep that one somewhere else, it is the spare.
3. **`quarkos system key remove`** takes your keys out of the list.

The keys are tied to the name `pam://quarkos` and not to the host name, so renaming the computer does not lose them.

## USBGuard

[USBGuard](/security/usbguard/) blocks a USB device plugged in after the first start when it has a keyboard or HID interface, and a security key has one. Plug the key in and run:

```bash
quarkos system key usbguard allow
```

It writes the rule for this key (its descriptors and serial, not its port) in `/etc/usbguard/rules.d/25-quarkos-key.conf`, a file read before the rule that blocks by interface, adds it to the running rules and allows the key now. Any other key stays blocked. After a firmware update of the key its descriptors change: run the command again. `quarkos system key usbguard forget` takes the rule away.

## Lock when the key is unplugged

```bash
quarkos system key lock on       # with the key plugged in
quarkos system key lock off
```

When that key goes away, the screen is locked (udev runs `quarkos-key-removed`, which asks logind to lock, and the idle handler's swayidle runs `quarkos lock`). A second key of the same make does not lock it when the first has a serial. The setting is in `/etc/quarkos/key.conf`.

## What it does not do yet

The disk unlock with the key, the Brave integration (WebAuthn) and a section in quarkos-control are planned and not built. The physical tests that decide how are in the [tracking issue](https://github.com/htcosta/quarkos/issues/87).
