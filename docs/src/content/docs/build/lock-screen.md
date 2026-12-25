---
title: "Lock screen: quarkos-lock"
description: "The design of a session lock of our own, so the security key works on the lock screen the way it does on the login screen: one shared auth path, two front-ends, a real ext-session-lock surface."
---

This is the design and the state of `quarkos-lock`, a Wayland session lock of our own. It exists so
the security key can unlock the screen the way it already logs you in. It is **not the lock screen
yet**: the lock screen is still stock `gtklock`, and stays `gtklock` until `quarkos-lock` is proven
on real hardware and in the VM. Nothing here is wired into the build or replaces `gtklock`.

## Why

On the login screen the key works: `quarkos-greeter` asks for the key's PIN in its own step, tells
that PIN prompt apart from a password prompt, and never sends the password to the key as a PIN. On
the lock screen it does not: `gtklock` has one password field and cannot tell the key's PIN prompt
from a password prompt, so with the key plugged in it would answer the PIN prompt with the password.
That is a wrong PIN, and eight wrong PINs block the key. For that reason the key was deliberately left
out of `gtklock`'s PAM stack (see the loop in `build_files/build.sh` that prepends `quarkos-key` to
`greetd` and `polkit-1` but not to `gtklock`). `quarkos-lock` asks for the PIN and the password as
separate steps, like the greeter, so the key can go back on the lock screen.

See also the [security key](/use/security-key/) page for what the key does across the three screens.

## Architecture: one shared auth path, two front-ends, zero new daemons

Two screens authenticate a user, and they now share one audited decision:

- **The login screen** (`quarkos-greeter`) does not run PAM itself. `greetd`, a separate daemon, runs
  PAM and relays each prompt to the greeter over a socket. `greetd` stays, for login only. We are not
  replacing it.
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
  `need_pin`, it calls `get_pin()`, which on the real screen blocks the worker thread until the field
  is filled (relabelled to "Security key PIN"), then asks `answer_prompt` again with the PIN.

Both reach the same decision through the same function, so there is one auth path to audit and two
UIs over it.

## The lock surface: ext-session-lock-v1 through gtk-session-lock

A real lock must be a session-lock surface, so the compositor guarantees nothing shows behind it and
all input is captured, even if the locker process dies. The protocol for that on wlroots compositors
(sway) is `ext-session-lock-v1`. A plain GTK window is not a lock. A `gtk-layer-shell` overlay is not
a lock either: layer shell is for panels and backgrounds, it does not give the session-lock
guarantee, and a lock built on it can be bypassed. So the surface must speak `ext-session-lock-v1`.

### The decision

Use **`gtk-session-lock`**, the GTK 3 library that implements `ext-session-lock-v1` and lets a normal
GTK 3 window be a lock surface. It is the same library `gtklock` is built on. It is the counterpart
for session lock of what `gtk-layer-shell` is for layer shell, and it ships GObject Introspection
data, so it is usable straight from Python through `gi`, exactly as the greeter already uses GTK 3.

This keeps `quarkos-lock` pure Python and GTK 3, the same stack as the greeter, with the same look.
No C helper and no new library are needed.

### Evidence it is on Fedora 45 and already in the image

- The Fedora package `gtk-session-lock` ships both the shared library
  `/usr/lib64/libgtk-session-lock.so.0` and the introspection typelib
  `/usr/lib64/girepository-1.0/GtkSessionLock-0.1.typelib`. The typelib is what `gi` loads, so
  `gi.require_version("GtkSessionLock", "0.1"); from gi.repository import GtkSessionLock` works with
  the `python3-gobject-base` that is already installed.
- `gtk-session-lock` is a dependency of `gtklock`, and `gtklock` is installed (`build_files/build.sh`,
  the `dnf5 install` of the sway desktop). So the library and its typelib are already in the image.
  Adding `quarkos-lock` needs no new package.

### Options considered and rejected

- **`gtk-layer-shell`**: wrong protocol (layer shell, not session lock). Not a real lock, and not
  installed anyway.
- **`pywayland` and `pycairo`, driving `ext-session-lock-v1` directly**: `python3-pywayland` is
  packaged on Fedora 45 and can scan the protocol XML, so a pure-Python locker without GTK is
  possible. But it means reimplementing all of the rendering by hand (no GTK widgets) for a
  security-critical screen. `gtk-session-lock` gives the same protocol with the greeter's GTK stack,
  so this is not needed.
- **A small C helper**: not needed, because the GI binding exists. It would only be the fallback if
  no Python path existed.

## How PAM is done

`quarkos-lock` runs PAM in-process as the user, through `libpam` with `ctypes` (see `_libpam_runner`
in `quarkos-lock`). It builds a PAM conversation callback whose per-message decision is the shared
`Conversation`, calls `pam_start`, `pam_authenticate` and `pam_end`, and maps the status to a message.

This works as the user because the image is already set up for it:

- `unix_chkpwd` carries `cap_dac_read_search` (set in `build_files/build.sh`), so `pam_unix` can check
  the password as a normal user. The comment there already names the lock screen as a reason this
  helper keeps its capability.
- `/etc/u2f_mappings` is mode `0644`, root-owned, writable only by root (written by
  `quarkos system key enroll`, checked by `quarkos check audit`). It is public data (a key handle and
  a public key), so `pam_u2f` can read it as the user. The `quarkos system key` text already says the
  lock screen reads the list.

### Skipping the key without a wrong PIN

When the field is empty or Esc was pressed, the key must be skipped, not answered with an empty PIN.
Over `greetd` that is a response with no text. In a PAM conversation it is a conversation that returns
an error for the PIN message (`PAM_CONV_ERR`): the `sufficient` `pam_u2f` then fails that attempt, and
because it is `sufficient` the stack continues to `pam_unix`, which prompts for the password. The
shared `answer_prompt` returns `("skip", None)` for this, and `Conversation.respond` turns it into a
conversation error, never into an empty response string.

### The PAM service it needs (not shipped yet)

`quarkos-lock` authenticates against the PAM service `quarkos-lock`. That service file is **not
shipped** while `gtklock` is still the locker. When `quarkos-lock` is adopted, it needs
`/etc/pam.d/quarkos-lock` with the key line first and then the password stack, the same shape
`build_files/build.sh` gives `greetd` and `polkit-1`:

```
#%PAM-1.0
auth       include     quarkos-key
auth       include     system-auth
account    include     system-auth
password   include     system-auth
session    include     system-auth
```

Wiring it in means adding `quarkos-lock` to the `build_files/build.sh` loop that prepends
`quarkos-key` (so the same build check guards it), and that is left for the adoption change, not done
here.

## Unit tests

The decision and the conversation are tested without a compositor and without real authentication,
in the style of `tests/test_greeter.py`:

- `tests/test_auth.py` tests `answer_prompt` directly: a password prompt is answered with the
  password, a PIN prompt is told apart and answered only with the PIN, an empty or skipped PIN
  becomes a skip and is never sent, and info text is acknowledged and shown.
- `tests/test_lock.py` drives the lock screen's `Conversation` and `authenticate` against a fake PAM
  (modes: good, wrong, key, keyskip, keyfail), checking the PIN is never answered with the password,
  the touch message is shown, an empty PIN is never sent, and a key that fails falls through to the
  password.
- `tests/test_greeter.py` is unchanged in behaviour: it now imports the shared `quarkos_auth` the
  same way the greeter does, so both screens are tested over the one decision.

All three are run by the `test-scripts` stage (`ci/stages/test-scripts.sh`).

## What still needs a real compositor or a real PAM stack

These parts are scaffolded with `TODO` markers in `quarkos-lock` and cannot be proven in a unit test:

- **The `GtkSessionLock` surface.** The GI method names must be confirmed against the installed
  `GtkSessionLock-0.1` typelib on the image (the C API is `gtk_session_lock_prepare_lock`,
  `gtk_session_lock_lock_new_surface`, `gtk_session_lock_lock_lock`,
  `gtk_session_lock_lock_unlock_and_destroy`, with the signals `locked` and `finished`). One surface
  per monitor must cover every output. On `finished` (the compositor refused or dropped the lock) the
  screen must stay locked and the process exit non-zero: a failure to lock is not a successful unlock.
- **The `--daemonize` contract.** `quarkos lock` is called by `swayidle` with `-w` and `before-sleep`
  (see `system_files/usr/libexec/quarkos/idle`), which wait for the screen to be locked before
  suspend. So the daemonize mode must fork and let the parent return only once the `locked` signal has
  fired, through a pipe from the child.
- **The `libpam` glue.** On a real PAM stack, confirm that a conversation error on the PIN prompt
  drops the `sufficient` `pam_u2f` through to the password, that the response strings are freed by PAM
  without a double free, and that `pam_u2f` reads `/etc/u2f_mappings` as the user.
- **The look.** It reads the theme's `gtklock.css`, the same file the current lock screen uses, so the
  card should match; this is confirmed by eye in the VM.

Until all of that is proven on real hardware and in the VM, `gtklock` on the password stays the
default lock screen.
