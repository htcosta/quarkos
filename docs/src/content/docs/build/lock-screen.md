---
title: "Lock screen: quarkos-lock"
description: "A session lock of our own, so the security key works on the lock screen the way it does on the login screen: one shared auth path, two front-ends, a real ext-session-lock surface."
---

`quarkos-lock` is the lock screen: a Wayland session lock of our own, so the security key can unlock
the screen the way it already logs you in. It locks with a real `ext-session-lock-v1` surface and
runs PAM in-process as the user, asking for the key's PIN and the password as separate steps.

`gtklock` stays in the image only as a **fallback**: `quarkos lock` runs `quarkos-lock` first, and
falls back to `gtklock` only on a compositor that does not support `ext-session-lock-v1`, so the
screen always locks.

## Why

On the login screen the key works: `quarkos-greeter` asks for the key's PIN in its own step, tells
that PIN prompt apart from a password prompt, and never sends the password to the key as a PIN. On
the lock screen `gtklock` cannot do that: it has one password field and cannot tell the key's PIN
prompt from a password prompt, so with the key plugged in it would answer the PIN prompt with the
password. That is a wrong PIN, and eight wrong PINs block the key. For that reason the key is left out
of `gtklock`'s PAM stack (see the loop in `build_files/build.sh` that prepends `quarkos-key` to
`greetd` and `polkit-1` but not to `gtklock`). `quarkos-lock` asks for the PIN and the password as
separate steps, like the greeter, so the key works on the lock screen too.

See also the [security key](/use/security-key/) page for what the key does across the three screens.

## Architecture: one shared auth path, two front-ends, zero new daemons

Two screens authenticate a user, and they share one audited decision:

- **The login screen** (`quarkos-greeter`) does not run PAM itself. `greetd`, a separate daemon, runs
  PAM and relays each prompt to the greeter over a socket. `greetd` stays, for login only.
- **The lock screen** (`quarkos-lock`) has no `greetd`: a locker is started inside the user's own
  session. So it runs the PAM conversation itself, as the logged-in user, the way `swaylock` and
  `gtklock` do. No new privileged daemon is added, and nothing runs as root for the unlock.

The one thing both must get right is the key: try the key's PIN, wait for the touch, otherwise fall
through to the password, and never send an empty PIN. That rule lives in exactly one file:

| File | Role |
|---|---|
| `system_files/usr/libexec/quarkos/quarkos_auth.py` | the shared decision: `answer_prompt`, `is_pin_prompt`, `NEED_PIN`, `SKIP_PIN`. No GTK, no socket, no PAM. |
| `system_files/usr/libexec/quarkos/quarkos-greeter` | the login UI. Imports `quarkos_auth`; its `login()` maps each `answer_prompt` result onto a `greetd` message. |
| `system_files/usr/libexec/quarkos/quarkos-lock` | the lock UI. Imports `quarkos_auth`; its `Conversation` maps each `answer_prompt` result onto a PAM response. |

`answer_prompt(is_secret, text, password, pin, notify)` returns one of `("send", response)`,
`("skip", None)` (answer with nothing, so a `sufficient` `pam_u2f` fails and the password stack
follows), `("need_pin", None)` (ask the screen for the PIN first) or `("ack", None)` (info or error
text, nothing to type). An empty or skipped PIN returns `("skip", None)`, never `("send", "")`, so a
PIN is never sent empty. This is the single place that enforces the rule.

The only difference between the two screens is the transport and how they reach the PIN:

- The greeter can stop at the PIN prompt and come back, because `greetd` lets it cancel the session
  and create it again. So `login()` returns `NEED_PIN`, the UI relabels the field to "Security key
  PIN", and the next Enter re-runs the login with the PIN (or `SKIP_PIN` for an empty field or Esc).
- A PAM conversation runs in one `pam_authenticate` call and cannot stop and resume. So the lock
  screen's `Conversation` fetches the PIN inside the conversation: when `answer_prompt` says
  `need_pin`, it calls `get_pin()`, which blocks the worker thread until the field is filled
  (relabelled to "Security key PIN"), then asks `answer_prompt` again with the PIN.

Both reach the same decision through the same function, so there is one auth path to audit and two
UIs over it.

## The lock surface: ext-session-lock-v1 through gtk-session-lock

A real lock must be a session-lock surface, so the compositor guarantees nothing shows behind it and
all input is captured, even if the locker process dies. The protocol for that on wlroots compositors
(sway) is `ext-session-lock-v1`. A plain GTK window is not a lock. A `gtk-layer-shell` overlay is not
a lock either: layer shell is for panels and backgrounds, it does not give the session-lock
guarantee, and a lock built on it can be bypassed. So the surface must speak `ext-session-lock-v1`.

### The library

`quarkos-lock` uses **`gtk-session-lock`**, the GTK 3 library that implements `ext-session-lock-v1`
and lets a normal GTK 3 window be a lock surface. It is the same library `gtklock` is built on, it is
the session-lock counterpart of `gtk-layer-shell`, and it ships GObject Introspection data, so it is
usable straight from Python through `gi`, exactly as the greeter uses GTK 3. This keeps `quarkos-lock`
pure Python and GTK 3, the same stack and look as the greeter, with no C helper and no new package:
`gtk-session-lock` is a dependency of `gtklock`, which is installed, so the library
(`/usr/lib64/libgtk-session-lock.so.0`) and its typelib
(`/usr/lib64/girepository-1.0/GtkSessionLock-0.1.typelib`) are already in the image.

### The API it uses

Confirmed against the installed `GtkSessionLock-0.1` typelib and
`/usr/include/gtk-session-lock/gtk-session-lock.h` (gtk-session-lock 0.2.0 on Fedora 45). `LockApp`
in `quarkos-lock` uses it like this:

- `GtkSessionLock.is_supported()` is checked first. If it is false (not Wayland, or no
  `ext-session-lock-v1`), `quarkos-lock` refuses and `quarkos lock` falls back to `gtklock`.
- `GtkSessionLock.prepare_lock()` returns a `Lock`. The `locked` and `finished` signals are connected
  **before** locking, as the library requires.
- `Lock.lock_lock()` performs the lock. Then, for each monitor, a GTK window is attached with
  `Lock.new_surface(window, monitor)` (the compositor stretches it to cover that output) and shown.
  One of them has the card with the field, the others are a blank covering surface, so nothing shows
  behind the lock on any output.
- The screen counts as locked only once the `locked` signal fires. If `finished` comes first the
  compositor refused the lock. sway does that only when the screen is locked already (the idle
  timeout locked it, and then the computer goes to sleep), so `quarkos lock` reports success and
  adds no second locker.
- On a correct password or key, `Lock.unlock_and_destroy()` ends the lock and the process exits.

### Monitors that come and go

A monitor can be plugged in or go away while the screen is locked: a dock, a cable, a display that
drops out while it is off. `LockApp` follows the display's `monitor-added` and `monitor-removed`
signals: a new monitor gets its surface, and the window of one that went away is destroyed. sway gives
the keyboard to one of the lock windows, and to another one when that window goes away, so there is one
card and it **moves to the window that has the keyboard**. What was typed moves with it. With no
monitor left, the card waits for the next one. Without this, taking away the monitor with the field
would leave a locked screen with nowhere to type.

### A locker that crashes

A crash does not unlock the screen: the compositor keeps it locked, with a red background and nothing
to type into. So the locker runs in a process of its own, and `supervise()` starts another one when it
ends in any other way than an unlock. sway accepts a new locker for a lock whose locker is gone. After
five crashes in a row, each within a minute of its start, it gives up and the screen stays locked.

GTK and `gtk-session-lock` are imported only in the process that actually locks the screen, after the
`--daemonize` fork, so the parent never opens a Wayland connection and the unit tests import the file
with no display present.

## The --daemonize contract

`quarkos lock` is called by `swayidle` with `-w` and `before-sleep` (see
`system_files/usr/libexec/quarkos/idle`), which wait for the screen to be locked before switching the
display off or suspending. So with `--daemonize`, `quarkos-lock` forks: the child starts the locker,
and the parent returns only once the locker reports, over a pipe, that the `locked` signal has fired
(`b"1"`), or once the pipe closes because it could not lock. `gtklock`'s
`--daemonize` behaves the same way, so the fallback keeps the contract.

## How PAM is done

`quarkos-lock` runs PAM in-process as the user, through `libpam` with `ctypes` (see `_libpam_runner`).
It builds a PAM conversation callback whose per-message decision is the shared `Conversation`, calls
`pam_start`, `pam_authenticate` and `pam_end`, and maps the status to a message. Each unlock attempt
runs on a worker thread, so the key's touch and PAM never freeze the compositor.

This works as the user because the image is already set up for it:

- `unix_chkpwd` carries `cap_dac_read_search` (set in `build_files/build.sh`), so `pam_unix` can check
  the password as a normal user. The comment there names the lock screen as a reason it keeps the
  capability.
- `/etc/u2f_mappings` is mode `0644`, root-owned, writable only by root (written by
  `quarkos system key enroll`). It is public data (a key handle and a public key), so `pam_u2f` reads
  it as the user.

### Skipping the key without a wrong PIN

When the field is empty or Esc was pressed, the key is skipped, not answered with an empty PIN. In a
PAM conversation that is a conversation that returns an error for the PIN message (`PAM_CONV_ERR`): the
`sufficient` `pam_u2f` then fails that attempt, and because it is `sufficient` the stack continues to
`pam_unix`, which prompts for the password. The shared `answer_prompt` returns `("skip", None)` for
this, and `Conversation.respond` turns it into a conversation error, never into an empty response.

### The PAM service

`quarkos-lock` authenticates against the PAM service `quarkos-lock`, shipped at
`/usr/lib/pam.d/quarkos-lock` with the key line first, the same shape `build_files/build.sh` gives
`greetd` and `polkit-1`:

```
#%PAM-1.0
auth       include     quarkos-key
auth       substack    system-auth
account    required    pam_nologin.so
account    include     system-auth
```

Only the auth phase runs (a locker checks who is at the keyboard; it does not open a session or
change a password). The file ships ready-made rather than being patched in, so `build_files/build.sh`
asserts its first `auth` line is `quarkos-key`, and `quarkos check audit` checks the same on the
installed system.

## Tests

The decision and the conversation are tested without a compositor and without real authentication:

- `tests/test_auth.py` tests `answer_prompt` directly: a password prompt is answered with the
  password, a PIN prompt is told apart and answered only with the PIN, an empty or skipped PIN
  becomes a skip and is never sent, and info text is acknowledged and shown.
- `tests/test_lock.py` drives the lock screen's `Conversation` and `authenticate` against a fake PAM
  (modes: good, wrong, key, keyskip, keyfail), checking the PIN is never answered with the password,
  the touch message is shown, an empty PIN is never sent, and a key that fails falls through to the
  password. It also drives `supervise()` with lockers that crash, cannot lock or unlock. Only these
  parts are taken out of the file, so no GTK or compositor is needed.
- `tests/test_greeter.py` imports the shared `quarkos_auth` the same way the greeter does, so both
  screens are tested over the one decision.
- `tests/test_scripts.sh` checks the drift guards: `quarkos-lock` tries the key first and `gtklock`
  does not include the key.

All are run by the `test-scripts` stage (`ci/stages/test-scripts.sh`).

## Validation on a real compositor

The surface, the `--daemonize` fork and the `libpam` glue need a real sway session. Confirmed on a
sway session from the image (headless wlroots):

- `GtkSessionLock.is_supported()` is true, and the GI method and signal names (`locked`, `finished`)
  match the installed `GtkSessionLock-0.1` typelib;
- `lock_lock()` plus one `new_surface()` per output raises the lock and the `locked` signal fires;
- `quarkos-lock --daemonize` returns `0` only once the screen is locked, so `swayidle` suspends
  behind a locked screen;
- the card renders with the theme (it reads the theme's `gtklock.css`): the wordmark, the time and
  the date, the user name and the password field;
- with a virtual keyboard and the real `libpam`: the password unlocks, a wrong or an empty one does not;
- the password still unlocks after a monitor went away half way through typing it, after a new one
  came, after all of them went and one came back, and after the locker was killed;
- with a PAM module that asks for a PIN and a touch in place of `pam_u2f`: the PIN unlocks, it is never
  sent empty, and the password is never sent as the PIN.

The [session test](/build/testing/#the-session-in-the-pipeline) repeats the password, the lost monitor
and the crash on every image, in a virtual machine and with its real keyboard.

Left for real hardware: a real key (the PIN step, the touch, and the count of wrong PINs), real
monitors and docks, and suspend and resume.
