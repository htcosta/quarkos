---
title: "SELinux"
description: "SELinux is enforcing, with six policy modules of the image, Brave in a confined domain, a viewer domain with no network, no program run from the inbox folder and the Wi-Fi daemon in its own domain."
---

SELinux runs in enforcing mode with Fedora's targeted policy. The image adds six modules, compiled at build time from `/usr/share/quarkos/selinux/` (the sources stay in the image) and loaded with `semodule`. The compiler packages (`selinux-policy-devel` and `make`) are removed again in the same build step. The boolean `deny_ptrace` is on: nobody can ptrace another process, not even root (item F1).

| Module | What it does |
|---|---|
| `quarkos` | The compiled `quarkos.te` and `quarkos.fc`. It holds the domain `brave_t` for the Brave binary (`brave_exec_t`) and the types for its profile (`brave_home_t`) and for `~/inbox` (`quarkos_inbox_t`); the domains `quarkos_onepassword_t` (the [1Password app](/use/addons/#the-1password-app)) and `quarkos_addonapp_t` (other [apps of add-ons that need a user namespace](/use/addons/#apps-that-need-a-user-namespace)), which like Brave may create one and start Brave in `brave_t`; the domain `iwd_t` for the Wi-Fi daemon; and a few small rules described below. |
| `quarkos-sockets` | No program can create AF_ALG (the kernel crypto API), CAN, XDP or MCTP sockets. The Bluetooth daemon and `iwd` keep AF_ALG, because BlueZ and iwd do their cryptography through it. These families are built into the Fedora kernel, so a module blacklist cannot remove them; this policy is the only lever. |
| `quarkos-userns` | Programs in the `unconfined_t` and `unconfined_service_t` domains cannot create user namespaces. Brave, the container runtime and containers can. It also keeps the domain of add-on apps closed, and lets only the label service of the add-ons give a file the label of such an app. |
| `quarkos-brave` | What `brave_t` may **not** do. |
| `quarkos-permissive` | Only systemd can start a program in a permissive domain. Fedora marks some domains permissive while their rules are new, and in those no rule is enforced. The image build writes this module from the list in the policy it ships (`permissive-deny.py`). |
| `quarkos-inbox` | No program can execute a file in `~/inbox`, run it or load it as code. See below. |
| `quarkos-viewer` | What the viewer domain `quarkos_viewer_t` may **not** do: no network, no writes to `~/inbox`, no camera. See below. |

The `quarkos` module also holds these rules:

- **`iwd_t`.** The Wi-Fi daemon `iwd` has no domain in Fedora's policy (it would run as `unconfined_service_t`). Here it may use the radio (nl80211 and rtnetlink sockets, `/dev/rfkill`), its own state in `/var/lib/iwd` (`iwd_var_lib_t`), the kernel crypto sockets and keyring, the network sysctls it sets for roaming, hotplug events, and talk to NetworkManager over the system bus. Nothing else.
- **Updates that bring new types.** `unconfined_service_t` (the domain of a unit that runs `bootc`) and `initrc_t` (a shell started by a unit) get `capability2 mac_admin`. An update writes the labels of the new image while the running policy is still the old one, and a type the old policy does not know can only be written with `mac_admin`; without it the update fails with `fsetxattr(security.selinux): Invalid argument`. It only concerns labels the policy does not define, and both domains are unconfined anyway.
- **Commands through `run0`.** `run0` starts a command in `unconfined_t`, and Fedora's policy does not let that domain enter the executable types of the commands that have one of their own (`journalctl_exec_t`, `dmesg_exec_t`, `semanage_exec_t`, `chronyc_exec_t` and others): the command fails with "Permission denied" (the unit with status 203) and prints nothing, as `run0 journalctl` did. One rule lets `unconfined_t` enter any executable type (the entrypoint permission). A second one lets `chronyd_t` answer `chronyc`, so `run0 chronyc tracking` works too.
- **power-profiles-daemon** may read `/etc/passwd`, which it needs to look the user up.
- **`bootupd_t`**, the domain of `bootupctl` (the boot loader update at every boot, and `bootupctl validate`, which the audit's boot files check runs), is permissive in Fedora's policy and was missing a few rules, so each run logged denials: reading `/sysroot/.bootc-aleph.json`, the file bootc writes at install time, after the labels are applied, so it is `default_t` on every machine (a file context rule would not reach a fresh install, so `bootupd_t` may read `default_t` files instead), and mounting and unmounting the EFI partition on a scratch folder in `/tmp`. The rules are in `quarkos.te`, exactly for those operations. The domain stays permissive, so a new denial of `bootupd_t` is still logged and still shows in the release report.

## Nothing runs from `~/inbox`

`~/inbox` is where files from the outside land: what Brave saves and whatever else you put there. Its files carry their own label, `quarkos_inbox_t`, and `quarkos-inbox` takes away the permission to execute that label from every domain, yours (`unconfined_t`), root's `run0` and Brave included. A downloaded binary, or a script you made executable with `chmod +x`, fails with "Permission denied" when you start it from there. A shared library is refused too (a library is loaded as code). It does the job of a `noexec` mount without a separate partition: a mount option needs a mount point of its own, and the home folder is one file system.

- **Reading, writing, deleting, moving are unchanged.** Brave, viewers and editors work as before.
- **A script is not stopped when you run it through its interpreter:** `sh file.sh` and `python3 file.py` only read the file. The rule stops programs, not text you feed to an interpreter.
- **To run something you downloaded, copy it out first.** `cp ~/inbox/tool ~/.local/bin/` gives the copy the label of the folder it lands in, and from there it runs. Moving it with `mv` inside the same file system keeps the old label: use `cp`, or relabel with `restorecon`.
- **The rule is tied to the folder's label.** A folder you make with another name is not covered, and neither is a file somewhere else.

## The viewer

`quarkos view` ([Files](/use/files/#viewing-images-videos-and-pdfs)) shows the files you trust the least: what arrived from the outside. It runs the same browser binary in its own domain, `quarkos_viewer_t`, which `runcon` enters; nothing enters it by itself. The viewer gets every denial of Brave (no keys, no ordinary files of the home folder, no persistence) and three more:

- **No network.** It cannot create a TCP, UDP, raw or packet socket. A PDF, an SVG or a video that asks for a remote picture, a font or a script gets nothing, and nothing can be sent out. The unix sockets (Wayland, PipeWire, its own processes) work.
- **`~/inbox` is read only.** It cannot change, replace, delete or add a file there.
- **No camera.** Sound stays.

`quarkos view` also points the browser at a proxy that does not exist and deletes the profile when the window closes. The SELinux rule is the lock that does not depend on those flags: a file that took over the renderer still has no way out.

## What Brave cannot do

The browser is the largest piece of code that reads untrusted input all day, so it is the one confined program.

- It cannot read `~/.ssh` or `~/.gnupg`, and it cannot read ordinary files in your home folder (`~/data`, dot files, `~/.kube`, `~/.aws` and so on).
- It cannot plant persistence: no writes to shell startup files, autostart entries, systemd user units, sway settings, `~/.local` or `~/.local/bin` (both `gconf_home_t`), or new files in `~`.
- It can read and write `~/inbox`, its own profile and cache (`~/.config/BraveSoftware`, `~/.cache/BraveSoftware`) and the certificate store (`~/.local/share/pki`).

In practice, **files to upload have to be in `~/inbox`**, and a "Save as" elsewhere is refused. Camera, microphone, sound and screen sharing keep working for Google Meet, Zoom in the browser and Teams (the permission prompts per site are Brave's own). An external USB webcam or headset is blocked by [USBGuard](/security/usbguard/) until you allow it.

### Cut off from the desktop session

A browser that is fully taken over must not start a program in your ordinary domain either, which has the network and your files. So it is cut off from the session it runs in ([Browser confinement](/security/browser-confinement/) has the whole design):

- It may use four sockets of the session: the sound (two), a Wayland socket of its own and a D-Bus proxy of its own. Every other one is refused: sway's IPC, `systemd --user`, the session bus, the SSH and GPG agents.
- Its Wayland socket offers no virtual keyboard and no screenshots, and its bus passes only the portals and the notifications. The viewer gets no bus at all.
- It cannot start podman, whose domain may read every file.

Brave starts through `/usr/libexec/quarkos/brave-origin`, which points it at those sockets and sets `GSETTINGS_BACKEND=memory`, so that its settings thread does not write into a folder that the policy protects.

## Checking

```bash
ps -eZ | grep brave                       # brave_t
journalctl -b | grep "avc:  denied"       # denials, if something you use is refused
```

A program of yours that needs a user namespace (`bwrap`, `unshare`, headless Chromium or Playwright from mise, other Electron apps) fails with "Permission denied" and an `avc: denied { create } ... tclass=user_namespace` line.

Some programs ask for one and carry on without it. The lock screen and the wallpaper program load images through Glycin, which tries to decode them inside a `bwrap` sandbox, is refused, and decodes without one (about two denials per start). The journal carries a "Glycin running without sandbox" warning for each, and there is no setting that silences it. `quarkos-control` lists these denials as **expected** and leaves them out of the "not reviewed" count: they are the policy working. It does the same for AF_ALG socket denials.

`quarkos check audit` checks that the six modules are installed, that none of the image's domains is permissive, and, on a running system, that a user namespace and an AF_ALG socket are refused for your own programs.
