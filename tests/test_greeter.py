#!/usr/bin/python3
"""Tests of the login of the greeter against a fake greetd: the conversation, a greetd that never
answers (the screen must not wait for good) and an answer that is not what the greeter expects.
The greeter itself needs GTK, so only its login functions are taken out of the file. Run:
python3 tests/test_greeter.py (also run by the test-scripts stage)."""
import ast
import json
import os
import re
import socket
import struct
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
GREETER = os.path.join(os.path.dirname(HERE), "system_files", "usr", "libexec", "quarkos", "quarkos-greeter")


def load():
    """The transport functions of the greeter, without the GTK window, plus the shared decision they
    call. The PIN and password decision is not in the greeter any more: it lives in quarkos_auth,
    next to it, so the lock screen shares it. The test imports it the way the greeter does and puts
    it in the namespace login() runs in."""
    auth_dir = os.path.dirname(GREETER)
    if auth_dir not in sys.path:
        sys.path.insert(0, auth_dir)
    import quarkos_auth
    tree = ast.parse(open(GREETER).read())
    keep = [n for n in tree.body if (isinstance(n, ast.FunctionDef) and n.name in ("_read_exact", "request", "login"))
            or (isinstance(n, ast.Assign) and any(getattr(t, "id", "") in ("SESSION_CMD", "SOCK_TIMEOUT") for t in n.targets))]
    ns = {"json": json, "socket": socket, "struct": struct, "os": os, "re": re,
          "answer_prompt": quarkos_auth.answer_prompt, "is_pin_prompt": quarkos_auth.is_pin_prompt,
          "NEED_PIN": quarkos_auth.NEED_PIN, "SKIP_PIN": quarkos_auth.SKIP_PIN,
          "KEY_FAILED": quarkos_auth.KEY_FAILED}
    exec(compile(ast.Module(keep, []), GREETER, "exec"), ns)
    return ns


def recv(conn):
    head = b""
    while len(head) < 4:
        chunk = conn.recv(4 - len(head))
        if not chunk:
            return None
        head += chunk
    (n,) = struct.unpack("=I", head)
    body = b""
    while len(body) < n:
        body += conn.recv(n - len(body))
    return json.loads(body)


def send(conn, obj):
    data = json.dumps(obj).encode()
    conn.sendall(struct.pack("=I", len(data)) + data)


class FakeGreetd:
    """A greetd that plays one login. mode: good, wrong, silent, garbage, key, keyskip, keyfail,
    keywrong (the key refuses and PAM ends in auth_error)."""

    def __init__(self, path, mode):
        self.mode = mode
        self.seen = []
        self.srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.srv.bind(path)
        self.srv.listen(1)
        self.t = threading.Thread(target=self.run, daemon=True)
        self.t.start()

    def note(self, conn):
        # record only a real message: once the greeter has its answer (NEED_PIN after a cancel) it
        # closes the socket, and a recv on a closed socket returns None, which was never a message
        # the greeter sent. Appending it made the "nothing more was sent" check race the close.
        msg = recv(conn)
        if msg is not None:
            self.seen.append(msg)
        return msg

    def run(self):
        conn, _ = self.srv.accept()
        with conn:
            try:
                self.note(conn)
                if self.mode == "silent":
                    conn.settimeout(10)
                    conn.recv(1)  # wait until the greeter gives up and closes
                    return
                if self.mode == "garbage":
                    send(conn, ["not", "an", "object"])
                    return
                if self.mode.startswith("key"):
                    # a security key in the PAM stack: its PIN first, then (on a key that fails
                    # or is skipped) the password
                    send(conn, {"type": "auth_message", "auth_message_type": "secret", "auth_message": "Please enter the PIN: "})
                    self.note(conn)
                    if self.mode == "key":
                        send(conn, {"type": "auth_message", "auth_message_type": "info", "auth_message": "Please touch the device."})
                        self.note(conn)
                        send(conn, {"type": "success"})
                        self.note(conn)  # start_session
                        send(conn, {"type": "success"})
                        return
                    if self.mode == "keywrong":
                        send(conn, {"type": "error", "error_type": "auth_error", "description": "no"})
                        self.note(conn)  # cancel_session
                        send(conn, {"type": "success"})
                        return
                send(conn, {"type": "auth_message", "auth_message_type": "secret", "auth_message": "Password: "})
                self.note(conn)
                if self.mode == "keyfail" and self.seen[-1] == {"type": "cancel_session"}:
                    send(conn, {"type": "success"})
                    return
                if self.mode == "wrong":
                    send(conn, {"type": "error", "error_type": "auth_error", "description": "no"})
                    self.note(conn)  # cancel_session
                    send(conn, {"type": "success"})
                    return
                send(conn, {"type": "success"})
                self.note(conn)  # start_session
                send(conn, {"type": "success"})
            except (OSError, ValueError):
                pass


class LoginTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "greetd.sock")
        self.ns = load()

    def play(self, mode, password="secret", **kw):
        srv = FakeGreetd(self.path, mode)
        return srv, self.ns["login"](self.path, "ana", password, **kw)

    def test_a_good_login_starts_the_session(self):
        srv, result = self.play("good")
        self.assertIsNone(result)
        self.assertEqual(srv.seen[0], {"type": "create_session", "username": "ana"})
        self.assertEqual(srv.seen[1], {"type": "post_auth_message_response", "response": "secret"})
        self.assertEqual(srv.seen[2]["type"], "start_session")

    def test_a_wrong_password_says_so(self):
        srv, result = self.play("wrong")
        self.assertEqual(result, "Incorrect username or password.")
        self.assertEqual(srv.seen[-1], {"type": "cancel_session"})

    def test_a_greetd_that_never_answers_ends_with_a_message(self):
        # the control of this test: without a timeout the call would wait for good
        self.assertEqual(self.ns["SOCK_TIMEOUT"], 60)
        self.ns["SOCK_TIMEOUT"] = 0.5
        srv, result = self.play("silent")
        self.assertIn("Login service not available", result)

    def test_an_answer_that_is_not_what_the_greeter_expects_ends_with_a_message(self):
        srv, result = self.play("garbage")
        self.assertIn("Login service not available", result)

    def test_no_greetd_at_all_ends_with_a_message(self):
        self.assertIn("Login service not available", self.ns["login"](os.path.join(self.tmp, "nothing"), "ana", "x"))

    def test_the_pin_of_a_key_is_not_answered_with_the_password(self):
        # the control: a PIN prompt must stop the login before anything is sent, or the password
        # would be a wrong PIN for the key
        srv, result = self.play("key")
        self.assertIs(result, self.ns["NEED_PIN"])
        self.assertEqual(srv.seen, [{"type": "create_session", "username": "ana"}, {"type": "cancel_session"}])

    def test_the_pin_typed_goes_to_the_key_and_the_touch_message_is_shown(self):
        told = []
        srv, result = self.play("key", pin="1234", notify=told.append)
        self.assertIsNone(result)
        self.assertEqual(srv.seen[1], {"type": "post_auth_message_response", "response": "1234"})
        self.assertEqual(told, ["Please touch the device."])
        self.assertEqual(srv.seen[-1]["type"], "start_session")

    def test_skipping_the_key_sends_no_response_and_then_the_password(self):
        # a response of None is what makes pam_u2f give up without trying a PIN
        srv, result = self.play("keyskip", pin=self.ns["SKIP_PIN"])
        self.assertIsNone(result)
        self.assertEqual(srv.seen[1], {"type": "post_auth_message_response"})
        self.assertEqual(srv.seen[2], {"type": "post_auth_message_response", "response": "secret"})

    def test_an_empty_pin_is_never_sent(self):
        srv, result = self.play("keyskip", pin="")
        self.assertIsNone(result)
        self.assertEqual(srv.seen[1], {"type": "post_auth_message_response"})

    def test_a_key_that_fails_goes_on_to_the_password(self):
        srv, result = self.play("keyfail", pin="0000")
        self.assertIsNone(result)
        self.assertEqual(srv.seen[1], {"type": "post_auth_message_response", "response": "0000"})
        self.assertEqual(srv.seen[2], {"type": "post_auth_message_response", "response": "secret"})

    def test_a_login_by_pin_alone_never_answers_the_password_prompt(self):
        srv, result = self.play("keyfail", password=None, pin="0000")
        self.assertEqual(result, self.ns["KEY_FAILED"])
        self.assertEqual(srv.seen, [{"type": "create_session", "username": "ana"},
                                    {"type": "post_auth_message_response", "response": "0000"},
                                    {"type": "cancel_session"}])

    def test_a_login_by_pin_alone_that_fails_does_not_blame_the_password(self):
        srv, result = self.play("keywrong", password=None, pin="0000")
        self.assertEqual(result, self.ns["KEY_FAILED"])

    def test_a_login_by_pin_alone_starts_the_session(self):
        srv, result = self.play("key", password=None, pin="1234")
        self.assertIsNone(result)
        self.assertEqual(srv.seen[-1]["type"], "start_session")

    def test_only_a_pin_prompt_is_a_pin_prompt(self):
        pin = self.ns["is_pin_prompt"]
        self.assertTrue(pin("Please enter the PIN: "))
        self.assertTrue(pin("Enter PIN:"))
        self.assertFalse(pin("Password: "))
        self.assertFalse(pin("Current password for pinky: "))

    def test_the_worker_always_reports_back(self):
        src = open(GREETER).read()
        body = src[src.index("    def worker("):src.index("    def finished(")]
        self.assertIn("except Exception", body)
        self.assertLess(body.index("try:"), body.index("GLib.idle_add"))


LOCK = os.path.join(os.path.dirname(GREETER), "quarkos-lock")


class Layout(unittest.TestCase):
    """What the two screens build, read from the source (GTK is not here): the wordmark floats over the
    screen instead of sitting in the box, the time is the first thing in the box, messages are
    centred, and the PIN field has the hardware key and no label row."""

    def source(self, path):
        with open(path, encoding="utf-8") as fh:
            return fh.read()

    def test_the_wordmark_floats_at_the_bottom_and_is_not_in_the_box(self):
        for path in (GREETER, LOCK):
            text = self.source(path)
            self.assertIn("Gtk.Overlay()", text, path)
            self.assertIn('set_name("wordmark")', text, path)
            self.assertIn("Gtk.Align.END", text, path)
            self.assertIn("set_margin_bottom(int(54 * self.scale))" if path == GREETER else "set_margin_bottom(54)", text)
            self.assertNotIn("card.pack_start(logo", text, path)

    def test_the_time_is_the_first_thing_in_the_box(self):
        text = self.source(GREETER)
        self.assertLess(text.index("card.pack_start(clockbox"), text.index("self.user = Gtk.Entry()"))
        text = self.source(LOCK)
        self.assertLess(text.index("card.pack_start(self.clock"), text.index("user.set_name"))

    def test_messages_are_centred(self):
        for path in (GREETER, LOCK):
            text = self.source(path)
            self.assertIn("self.msg.set_xalign(0.5)", text, path)
            self.assertIn("self.msg.set_justify(Gtk.Justification.CENTER)", text, path)

    def test_the_pin_field_has_the_key_and_no_label_row(self):
        for path in (GREETER, LOCK):
            text = self.source(path)
            self.assertIn('"Security key PIN" if pin else "Password"', text, path)
            self.assertIn("EntryIconPosition.SECONDARY", text, path)
            self.assertNotIn("key_label", text, path)
            self.assertNotIn('Gtk.Label(label="Security key")', text, path)

    def test_the_hint_after_a_password_and_the_touch_step_use_the_shared_texts(self):
        for path in (GREETER, LOCK):
            text = self.source(path)
            self.assertIn("PIN_AFTER_PASSWORD", text, path)
            self.assertNotIn("Type the PIN", text, path)
            self.assertIn("touch_icon", text, path)

    def test_the_login_screen_fills_in_the_name_of_a_key_set_up_for_one_user(self):
        text = self.source(GREETER)
        self.assertIn("sole_enrolled_user()", text)
        self.assertIn("self.auto_user", text)
        self.assertIn("self.fill_done", text)


if __name__ == "__main__":
    unittest.main()
