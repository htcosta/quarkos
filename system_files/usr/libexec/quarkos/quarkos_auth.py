"""The one place that knows how the security key and the password share one field.

Two screens authenticate a user: the login screen (quarkos-greeter, prompts relayed by greetd) and
the lock screen (quarkos-lock, which runs its own PAM conversation as the logged-in user). They have
different transports but the same decision: a security key asks for its PIN before the password, that
PIN prompt is told apart from a password prompt, and it is answered only with what was typed for the
PIN, never with the password and never with an empty PIN (every wrong PIN counts against the eight
the key allows). An empty field or Esc skips the key and lets the password stack run.

With a key plugged in and set up for the user, the field asks for the PIN from the start (KeyField).
A login by PIN carries no password at all (password=None): when the key does not unlock, the password
prompt that follows gets no answer, so nothing typed for the key is ever tried as a password.

So that rule lives here once, audited in one file, and both screens call answer_prompt. The transport,
the GTK window and (for the lock screen) the ext-session-lock surface stay in each screen; this module
has no GTK, no socket and no PAM dependency, so it is unit-tested on its own with a fake stack.
"""
import os
import re

# What answer_prompt is told about the PIN. None: no PIN has been collected yet, so a PIN prompt
# returns "need_pin" and the screen asks for it. SKIP_PIN: skip the key and use the password. A
# string is the PIN typed. An empty string is treated as SKIP_PIN, never sent as a PIN.
NEED_PIN = object()
SKIP_PIN = object()

# the two things the one field can ask for
PASSWORD = "password"
PIN = "pin"
# a security key takes no shorter PIN, and a wrong one costs a try
PIN_MIN = 4
PIN_HINT = "Press Enter when you are done."
# the second step, after a password: Enter on an empty field or Esc goes on with the password
PIN_AFTER_PASSWORD = PIN_HINT + " Esc: use the password."
PIN_SHORT = "A PIN has at least 4 characters."
KEY_FAILED = "The key did not unlock: wrong PIN, or not touched in time."
KEY_REMOVED = "Security key removed."
KEY_CODE = "The key typed a code, not the PIN. Touch it only when asked."


def is_pin_prompt(text):
    """True for the question of a security key (pam_u2f asks "Please enter the PIN: "), not for a
    password."""
    return re.search(r"\bpin\b", text or "", re.IGNORECASE) is not None


def is_touch_prompt(text):
    """True when the key waits for a touch: nothing can be typed, so the screens hide the field."""
    return "touch" in (text or "").lower()


def answer_prompt(is_secret, text, password, pin, notify=None):
    """Decide the answer to one authentication prompt, the same for both screens.

    is_secret: the prompt expects something typed (a password or a PIN); False for info or error text.
    text: the prompt text, used to tell a PIN prompt from a password prompt.
    password: the password already typed, or None for a login by PIN alone.
    pin: None if no PIN has been collected yet, SKIP_PIN to skip the key, or the PIN typed.
    notify: called with info or error text PAM shows with nothing to type (touch the key).

    Returns (action, value):
      ("send", response)  answer this prompt with response (the password or the PIN).
      ("skip", None)      answer with nothing: a sufficient pam_u2f then fails and the password stack
                          follows. This is how an empty or skipped PIN is handled, so a PIN is never
                          sent empty.
      ("need_pin", None)  this is the key's PIN prompt and no PIN has been collected: the screen must
                          ask for it and call again with the PIN or SKIP_PIN.
      ("ack", None)       nothing to type (info or error); it has been passed to notify already.
      ("no_password", None)  a password prompt in a login by PIN alone: the key did not unlock.
    """
    if not is_secret:
        if notify and text:
            notify(text)
        return ("ack", None)
    if is_pin_prompt(text):
        if pin is None:
            return ("need_pin", None)
        if pin is SKIP_PIN or not pin:
            return ("skip", None)
        return ("send", pin)
    if password is None:
        return ("no_password", None)
    return ("send", password)


def is_key_code(text):
    """True when text ends in a one-time code a YubiKey types, with Enter, when it is touched while
    nothing asks for a touch (Yubico OTP: 32 to 64 of these 16 letters). It must never go to the key
    as a PIN. Only the end counts: part of a PIN may be in the field already."""
    return re.search(r"[cbdefghijklnrtuv]{32}$", text, re.IGNORECASE) is not None


def key_plugged(hidraw="/sys/class/hidraw", udev="/run/udev/data"):
    """True when a security key is plugged in: a hidraw device that udev marked ID_SECURITY_TOKEN. A
    key that USBGuard blocks has no such device."""
    try:
        names = os.listdir(hidraw)
    except OSError:
        return False
    for name in names:
        try:
            with open(os.path.join(hidraw, name, "dev")) as dev:
                number = dev.read().strip()
            with open(os.path.join(udev, "c" + number)) as data:
                if "E:ID_SECURITY_TOKEN=1" in data.read().splitlines():
                    return True
        except OSError:
            continue  # no udev data, or unplugged while it was read
    return False


def key_enrolled(user, mappings="/etc/u2f_mappings"):
    """True when the list of keys (quarkos system key enroll) has one for user."""
    if not user:
        return False
    try:
        with open(mappings) as keys:
            return any(line.startswith(user + ":") and len(line.strip()) > len(user) + 1 for line in keys)
    except OSError:
        return False


def sole_enrolled_user(mappings="/etc/u2f_mappings"):
    """The one user the list of keys names, or None for no user or for several. The login screen
    uses it to fill in the name when a key is plugged in, so the PIN can be typed at once."""
    users = set()
    try:
        with open(mappings) as keys:
            for line in keys:
                name, colon, rest = line.strip().partition(":")
                if colon and name and rest and not name.startswith("#"):
                    users.add(name)
    except OSError:
        return None
    return users.pop() if len(users) == 1 else None


class KeyField:
    """What the one field of a screen asks for. ready: a key is plugged in and set up for the user.
    It changes what is asked only when ready itself changes, so a choice made with the button or Esc
    stays until the key is plugged in or removed."""

    def __init__(self):
        self.ready = False
        self.mode = PASSWORD

    def update(self, ready, typed):
        """typed: the field holds something. Returns True when the mode changed (empty the field)."""
        before, was, self.ready = self.mode, self.ready, ready
        if ready and not was and not typed:
            self.mode = PIN
        elif was and not ready:
            self.mode = PASSWORD
        return self.mode != before

    def switch(self):
        """The button or Esc. Returns True when the mode changed."""
        if not self.ready:
            return False
        self.mode = PASSWORD if self.mode == PIN else PIN
        return True
