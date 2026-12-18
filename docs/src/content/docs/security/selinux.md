---
title: "SELinux"
description: "SELinux is enforcing, with four policy modules of the image, Brave in a confined domain and the Wi-Fi daemon in its own domain."
---

SELinux runs in enforcing mode with Fedora's targeted policy. The image adds four modules, compiled at build time from `/usr/share/quarkos/selinux/` (the sources stay in the image) and loaded with `semodule`. The compiler packages (`selinux-policy-devel` and `make`) are removed again in the same build step. The boolean `deny_ptrace` is on: nobody can ptrace another process, not even root (item F1).

| Module | What it does |
|---|---|
| `quarkos` | The compiled `quarkos.te` and `quarkos.fc`. It holds the domain `brave_t` for the Brave binary (`brave_exec_t`) and the types for its profile (`brave_home_t`) and for `~/downloads` (`quarkos_downloads_t`); the domain `iwd_t` for the Wi-Fi daemon; and a few small rules described below. |
| `quarkos-sockets` | No program can create AF_ALG (the kernel crypto API), CAN, XDP or MCTP sockets. The Bluetooth daemon and `iwd` keep AF_ALG, because BlueZ and iwd do their cryptography through it. These families are built into the Fedora kernel, so a module blacklist cannot remove them; this policy is the only lever. |
| `quarkos-userns` | Programs in the `unconfined_t` and `unconfined_service_t` domains cannot create user namespaces. Brave, the container runtime and containers can. |
| `quarkos-brave` | What `brave_t` may **not** do. |

The `quarkos` module also holds these rules:

- **`iwd_t`.** The Wi-Fi daemon `iwd` has no domain in Fedora's policy (it would run as `unconfined_service_t`). Here it may use the radio (nl80211 and rtnetlink sockets, `/dev/rfkill`), its own state in `/var/lib/iwd` (`iwd_var_lib_t`), the kernel crypto sockets and keyring, the network sysctls it sets for roaming, hotplug events, and talk to NetworkManager over the system bus. Nothing else.
- **Updates that bring new types.** `unconfined_service_t` (the domain of a unit that runs `bootc`) and `initrc_t` (a shell started by a unit) get `capability2 mac_admin`. An update writes the labels of the new image while the running policy is still the old one, and a type the old policy does not know can only be written with `mac_admin`; without it the update fails with `fsetxattr(security.selinux): Invalid argument`. It only concerns labels the policy does not define, and both domains are unconfined anyway.
- **`chronyc` through `run0`.** `run0` starts a command in `unconfined_t`, which Fedora's policy does not let enter `chronyc_exec_t`, and `chronyd_t` may not answer it. Two rules let `run0 chronyc tracking` work.
- **power-profiles-daemon** may read `/etc/passwd`, which it needs to look the user up.

## What Brave cannot do

The browser is the largest piece of code that reads untrusted input all day, so it is the one confined program.

- It cannot read `~/.ssh` or `~/.gnupg`, and it cannot read ordinary files in your home folder (`~/data`, dot files, `~/.kube`, `~/.aws` and so on).
- It cannot plant persistence: no writes to shell startup files, autostart entries, systemd user units, sway settings, `~/.local/bin` or new files in `~`.
- It can read and write `~/downloads`, its own profile and cache (`~/.config/BraveSoftware`, `~/.cache/BraveSoftware`) and the certificate store (`~/.local/share/pki`).

In practice, **files to upload have to be in `~/downloads`**, and a "Save as" elsewhere is refused. Camera, microphone, sound and screen sharing keep working for Google Meet, Zoom in the browser and Teams (the permission prompts per site are Brave's own). An external USB webcam or headset is blocked by [USBGuard](/security/usbguard/) until you allow it.

Brave starts through `/usr/libexec/quarkos/brave-origin`, which sets `GSETTINGS_BACKEND=memory` so that its settings thread does not write into a folder that the policy protects.

## Checking

```bash
ps -eZ | grep brave                       # brave_t
journalctl -b | grep "avc:  denied"       # denials, if something you use is refused
```

A program of yours that needs a user namespace (`bwrap`, `unshare`, headless Chromium or Playwright from mise, Electron apps) fails with "Permission denied" and an `avc: denied { create } ... tclass=user_namespace` line.

Some programs ask for one and carry on without it. The lock screen and the wallpaper program load images through Glycin, which tries to decode them inside a `bwrap` sandbox, is refused, and decodes without one (about two denials per start). The journal carries a "Glycin running without sandbox" warning for each, and there is no setting that silences it. `quarkos-control` lists these denials as **expected** and leaves them out of the "not reviewed" count: they are the policy working. It does the same for AF_ALG socket denials.

`quarkos-audit` checks that the four modules are installed, that none of the image's domains is permissive, and, on a running system, that a user namespace and an AF_ALG socket are refused for your own programs.
