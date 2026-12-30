#!/usr/bin/python3
"""Tests of the unlock logic of quarkos-lock against a fake PAM: the conversation, the security key's
PIN told apart from the password, an empty or skipped PIN never sent, and a key that fails falling
through to the password. And of supervise(), which starts another locker when one crashed. The locker needs GTK and a real compositor, so only its PAM logic is taken
out of the file (the same way tests/test_greeter.py does it). Run: python3 tests/test_lock.py (also
run by the test-scripts stage)."""
import ast
import os
import re
import sys
import time
import unittest
from contextlib import redirect_stderr
from io import StringIO

HERE = os.path.dirname(os.path.abspath(__file__))
LOCK = os.path.join(os.path.dirname(HERE), "system_files", "usr", "libexec", "quarkos", "quarkos-lock")

# PAM message styles, so the fake speaks the same numbers the program does.
PAM_PROMPT_ECHO_OFF = 1
PAM_TEXT_INFO = 4


def load():
    """Conversation, authenticate and supervise from quarkos-lock, without the GTK or ctypes code, plus the
    shared decision they call. Only these nodes are kept and compiled, so the file's top-level
    imports never run and no compositor or PAM library is needed. The PIN and password decision
    (is_pin_prompt, SKIP_PIN, answer_prompt) is the shared quarkos_auth, imported the way the lock
    screen imports it, so the test covers the same decision both screens use."""
    auth_dir = os.path.dirname(LOCK)
    if auth_dir not in sys.path:
        sys.path.insert(0, auth_dir)
    import quarkos_auth
    tree = ast.parse(open(LOCK).read())
    consts = ("PAM_SUCCESS", "PAM_AUTH_ERR", "PAM_CONV_ERR", "PAM_PROMPT_ECHO_OFF",
              "PAM_PROMPT_ECHO_ON", "PAM_TEXT_INFO", "PAM_ERROR_MSG", "PAM_SERVICE",
              "PAM_KEY_SERVICE", "EXIT_DONE", "EXIT_CANNOT_LOCK", "CRASH_LIMIT", "CRASH_FRESH")
    keep = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in ("authenticate", "supervise"):
            keep.append(node)
        elif isinstance(node, ast.ClassDef) and node.name == "Conversation":
            keep.append(node)
        elif isinstance(node, ast.Assign) and any(getattr(t, "id", "") in consts for t in node.targets):
            keep.append(node)
    ns = {"re": re, "os": os, "sys": sys, "time": time, "answer_prompt": quarkos_auth.answer_prompt,
          "is_pin_prompt": quarkos_auth.is_pin_prompt, "is_touch_prompt": quarkos_auth.is_touch_prompt,
          "SKIP_PIN": quarkos_auth.SKIP_PIN,
          "KEY_FAILED": quarkos_auth.KEY_FAILED}
    exec(compile(ast.Module(keep, []), LOCK, "exec"), ns)
    return ns


class FakePam:
    """A PAM stack that plays one unlock. mode: good, wrong, key, keyskip, keyfail. It drives the
    program's Conversation message by message and records what it answered, the way test_greeter's
    FakeGreetd drives the greeter over the socket."""

    def __init__(self, ns, mode):
        self.ns = ns
        self.mode = mode
        self.answers = []

    def respond(self, conv, style, text):
        answer, ok = conv.respond(style, text)
        self.answers.append((text, answer, ok))
        return answer, ok

    def run(self, service, username, conv):
        self.service = service
        self.username = username
        if self.mode in ("key", "keyskip", "keyfail"):
            # pam_u2f asks for the PIN first. A conv error here means the key is skipped or failed:
            # a sufficient module failing falls through to the password stack.
            _, ok = self.respond(conv, PAM_PROMPT_ECHO_OFF, "Please enter the PIN: ")
            if self.mode == "key":
                if not ok:
                    return self.ns["PAM_AUTH_ERR"]
                self.respond(conv, PAM_TEXT_INFO, "Please touch the device.")
                return self.ns["PAM_SUCCESS"]
            # keyskip and keyfail both go on to the password after the key does not authenticate
        _, ok = self.respond(conv, PAM_PROMPT_ECHO_OFF, "Password: ")
        if not ok or self.mode == "wrong":
            return self.ns["PAM_AUTH_ERR"]
        return self.ns["PAM_SUCCESS"]


class UnlockTests(unittest.TestCase):
    def setUp(self):
        self.ns = load()

    def play(self, mode, pin=None, notify=None):
        fake = FakePam(self.ns, mode)
        get_pin = (lambda: pin) if pin is not None else (lambda: self.fail("the PIN was asked for"))
        result = self.ns["authenticate"]("ana", "secret", get_pin, notify=notify, runner=fake.run)
        return fake, result

    def test_a_good_password_unlocks(self):
        fake, result = self.play("good")
        self.assertIsNone(result)
        self.assertEqual(fake.answers, [("Password: ", "secret", True)])
        self.assertEqual(fake.username, "ana")

    def test_a_wrong_password_says_so(self):
        fake, result = self.play("wrong")
        self.assertEqual(result, "Incorrect password.")

    def test_the_pin_is_not_answered_with_the_password_and_the_touch_is_shown(self):
        told = []
        fake, result = self.play("key", pin="1234", notify=told.append)
        self.assertIsNone(result)
        # the PIN prompt got the PIN, never the password
        self.assertEqual(fake.answers[0], ("Please enter the PIN: ", "1234", True))
        self.assertEqual(told, ["Please touch the device."])
        # the password is never sent once the key authenticates
        self.assertNotIn("secret", [a for _, a, _ in fake.answers])

    def test_skipping_the_key_sends_no_pin_and_then_the_password(self):
        fake, result = self.play("keyskip", pin=self.ns["SKIP_PIN"])
        self.assertIsNone(result)
        # the PIN prompt is answered with no response (ok False), so the key is skipped
        self.assertEqual(fake.answers[0], ("Please enter the PIN: ", None, False))
        self.assertEqual(fake.answers[1], ("Password: ", "secret", True))

    def test_an_empty_pin_is_never_sent(self):
        # the control: an empty field must not become an empty PIN, which is a wrong PIN for the key
        fake, result = self.play("keyskip", pin="")
        self.assertIsNone(result)
        self.assertEqual(fake.answers[0], ("Please enter the PIN: ", None, False))
        for text, answer, ok in fake.answers:
            if answer is not None:
                self.assertNotEqual(answer, "")

    def test_a_key_that_fails_goes_on_to_the_password(self):
        fake, result = self.play("keyfail", pin="0000")
        self.assertIsNone(result)
        self.assertEqual(fake.answers[0], ("Please enter the PIN: ", "0000", True))
        self.assertEqual(fake.answers[1], ("Password: ", "secret", True))

    def test_a_login_by_pin_alone_uses_the_service_without_the_password(self):
        fake = FakePam(self.ns, "key")
        self.assertIsNone(self.ns["authenticate"]("ana", None, lambda: "1234", runner=fake.run))
        self.assertEqual(fake.service, "quarkos-lock-key")

    def test_a_login_by_pin_alone_that_fails_does_not_blame_the_password(self):
        fake = FakePam(self.ns, "keyfail")
        result = self.ns["authenticate"]("ana", None, lambda: "0000", runner=fake.run)
        self.assertEqual(result, self.ns["KEY_FAILED"])
        self.assertEqual(fake.answers[1], ("Password: ", None, False))

    def test_a_login_with_a_password_uses_the_usual_service(self):
        fake, _ = self.play("good")
        self.assertEqual(fake.service, "quarkos-lock")

    def test_a_plain_password_prompt_does_not_ask_for_a_pin(self):
        # the control for is_pin_prompt: a password login must never trigger the PIN path, or the
        # get_pin here would fail the test by being called
        fake, result = self.play("good")
        self.assertIsNone(result)

    def test_a_pam_that_throws_ends_with_a_message_and_stays_locked(self):
        def boom(service, username, conv):
            raise RuntimeError("pam is gone")
        result = self.ns["authenticate"]("ana", "secret", lambda: None, runner=boom)
        self.assertIn("Lock service not available", result)

    def test_the_touch_prompt_is_known(self):
        self.assertTrue(self.ns["is_touch_prompt"]("Touch your security key."))
        self.assertTrue(self.ns["is_touch_prompt"]("Please touch the device."))
        self.assertFalse(self.ns["is_touch_prompt"]("The account is locked."))

    def test_only_a_pin_prompt_is_a_pin_prompt(self):
        pin = self.ns["is_pin_prompt"]
        self.assertTrue(pin("Please enter the PIN: "))
        self.assertTrue(pin("Enter PIN:"))
        self.assertFalse(pin("Password: "))
        self.assertFalse(pin("Current password for pinky: "))


class SuperviseTests(unittest.TestCase):
    """supervise(start) with lockers that end the way the list says, and a clock of its own."""

    def play(self, statuses, runs_for=1):
        ns, self.now, self.started = load(), 0, 0

        def start():
            self.started += 1
            self.now += runs_for
            return statuses[min(self.started, len(statuses)) - 1]
        with redirect_stderr(StringIO()):
            return ns["supervise"](start, pause=lambda _seconds: None, clock=lambda: self.now), ns

    def test_an_unlock_ends_it(self):
        self.assertEqual(self.play([0])[0], 0)
        self.assertEqual(self.started, 1)

    def test_a_crash_starts_another_locker(self):
        # a signal is a negative status, an exception is 1
        self.assertEqual(self.play([-11, 1, 0])[0], 0)
        self.assertEqual(self.started, 3)

    def test_a_locker_that_cannot_lock_is_not_tried_again(self):
        self.assertEqual(self.play([3])[0], 3)
        self.assertEqual(self.started, 1)

    def test_it_gives_up_on_a_locker_that_always_crashes(self):
        status, ns = self.play([-11])
        self.assertEqual(status, -11)
        self.assertEqual(self.started, ns["CRASH_LIMIT"] + 1)

    def test_crashes_far_apart_do_not_add_up(self):
        self.assertEqual(self.play([-11] * 20 + [0], runs_for=3600)[0], 0)
        self.assertEqual(self.started, 21)


if __name__ == "__main__":
    unittest.main()
