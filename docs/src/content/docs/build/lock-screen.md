---
title: "Lock screen: quarkos-lock"
description: "A session lock of our own, so the security key works on the lock screen the way it does on the login screen: one shared auth path, two front-ends, a real ext-session-lock surface."
---

`quarkos-lock` is the lock screen: a Wayland session lock of our own, so the security key can unlock
the screen the way it already logs you in. It locks with a real `ext-session-lock-v1` surface and
runs PAM in-process as the user. With a key plugged in it asks for the PIN from the start, with the
password one link away.

It is the only locker in the image. niri, the only desktop, always supports
`ext-session-lock-v1`. If the screen could not be locked all the same, `quarkos lock` fails and shows
a notification that stays, so nobody walks away from a screen that is still open.

## Why

On the login screen the key works: `quarkos-greeter` asks for the key's PIN in its own step, tells
that PIN prompt apart from a password prompt, and never sends the password to the key as a PIN. On
the lock screen a stock locker (`gtklock`, `swaylock`) cannot do that: it has one password field and
cannot tell the key's PIN prompt from a password prompt, so with the key plugged in it would answer
the PIN prompt with the password. That is a wrong PIN, and eight wrong PINs block the key.
`quarkos-lock` knows which of the two it is asking for, like the greeter, so the key works
on the lock screen too.

See also the [security key](/use/security-key/) page for what the key does across the three screens.

## Architecture: one shared auth path, two front-ends, zero new daemons

Two screens authenticate a user, and they share one audited decision:

- **The login screen** (`quarkos-greeter`) does not run PAM itself. `greetd`, a separate daemon, runs
  PAM and relays each prompt to the greeter over a socket. `greetd` stays, for login only.
- **The lock screen** (`quarkos-lock`) has no `greetd`: a locker is started inside the user's own
  session. So it runs the PAM conversation itself, as the logged-in user, the way every
  Wayland locker does. No new privileged daemon is added, and nothing runs as root for the unlock.

The things both must get right are the key's: when to ask for its PIN, never to mix up the PIN and
the password, and never to send an empty PIN. Those rules live in exactly one file:

| File | Role |
|---|---|
| `system_files/usr/libexec/quarkos/quarkos_auth.py` | the shared decisions: `answer_prompt`, `is_pin_prompt`, `key_plugged`, `key_enrolled`, `KeyField`. No GTK, no socket, no PAM. |
| `system_files/usr/libexec/quarkos/quarkos-greeter` | the login UI. Imports `quarkos_auth`; its `login()` maps each `answer_prompt` result onto a `greetd` message. |
| `system_files/usr/libexec/quarkos/quarkos-lock` | the lock UI. Imports `quarkos_auth`; its `Conversation` maps each `answer_prompt` result onto a PAM response. |

`answer_prompt(is_secret, text, password, pin, notify)` returns one of `("send", response)`,
`("skip", None)` (answer with nothing, so a `sufficient` `pam_u2f` fails and the password stack
follows), `("need_pin", None)` (ask the screen for the PIN first), `("no_password", None)` (a
password prompt in a login by PIN alone) or `("ack", None)` (info or error text, nothing to type). An
empty or skipped PIN returns `("skip", None)`, never `("send", "")`, so a PIN is never sent empty.

### Asking for the PIN from the start

Both screens look once a second for a key: a `hidraw` device that udev marked `ID_SECURITY_TOKEN`
(`key_plugged`), and a line for the user in `/etc/u2f_mappings` (`key_enrolled`). A key that
[USBGuard](/security/usbguard/) blocks has no such device. `KeyField` holds what the field asks for.
It changes only when the answer to "is there a key for this user" changes, or on the link or Esc:

| What happens | The field asks for |
|---|---|
| a key is there and the field is empty | the PIN |
| a key is plugged in while something is typed | what it asked before; the link appears |
| the link or Esc | the other one, with the field emptied |
| the key is unplugged | the password |

A YubiKey touched while a PIN field waits types a Yubico OTP code and Enter. `is_key_code` (32 or
more modhex letters at the end of the field) keeps it from being sent as a PIN, on both screens.

A login **by PIN alone** carries no password (`password=None`). A login **with the password** while a
key is there passes `SKIP_PIN`, so the key is skipped. When `pam_u2f` asks for a PIN and the screen
had not seen a key, the older two-step way still works: the field changes to "Security key PIN" after
the password was typed.

The difference between the two screens is the transport:

- The greeter talks to `greetd`, which has one PAM service for every login, so a login by PIN alone
  runs the same stack. When the key does not unlock, the password prompt that follows gets no answer:
  `login()` cancels the session. `greetd` lets the stack run on into `pam_unix` then, so
  `pam_faillock` counts one failure, which a successful login clears.
- The lock screen runs PAM itself and picks the service: `quarkos-lock-key`, without a password
  stack, for a login by PIN alone, and `quarkos-lock` for the rest.

## The lock surface: ext-session-lock-v1 through gtk-session-lock

A real lock must be a session-lock surface, so the compositor guarantees nothing shows behind it and
all input is captured, even if the locker process dies. The protocol for that on Wayland compositors
such as niri is `ext-session-lock-v1`. A plain GTK window is not a lock. A `gtk-layer-shell` overlay is not
a lock either: layer shell is for panels and backgrounds, it does not give the session-lock
guarantee, and a lock built on it can be bypassed. So the surface must speak `ext-session-lock-v1`.

### The library

`quarkos-lock` uses **`gtk-session-lock`**, the GTK 3 library that implements `ext-session-lock-v1`
and lets a normal GTK 3 window be a lock surface. It is the session-lock counterpart of `gtk-layer-shell`, and it ships GObject Introspection data, so it is
usable straight from Python through `gi`, exactly as the greeter uses GTK 3. This keeps `quarkos-lock`
pure Python and GTK 3, the same stack and look as the greeter, with no C helper.
`build_files/build.sh` installs it by name, and `quarkos check audit` checks that its typelib
(`/usr/lib64/girepository-1.0/GtkSessionLock-0.1.typelib`) is there.

### The API it uses

Confirmed against the installed `GtkSessionLock-0.1` typelib and
`/usr/include/gtk-session-lock/gtk-session-lock.h` (gtk-session-lock 0.2.0 on Fedora 45). `LockApp`
in `quarkos-lock` uses it like this:

- `GtkSessionLock.is_supported()` is checked first. If it is false (not Wayland, or no
  `ext-session-lock-v1`), `quarkos-lock` refuses rather than
  put up a window that is not a lock.
- `GtkSessionLock.prepare_lock()` returns a `Lock`. The `locked` and `finished` signals are connected
  **before** locking, as the library requires.
- `Lock.lock_lock()` performs the lock. Then, for each monitor, a GTK window is attached with
  `Lock.new_surface(window, monitor)` (the compositor stretches it to cover that output) and shown.
  One of them has the card with the field, the others are a blank covering surface, so nothing shows
  behind the lock on any output.
- The screen counts as locked only once the `locked` signal fires. If `finished` comes first the
  compositor refused the lock. niri does that only when the screen is locked already (the idle
  timeout locked it, and then the computer goes to sleep), so `quarkos lock` reports success and
  adds no second locker.
- On a correct password or key, `Lock.unlock_and_destroy()` ends the lock and the process exits.

### Monitors that come and go

A monitor can be plugged in or go away while the screen is locked: a dock, a cable, a display that
drops out while it is off. `LockApp` follows the display's `monitor-added` and `monitor-removed`
signals: a new monitor gets its surface, and the window of one that went away is destroyed. niri gives
the keyboard to one of the lock windows, and to another one when that window goes away, so there is one
card and it **moves to the window that has the keyboard**. What was typed moves with it. With no
monitor left, the card waits for the next one. Without this, taking away the monitor with the field
would leave a locked screen with nowhere to type.

### A locker that crashes

A crash does not unlock the screen: the compositor keeps it locked, with a red background and nothing
to type into. So the locker runs in a process of its own, and `supervise()` starts another one when it
ends in any other way than an unlock. niri accepts a new locker for a lock whose locker is gone. After
five crashes in a row, each within a minute of its start, it gives up and the screen stays locked.
**Super+Ctrl+l** works on the locked screen and starts a new one.

GTK and `gtk-session-lock` are imported only in the process that actually locks the screen, after the
`--daemonize` fork, so the parent never opens a Wayland connection and the unit tests import the file
with no display present.

## The --daemonize contract

`quarkos lock` is called by `swayidle` with `-w` and `before-sleep` (see
`system_files/usr/libexec/quarkos/idle`), which wait for the screen to be locked before switching the
display off or suspending. So with `--daemonize`, `quarkos-lock` forks: the child starts the locker,
and the parent returns only once the locker reports, over a pipe, that the `locked` signal has fired
(`b"1"`), or once the pipe closes because it could not lock.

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

When the password was chosen, the key is skipped, not answered with an empty PIN. In a
PAM conversation that is a conversation that returns an error for the PIN message (`PAM_CONV_ERR`): the
`sufficient` `pam_u2f` then fails that attempt, and because it is `sufficient` the stack continues to
`pam_unix`, which prompts for the password. The shared `answer_prompt` returns `("skip", None)` for
this, and `Conversation.respond` turns it into a conversation error, never into an empty response.

### The PAM services

`quarkos-lock` has two, both shipped in `/usr/lib/pam.d`. The one for the password has the key line
first, the same shape `build_files/build.sh` gives `greetd` and `polkit-1`:

```
#%PAM-1.0
auth       include     quarkos-key
auth       substack    system-auth
account    required    pam_nologin.so
account    include     system-auth
```

`quarkos-lock-key`, for a login by PIN alone, has the key and then `pam_deny`, so nothing typed for
the key can reach the password and a wrong PIN is not a failed password:

```
#%PAM-1.0
auth       include     quarkos-key
auth       required    pam_deny.so
account    required    pam_nologin.so
account    include     system-auth
```

Only the auth phase runs (a locker checks who is at the keyboard; it does not open a session or
change a password). The files ship ready-made rather than being patched in, so `build_files/build.sh`
asserts their `auth` lines, and `quarkos check audit` checks the same on the installed system.

## Tests

The decision and the conversation are tested without a compositor and without real authentication:

- `tests/test_auth.py` tests `quarkos_auth` directly: a password prompt is answered with the
  password, a PIN prompt is told apart and answered only with the PIN, an empty or skipped PIN
  becomes a skip and is never sent, info text is acknowledged and shown, a plugged and set up key is
  found, and the field changes only as the table above says.
- `tests/test_lock.py` drives the lock screen's `Conversation` and `authenticate` against a fake PAM
  (modes: good, wrong, key, keyskip, keyfail), checking the PIN is never answered with the password,
  the touch message is shown, an empty PIN is never sent, and a key that fails falls through to the
  password. A login by PIN alone uses its own service and never answers a password prompt. It also drives `supervise()` with lockers that crash, cannot lock or unlock. Only these
  parts are taken out of the file, so no GTK or compositor is needed.
- `tests/test_greeter.py` drives the greeter's `login()` against a fake `greetd`, with the shared
  `quarkos_auth`: also that a login by PIN alone cancels at the password prompt.
- `tests/test_scripts.sh` checks the drift guards: `quarkos-lock` tries the key first,
  `quarkos-lock-key` asks the key and nothing else, and
  `quarkos lock` fails and says so when the screen did not lock.

All are run by the `test-scripts` stage (`ci/stages/test-scripts.sh`).

## Validation on a real compositor

The surface, the `--daemonize` fork and the `libpam` glue need a real session. Confirmed on niri, and
the session test of the pipeline locks and unlocks on every release:

- `GtkSessionLock.is_supported()` is true, and the GI method and signal names (`locked`, `finished`)
  match the installed `GtkSessionLock-0.1` typelib;
- `lock_lock()` plus one `new_surface()` per output raises the lock and the `locked` signal fires;
- `quarkos-lock --daemonize` returns `0` only once the screen is locked, so `swayidle` suspends
  behind a locked screen;
- the card renders with the theme (it reads the theme's `gtklock.css`): the time and the date, the
  user name and the password field, and the wordmark floating over the bottom of each screen (a
  `Gtk.Overlay` in every lock window, the card moves between their main children). The hardware key
  of the PIN field is the theme's `key.svg`, and the one of the touch step its `key-touch.svg`, both
  drawn by `design/gen-desktop.py` in the accent colour;
- with a virtual keyboard and the real `libpam`: the password unlocks, a wrong or an empty one does not;
- the password still unlocks after a monitor went away half way through typing it, after a new one
  came, after all of them went and one came back, and after the locker was killed;
- with a PAM module that asks for a PIN and a touch in place of `pam_u2f`: the PIN unlocks, it is never
  sent empty, and the password is never sent as the PIN.

The [session test](/build/testing/#the-session-in-the-pipeline) repeats the password, the unplugged
monitors and the crash on every image, in a virtual machine and with its keyboard. Suspend and resume
was tried there by hand: the screen is locked before the machine sleeps, and the password unlocks it
afterwards.

Left for real hardware: a real key (the PIN field, the link, the touch, and the count of wrong PINs), real
monitors and docks, and the suspend of a real laptop.
