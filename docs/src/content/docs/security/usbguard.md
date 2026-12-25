---
title: "USBGuard"
description: "How USB devices are allowed or blocked, what you see when one is blocked, and how to allow it."
---

USBGuard decides, for every USB device, whether the kernel may use it. The default for a device that no rule matches is **block**. The point is a malicious "keyboard", network card or storage device plugged into the machine: it cannot type, route traffic or appear as a disk unless a rule lets it.

## The rules

Rules are read in file name order from `/etc/usbguard/rules.d/` and **the first rule that matches decides**. The rule files are root-only (mode `0600`).

| File | What it does |
|---|---|
| `10-present-devices.conf` | written once, at the first start, by `quarkos-usbguard-init.service` before the daemon starts: every USB device connected at that moment is allowed (a dock, a keyboard, a YubiKey that was plugged in during the install). Without it the daemon would block everything, an external keyboard included |
| `20-quarkos-internal.conf` | `allow with-connect-type "hardwired"`: devices the firmware marks as built in (camera, fingerprint reader, the Bluetooth controller, the card reader, internal hubs). A device in a dock or on a cable is not "hardwired" |
| `25-quarkos-key.conf` | does not exist until you run `quarkos system key usbguard allow` with a security key plugged in: one rule for that key (its id, serial, name, descriptor hash and interfaces, not its port). It sorts before `30`, because a key has a HID interface and `30` blocks those. See [Security key](/use/security-key/) |
| `30-quarkos-storage.conf` | first **blocks** any device that has an interface of a non-storage class (keyboard, network, audio, hub, printer and so on), then **allows** what has a mass-storage interface. A stick that also shows a keyboard stays blocked |
| `90-local.conf` | empty, last: where `usbguard allow-device <id> -p` writes your permanent allow rules |

Anything else is blocked. Storage devices are allowed but **never mounted by themselves**: mounting is your decision (`udisksctl mount`). Delete `30-quarkos-storage.conf` to block sticks too.

The daemon uses the package defaults: `ImplicitPolicyTarget=block`, `PresentDevicePolicy=apply-policy`, `InsertedDevicePolicy=apply-policy`. Members of `wheel` may use the `usbguard` command without root.

The kernel argument `usbcore.authorized_default` is deliberately not set: it would also leave a dock's hub unauthorized while the initramfs asks for the disk passphrase with an external keyboard.

## When a device is blocked

A notification (from mako) names the device and the commands:

```bash
usbguard list-devices -b          # what is blocked, with ids
usbguard allow-device 12          # allow until it is unplugged
usbguard allow-device 12 -p       # allow and remember (writes to 90-local.conf)
```

The notification comes from a small user service, `quarkos-usbguard-notify`, which runs only for members of `wheel` (the login screen's session has no right to talk to the daemon). It reacts to the event that reports the result of the rules, so a stick that is allowed produces no notification.

## Things to know

- **Docks and hubs:** a device behind a blocked hub does not appear at all. Allow the hub first, then the devices behind it.
- **Plugging in before the daemon starts:** the daemon starts late in the boot, and a device plugged in earlier is checked when it starts.
- **`-p` rewrites every rule file** and drops their comments. The rules themselves stay as they are.
- **A phone plugged in by cable** is blocked until you allow it. Tethering over USB is not part of the design: use the phone's Wi-Fi hotspot.
- **External webcams and headsets** are blocked until allowed; the computer's own camera is built in and is not.
- **The install stick** is present at the first start after an install and gets an allow rule in `10-present-devices.conf`. Delete that rule if you do not want it.

`usbguard-notifier` and `usbguard-dbus` are not installed: they pull in cairo, gdk-pixbuf, glycin and fonts (about 40 MB) that the image does not otherwise have.
