---
title: "Browser confinement"
description: "How the browser is cut off from the desktop session it runs in: four sockets it may use and no others, a Wayland socket without a virtual keyboard, a filtered session bus, and no podman."
---

[SELinux](/security/selinux/) stops the browser from reading your files and from planting itself. This
page is about the other wall: the desktop session the browser runs in. A browser that a web page has
fully taken over must not be able to start a program as you, because that program would have the
network and all your files.

Chromium's own sandbox stands in front of a web page, so this is a second wall. It holds for both
browser domains, `brave_t` (Brave) and `quarkos_viewer_t` (`quarkos view`), which the policy calls
`quarkos_browser` together.

## The ways out that are closed

| Way out | What it would give | What closes it |
|---|---|---|
| niri's IPC socket | `niri msg action spawn` runs a command | the socket's label is refused |
| `systemd --user` | a transient unit runs a command | the socket's label is refused |
| a unit file in `$XDG_RUNTIME_DIR/systemd` | the same, a little later | no writes in the runtime folder |
| the session bus | `StartTransientUnit`, and services that start programs | the socket's label is refused, a filtering proxy instead |
| **a virtual keyboard** | Super+space opens a terminal, and the next keys are a command | a Wayland socket that does not offer one |
| screenshots, the clipboard manager | the picture of other windows, copied passwords | the same Wayland socket |
| **podman** | its domain, `container_runtime_t`, may read every file of yours | no way from the browser's domain into it |
| the SSH and GPG agents | a login to your servers, a signature | the socket's label is refused |
| an open terminal (`/dev/pts/N`) | writing into it | the browser cannot open one |

The two in bold are easy to miss. Any ordinary Wayland client of niri may create a virtual keyboard, so
a browser with niri's own socket needs no other hole.

## Four sockets, and no others

All the sockets above are in `$XDG_RUNTIME_DIR` (`/run/user/UID`), with one SELinux label,
`user_tmp_t`. So are the ones the browser needs. A list of forbidden sockets would miss the next
program that puts one there, so the rule is the other way round. `quarkos-brave.cil` refuses the
browser every socket with that label:

```
(deny quarkos_browser user_tmp_t (sock_file (write append create ...)))
```

and `quarkos.te` names the four that it may use. They get a label of their own, `quarkos_browser_ipc_t`:

| Socket | What it is |
|---|---|
| `pipewire-0` | sound, the camera and screen sharing |
| `pulse/native` | sound, for programs that speak PulseAudio |
| `quarkos-brave-wayland` | the browser's own Wayland socket |
| `quarkos-brave-bus` | the browser's own session bus |

The label comes from the name of the socket, or of its folder for `pulse`, at the moment it is made (a
named type transition), so nothing has to be relabelled and there is no moment without it. If a socket is missing its label, the browser
loses that function. It never gains one.

Files follow the same rule: the browser can neither open nor make one in that folder. It may write into
one that it is handed already open, because niri and PipeWire share pictures and sound that way.

The browser's own temporary files and its single-instance socket are in `/tmp`, with another label
(`tmp_t`), and are not affected.

PulseAudio's library keeps a small key file, its cookie, in `~/.config/pulse`, a folder the browser
may not create. The launcher points it (`PULSE_COOKIE`) into Brave's own folder.

## Its own Wayland socket

`quarkos-brave-wayland.service` runs `/usr/libexec/quarkos/brave-wayland` with the session. It asks niri
for a **security context** (`wp_security_context_v1`, the protocol that Flatpak uses) and gives it a new
socket. niri treats every client of that socket as sandboxed and does not offer it the privileged
protocols: the virtual keyboard and pointer, screenshots, the clipboard manager, the session lock,
layers over other windows, the list of windows. Windows, the ordinary clipboard, drag and drop, the
GPU and idle inhibition work as before. Nor can it take all keys for itself: niri would let any window
switch the key bindings off (a virtual machine needs that), and our build refuses it to sandboxed ones. Screen sharing goes through the portal, which asks you.

The program speaks the few protocol messages it needs itself, in Python, so the image needs no extra
package for it.

## A filtered session bus

`quarkos-brave-bus-proxy.service` runs `xdg-dbus-proxy` in front of the session bus. The browser can
call these, and for the browser nothing else is on the bus:

- the portals for files, screen sharing, the camera, settings, idle inhibition and opening a link
  (`org.freedesktop.portal.Desktop`), and shared documents;
- notifications (`org.freedesktop.Notifications`).

The portal service has more than these. Some of the others install a launcher or an autostart entry, so
the proxy names each allowed interface. Brave reads the version of a portal before it uses it, so
reading properties is allowed too: without that it shows a file dialog of its own. The daemon itself also refuses the browser (`connectto` on
`unconfined_dbusd_t`), as a second wall.

The viewer gets no bus. It is pointed at a path that does not exist.

## Starting

`brave-origin` and `quarkos view` start the two services before the browser (they normally run already)
and wait until the sockets are ready. If one cannot start, the browser does not open a window: it
does not fall back to the session's own sockets, and SELinux would refuse it.

## What is left

- **Opening a file or a link in another program.** `org.freedesktop.portal.OpenURI` hands a file to the
  program that is set for its type. It cannot choose the command or its arguments, and nothing in
  `~/inbox` [can be executed](/security/selinux/#nothing-runs-from-inbox). Without it "open the
  downloaded file" would not work.
- **Files with no label of their own.** The rules for the home folder are a list of what is denied, so
  a new type of file there has to be added to it.
- **The kernel and the GPU driver**, which every program with a window talks to.

## How it is tested

The [session test](/build/testing/#the-session-in-the-pipeline) tries every row of the first table on
each image, in a virtual machine: `ci/vm/confine_probe.py` runs once as an ordinary program, which must
reach everything, and once in each browser domain, which must reach its own four sockets only. The
domains take only Brave's binary as their way in, so the probe is a copy of Python with that label;
`runcon -t brave_t -- some-command` fails for that reason alone and proves nothing.

What the browser must still be able to do was tried by hand in a virtual machine, with the rules on and
off: a window, sound, a microphone, sharing a screen, the file dialog, a notification, the clipboard
and `quarkos view`. A camera and a real call need a real computer.

`quarkos check audit` checks the rules, the services and, in the session, the labels of the sockets.

If a function of the browser stops working after an update, these say why:

```bash
journalctl -b | grep 'avc:  denied' | grep -E 'brave_t|quarkos_viewer_t'
systemctl --user status quarkos-brave-wayland quarkos-brave-bus-proxy
```
