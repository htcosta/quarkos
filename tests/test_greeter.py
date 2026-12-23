#!/usr/bin/python3
"""Tests of the login of the greeter against a fake greetd: the conversation, a greetd that never
answers (the screen must not wait for good) and an answer that is not what the greeter expects.
The greeter itself needs GTK, so only its login functions are taken out of the file. Run:
python3 tests/test_greeter.py (also run by the test-scripts stage)."""
import ast
import json
import os
import socket
import struct
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
GREETER = os.path.join(os.path.dirname(HERE), "system_files", "usr", "libexec", "quarkos", "quarkos-greeter")


def load():
    """The constants and the three functions of the conversation, without the GTK window."""
    tree = ast.parse(open(GREETER).read())
    keep = [n for n in tree.body if (isinstance(n, ast.FunctionDef) and n.name in ("_read_exact", "request", "login"))
            or (isinstance(n, ast.Assign) and any(getattr(t, "id", "") in ("SESSION_CMD", "SOCK_TIMEOUT") for t in n.targets))]
    ns = {"json": json, "socket": socket, "struct": struct, "os": os}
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
    """A greetd that plays one login. mode: good, wrong, silent, garbage."""

    def __init__(self, path, mode):
        self.mode = mode
        self.seen = []
        self.srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.srv.bind(path)
        self.srv.listen(1)
        self.t = threading.Thread(target=self.run, daemon=True)
        self.t.start()

    def run(self):
        conn, _ = self.srv.accept()
        with conn:
            try:
                msg = recv(conn)
                self.seen.append(msg)
                if self.mode == "silent":
                    conn.settimeout(10)
                    conn.recv(1)  # wait until the greeter gives up and closes
                    return
                if self.mode == "garbage":
                    send(conn, ["not", "an", "object"])
                    return
                send(conn, {"type": "auth_message", "auth_message_type": "secret", "auth_message": "Password: "})
                self.seen.append(recv(conn))
                if self.mode == "wrong":
                    send(conn, {"type": "error", "error_type": "auth_error", "description": "no"})
                    self.seen.append(recv(conn))  # cancel_session
                    send(conn, {"type": "success"})
                    return
                send(conn, {"type": "success"})
                self.seen.append(recv(conn))  # start_session
                send(conn, {"type": "success"})
            except (OSError, ValueError):
                pass


class LoginTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "greetd.sock")
        self.ns = load()

    def play(self, mode):
        srv = FakeGreetd(self.path, mode)
        return srv, self.ns["login"](self.path, "ana", "secret")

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

    def test_the_worker_always_reports_back(self):
        src = open(GREETER).read()
        body = src[src.index("    def worker("):src.index("    def finished(")]
        self.assertIn("except Exception", body)
        self.assertLess(body.index("try:"), body.index("GLib.idle_add"))


if __name__ == "__main__":
    unittest.main()
