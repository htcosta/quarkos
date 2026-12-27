"""The one place that knows how the security key and the password share one field.

Two screens authenticate a user: the login screen (quarkos-greeter, prompts relayed by greetd) and
the lock screen (quarkos-lock, which runs its own PAM conversation as the logged-in user). They have
different transports but the same decision: a security key asks for its PIN before the password, that
PIN prompt is told apart from a password prompt, and it is answered only with what was typed for the
PIN, never with the password and never with an empty PIN (every wrong PIN counts against the eight
the key allows). An empty field or Esc skips the key and lets the password stack run.

So that rule lives here once, audited in one file, and both screens call answer_prompt. The transport,
the GTK window and (for the lock screen) the ext-session-lock surface stay in each screen; this module
has no GTK, no socket and no PAM dependency, so it is unit-tested on its own with a fake stack.
"""
import re

# What answer_prompt is told about the PIN. None: no PIN has been collected yet, so a PIN prompt
# returns "need_pin" and the screen asks for it. SKIP_PIN: skip the key and use the password. A
# string is the PIN typed. An empty string is treated as SKIP_PIN, never sent as a PIN.
NEED_PIN = object()
SKIP_PIN = object()


def is_pin_prompt(text):
    """True for the question of a security key (pam_u2f asks "Please enter the PIN: "), not for a
    password."""
    return re.search(r"\bpin\b", text or "", re.IGNORECASE) is not None


def answer_prompt(is_secret, text, password, pin, notify=None):
    """Decide the answer to one authentication prompt, the same for both screens.

    is_secret: the prompt expects something typed (a password or a PIN); False for info or error text.
    text: the prompt text, used to tell a PIN prompt from a password prompt.
    password: the password already typed.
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
    return ("send", password)
