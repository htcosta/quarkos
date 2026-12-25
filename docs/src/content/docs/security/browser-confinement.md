---
title: "Browser confinement"
description: "How the browser domains are cut off from the sway IPC socket, the systemd --user manager and the session bus, so a taken-over browser cannot start a command as the unconfined user."
---

:::caution[Draft, awaiting validation in a VM]
The policy compiles and loads cleanly on Fedora 45 (checked in a container: `semodule -i` of all six
modules exits 0, and the `sesearch` queries below return the expected results). What is not yet
verified is the running desktop: that `confine-session-sockets` labels the live sockets, that Brave
keeps its window, sound, camera, screen sharing, portals and notifications through the proxy, and
that the viewer still shows files. The [validation plan](#validation-plan-run-in-a-vm) at the end
lists those steps. This page is the design of record for GitHub issue #97; the running-system claims
hold once that plan has passed.
:::

[SELinux](/security/selinux/) already stops the browser from reaching your files and planting
itself. This page is about the other wall: the desktop session the browser runs in.

## The gap this closes

The browser runs in its own domain (`brave_t`, and `quarkos_viewer_t` for the viewer, together the
attribute `quarkos_browser`). That domain starts from the unconfined user's own rules and takes
things away. What it did not take away was the session's own control channels. A browser process
that a web page has fully taken over could open one of three sockets and, through it, start an
ordinary command in your unconfined domain, which has the network and all your files:

- **The sway IPC socket** (`$SWAYSOCK`). `swaymsg exec <command>` runs any command. The socket sits
  at `$XDG_RUNTIME_DIR/sway-ipc.<uid>.<pid>.sock`.
- **The `systemd --user` manager** (`$XDG_RUNTIME_DIR/systemd/private`). A transient unit
  (`systemctl --user` or a `StartTransientUnit` call) runs any command.
- **The session bus** (`$XDG_RUNTIME_DIR/bus`). `StartTransientUnit` on `org.freedesktop.systemd1`,
  reached over the bus, runs any command, and other bus services can start programs too.

Chromium's own sandbox stands in front of a web page, so this was a second wall with a gap, not an
open door. The gap is what this change closes.

## The hard part: one folder, many sockets

Everything above lives in `$XDG_RUNTIME_DIR` (`/run/user/<uid>`), and so do two sockets the browser
genuinely needs:

- **Wayland** (`$XDG_RUNTIME_DIR/wayland-N`), the display. Without it the browser has no window.
- **PipeWire** (`$XDG_RUNTIME_DIR/pipewire-N`), audio and video. Without it a call has no microphone,
  camera or screen sharing.

On a stock session these sockets share one SELinux label (`user_tmp_t`). A deny written against
that label would take Wayland and PipeWire with it and leave the browser unable to draw or play
sound. So the sockets we want to deny need a label of their own, separate from the ones the browser
keeps.

Connecting to a unix socket needs two things: `write` on the socket's node (the file in the folder),
and `connectto` on the listening process's socket object. The node's label is per socket, so a label
put on one socket does not touch the one next to it. That is the lever this design uses.

## What the change does

### 1. A label of their own for the sway and systemd sockets

A new type, `quarkos_session_ipc_t` (declared in `quarkos.te`), is put on the sway IPC socket and the
`systemd --user` private socket. The label cannot come from a file-context rule: the sway IPC
socket's name carries the compositor's pid, so no fixed path matches it, and the socket exists only
once the session is up. It is applied by hand instead, with `chcon`, by
`/usr/libexec/quarkos/confine-session-sockets`, a short script the sway config runs as an `exec`
line at session start. `chcon` works on the live socket and does not care what the file is called.

`quarkos-brave.cil` then denies the browser the write that connecting needs:

```
(deny quarkos_browser quarkos_session_ipc_t (sock_file (write open append)))
```

Because the label is per socket, the Wayland and PipeWire sockets beside them keep `user_tmp_t`
and the browser still reaches them. The user's own shell (`unconfined_t`) keeps using all of these
sockets: `swaymsg` and `systemctl --user` still work, because `unconfined_t` is allowed the write and
`confine-session-sockets` is allowed to apply and remove the label (see the `allow unconfined_t`
lines in `quarkos.te`).

### 2. A filtering proxy for the session bus

The bus is handled a different way, because the browser has a real need for it: the portals (file
chooser, screen sharing, camera, settings) and desktop notifications all travel over the session
bus. `xdg-dbus-proxy` sits in front:

- `quarkos-brave-bus-proxy.service`, a user service of the graphical session, runs the proxy. It
  connects to the real user bus (`unix:path=%t/bus`) and offers a filtered socket at
  `%t/quarkos-brave-bus`. The filter passes only `org.freedesktop.portal.Desktop`,
  `org.freedesktop.portal.Documents` and `org.freedesktop.Notifications`. Everything else, including
  `org.freedesktop.systemd1`, is dropped.
- `brave-origin` sets `DBUS_SESSION_BUS_ADDRESS` to the proxy socket, so the browser talks to the
  proxy, never the real bus.
- The proxy runs in the user's own unconfined domain (it is started by the user manager, not by the
  browser), so it can still relay to the real bus. Its filtered socket keeps the ordinary runtime
  label, which the browser domain may reach.

A second rule in `quarkos-brave.cil` is the wall behind the proxy: even if a taken-over browser
ignores `DBUS_SESSION_BUS_ADDRESS` and opens the default bus path itself, it cannot connect to the
bus daemon:

```
(deny quarkos_browser unconfined_dbusd_t (unix_stream_socket (connectto)))
```

### 3. The viewer gets no bus at all

`quarkos view` ([the viewer](/security/selinux/#the-viewer)) shows local files only: it needs no
portal and no notifications. `cmd/view` points `DBUS_SESSION_BUS_ADDRESS` at a path that does not
exist, so nothing falls back to the real bus, and the viewer domain is denied the real bus and the
session sockets by the same rules as Brave.

## What the browser still has, and why it is not broken

The denies are narrow on purpose. Every socket the browser touches, and what happens to it:

| Socket | Label after the change | Browser | Why |
|---|---|---|---|
| Wayland display (`wayland-N`) | `user_tmp_t` (unchanged) | keeps it | the window; not relabelled, not denied |
| PipeWire (`pipewire-N`) | `user_tmp_t` (unchanged) | keeps it | sound, camera, screen sharing; not relabelled, not denied |
| The bus proxy socket (`quarkos-brave-bus`) | `user_tmp_t` | keeps it | portals and notifications, filtered |
| sway IPC (`sway-ipc.*.sock`) | `quarkos_session_ipc_t` | denied | `swaymsg exec` runs a command |
| `systemd --user` (`systemd/private`) | `quarkos_session_ipc_t` | denied | a transient unit runs a command |
| real session bus (`bus`) | unchanged | denied (proxy + `connectto`) | `StartTransientUnit` runs a command |

The portals keep working because they are reached over the filtered proxy: the file chooser, screen
sharing and the camera all go through `org.freedesktop.portal.Desktop`, and the picture and sound of
screen sharing and the camera flow over the PipeWire socket, not the bus. Notifications go to
`org.freedesktop.Notifications` (mako). Camera, microphone, sound and screen sharing for Google Meet,
Zoom and Teams in the browser are unaffected.

### Residual: OpenURI

`org.freedesktop.portal.OpenURI` is part of the portal the proxy allows, and it can hand a file to
the registered handler, which is a limited way to start another program. It cannot run an arbitrary
command with attacker-chosen arguments, it opens only the user's configured handler, and the main
source of hostile files (`~/inbox`) is `noexec` by [label](/security/selinux/#nothing-runs-from-inbox).
Removing OpenURI from the filter would stop "open downloaded file" in the browser. It is left in and
noted here rather than silently dropped.

## Deny-list or allow-list?

`quarkos-brave.cil` is a deny-list: `brave_t` starts from the unconfined user's rules and the file
subtracts. The recurring risk is that a new type added to the home folder (as `gconf_home_t` was) is
not on the list and so is reachable by default. An allow-list, where the browser is denied
everything and granted only what it needs, would make a new type denied by default.

**Recommendation: keep the deny-list for now, and do not convert it as part of this change.** A full
allow-list for a browser domain means enumerating every file type, socket, device and capability
Chromium touches across the GPU stack, PipeWire, the portals, fonts, certificates and the dynamic
linker. That is a large, fragile rule set that breaks quietly on a Chromium or Mesa update and is
exactly the work Fedora's `unconfined_t` exists to avoid. The failure mode of a deny-list is a known
hole that an audit check can catch; the failure mode of an incomplete allow-list is a browser that
will not start after an update.

The middle path, which is the better next step: keep the deny-list but make "a new home type slips
through" a checked invariant rather than a thing we remember. `quarkos check audit` already asserts
each specific deny is present. A stronger guard would assert that the browser cannot write any type
with the `user_home_type` / home-content attributes beyond its own (`brave_home_t`, `quarkos_inbox_t`),
with a `sesearch` query in the audit, so a new home type fails the audit the day it appears. That is
tracked separately from this change.

## Validation plan (run in a VM)

Build the image with these changes and boot it. In a desktop session, open a terminal.

**The sockets carry the right labels.**

```bash
stat -c %C "$SWAYSOCK"                               # ...:quarkos_session_ipc_t:...
stat -c %C "$XDG_RUNTIME_DIR/systemd/private"        # ...:quarkos_session_ipc_t:...
stat -c %C "$XDG_RUNTIME_DIR/wayland-1"              # ...:user_tmp_t:... (unchanged)
stat -c %C "$XDG_RUNTIME_DIR/pipewire-0"             # ...:user_tmp_t:... (unchanged)
```

If `wayland-N` or `pipewire-N` has come out as `quarkos_session_ipc_t`, stop: the helper is
relabelling too much and the browser will lose its display or sound. (The helper only ever touches
`$SWAYSOCK` and `systemd/private`, so this should not happen; check it before going further.)

**The policy denies what it should.**

```bash
sesearch -A -s brave_t          -t quarkos_session_ipc_t -c sock_file          # no write/open
sesearch -A -s quarkos_viewer_t -t quarkos_session_ipc_t -c sock_file          # no write/open
sesearch -A -s brave_t          -t unconfined_dbusd_t        -c unix_stream_socket # no connectto
sesearch -A -s brave_t          -t user_tmp_t        -c sock_file          # write still allowed
```

A CIL `deny` is compiled by rewriting the allow rules, so `sesearch` does not show an empty result
for a denied type: it shows an allow line against a `deny_rule_attr_*` attribute with the denied
permissions taken out. For the sway and systemd socket the line must not list `write`, `open` or
`append`; for the bus the `connectto` line must be gone entirely; and the `user_tmp_t` line must
still list `write` (Wayland and PipeWire). The type names matter: on Fedora 45 the runtime sockets
are `user_tmp_t` (not `user_runtime_t`) and the unconfined user's session bus daemon is
`unconfined_dbusd_t` (there is no `session_dbus_t`).

**A browser-domain process is refused, as the real user is not.**

```bash
# as the unconfined user: this works
swaymsg -t get_version >/dev/null && echo "user can reach sway IPC"

# in the browser domain: this must fail with EACCES and log an avc denial
runcon -t quarkos_viewer_t -- swaymsg exec true ; echo "exit=$?"
runcon -t quarkos_viewer_t -- systemctl --user list-units >/dev/null ; echo "exit=$?"
journalctl -b | grep 'avc:  denied' | grep -E 'quarkos_session_ipc_t|unconfined_dbusd_t'
```

Both `runcon` lines must be non-zero and leave a denial in the journal. (`runcon` into a browser
domain is only a test handle; nothing enters these domains this way in normal use.)

**The browser still works.**

- Start Brave with Super+Return. It opens, draws, and plays a video with sound.
- A video call site (Google Meet or a `getUserMedia` test page) can use the microphone, camera and
  screen sharing. The portal picker appears and the shared picture shows.
- A download's "Save as" offers the file chooser (the portal), and a notification from a site
  appears.
- Check the proxy saw no surprises: `journalctl --user -u quarkos-brave-bus-proxy` should show the
  proxy running and no repeated "denied" lines for an interface the browser actually needs. If a
  needed bus name is being dropped, add it to the `--talk=` list in the service.

**The viewer still works.**

```bash
quarkos view ~/inbox            # a picture, a video with sound, and a PDF all display
```

**The audit agrees.**

```bash
quarkos check audit --all | grep -iE 'session|proxy|quarkos_session_ipc'
```

All lines for the new checks must be `OK` (or the one `SKIP` for a non-session shell).

## Files this change touches

- `system_files/usr/share/quarkos/selinux/quarkos.te`: the `quarkos_session_ipc_t` type and the
  `unconfined_t` relabel allows.
- `system_files/usr/share/quarkos/selinux/quarkos-brave.cil`: the two denies.
- `system_files/usr/libexec/quarkos/confine-session-sockets`: the relabel helper.
- `system_files/usr/share/quarkos/sway/config`: the `exec` line that runs the helper.
- `system_files/usr/lib/systemd/user/quarkos-brave-bus-proxy.service`: the filtering proxy.
- `system_files/usr/libexec/quarkos/brave-origin`: points Brave at the proxy.
- `system_files/usr/libexec/quarkos/cmd/view`: gives the viewer no bus.
- `build_files/build.sh`: installs `xdg-dbus-proxy` and enables the proxy service.
- `system_files/usr/libexec/quarkos/cmd/audit`: the regression checks.
