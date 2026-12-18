#!/usr/bin/python3
"""Tests of quarkos-vpn with fake client programs (no VPN is touched).
Run: python3 tests/vpn_test.py (also run by the test-scripts stage)."""
import importlib.machinery
import importlib.util
import io
import json
import os
import contextlib
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(HERE), "system_files", "usr", "bin", "quarkos-vpn")


def load(bindir, socket):
    os.environ["QUARKOS_VPN_BIN"] = bindir
    os.environ["QUARKOS_VPN_TWINGATE_SOCKET"] = socket
    loader = importlib.machinery.SourceFileLoader("quarkos_vpn", SCRIPT)
    spec = importlib.util.spec_from_loader("quarkos_vpn", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def fake(bindir, name, output):
    path = os.path.join(bindir, name)
    with open(path, "w") as fh:
        fh.write(f"#!/bin/sh\ncat <<'EOF'\n{output}\nEOF\n")
    os.chmod(path, 0o755)


class VpnTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bin = self.tmp.name
        self.sock = os.path.join(self.tmp.name, "auth.sock")

    def tearDown(self):
        self.tmp.cleanup()

    def netbird(self, status):
        fake(self.bin, "netbird", json.dumps({"daemonStatus": status}) if status else "not json")
        return load(self.bin, self.sock).probe_netbird()

    def test_netbird_states(self):
        self.assertEqual(self.netbird("Connected")[0], "connected")
        self.assertEqual(self.netbird("Connecting")[0], "connecting")
        self.assertEqual(self.netbird("Idle")[0], "disconnected")
        self.assertEqual(self.netbird("NeedsLogin")[0], "attention")
        self.assertEqual(self.netbird("SessionExpired")[0], "attention")
        self.assertEqual(self.netbird(None)[0], "stopped")

    def test_twingate_states(self):
        mod = load(self.bin, self.sock)
        # no socket: the service is not running or the account is not set up
        self.assertEqual(mod.probe_twingate()[0], "disconnected")
        open(self.sock, "w").close()
        for word, state in (("Online", "connected"), ("Authenticating", "connecting"), ("Offline", "disconnected")):
            fake(self.bin, "twingate", word)
            self.assertEqual(mod.probe_twingate()[0], state, word)

    def test_a_missing_program_is_a_stopped_client_not_a_crash(self):
        # nothing in the folder: the probe must answer, because the bar asks every 30 seconds
        self.assertEqual(load(self.bin, self.sock).probe_netbird()[0], "stopped")

    def waybar(self, n):
        mod = load(self.bin, self.sock)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            mod.main(["status", "--waybar", str(n)])
        return json.loads(out.getvalue())

    def test_the_bar_has_two_entries_and_the_rest_are_empty(self):
        fake(self.bin, "netbird", json.dumps({"daemonStatus": "Connected"}))
        first = self.waybar(1)
        self.assertEqual((first["text"], first["class"]), ("NB", ["connected"]))
        self.assertEqual(self.waybar(2)["text"], "TG")
        self.assertEqual(self.waybar(3)["text"], "")


if __name__ == "__main__":
    unittest.main()
