#!/usr/bin/env python3
"""Twingate gets the names of its resources, and every name when the list is not understood."""

import importlib.machinery
import importlib.util
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SYSTEM = os.path.join(REPO, "system_files")
# the script and the drop-ins are the add-on's own files, not the image's
sys.path.insert(0, os.path.join(SYSTEM, "usr/share/quarkos"))
from addonpkg import read_addon  # noqa: E402

ADDON = read_addon(os.path.join(SYSTEM, "usr/share/quarkos", "addons/twingate"))
SCRIPT = os.path.join(tempfile.mkdtemp(), "twingate-dns")
with open(SCRIPT, "w", encoding="utf-8") as fh:
    fh.write(ADDON["support"]["twingate-dns"]["text"])
loader = importlib.machinery.SourceFileLoader("twingate_dns", SCRIPT)
dns = importlib.util.module_from_spec(importlib.util.spec_from_loader("twingate_dns", loader))
loader.exec_module(dns)


def listing(*rows, header=("RESOURCE NAME", "ADDRESS", "ALIAS", "AUTH STATUS")):
    """The layout of `twingate resources`: a title, then tab-separated padded columns."""
    lines = ["\t".join(f"{cell:<24}" for cell in row) for row in (header, *rows)]
    return "\n".join(["Main resources", *lines, ""])


def row(address, alias="-"):
    return ("A thing", address, alias, "Auth expires in 3 days")


class TwingateDnsTests(unittest.TestCase):
    def test_names_wildcards_and_aliases(self):
        text = listing(
            row("git.lab.example.test", "git.example.test"),
            row("p4*.lab.example.test"),
            row("*.svc.example.test"),
            row("nas"),
        )
        self.assertEqual(
            dns.domains(text),
            {
                "~git.lab.example.test",
                "~git.example.test",
                "~lab.example.test",
                "~svc.example.test",
                "~nas",
            },
        )

    def test_ip_resources_need_no_name(self):
        text = listing(
            row("192.0.2.0/24"), row("2001:db8::/32"), row("192.0.2.*", "db.example.test")
        )
        self.assertEqual(dns.domains(text), {"~db.example.test"})

    def test_every_title_and_header_is_skipped(self):
        text = listing(row("a.example.test")) + "\n" + listing(row("b.example.test"))
        self.assertEqual(dns.domains(text), {"~a.example.test", "~b.example.test"})

    def test_anything_unexpected_keeps_every_name(self):
        for text in (
            "",
            "No resources currently available\n",
            listing(row("a.example.test"), row("*")),
            listing(row("a.example.test"), row("odd address")),
            listing(row("a.example.test"), header=("NAME", "HOST", "OTHER", "STATUS")),
            listing(row("192.0.2.1")),
        ):
            self.assertIsNone(dns.domains(text), text)

    def narrow(self, link, resources, status="online\n"):
        """Run one pass with fake commands; return the domains that were set, or None."""
        calls = []

        def run(*command):
            calls.append(command)
            if command[:2] == ("resolvectl", "domain") and len(command) == 3:
                return f"Link 7 (sdwan0): {link}\n"
            if command[0] != dns.TWINGATE:
                return ""
            if command[1] == "status":
                return status
            self.assertEqual(status, "online\n", "asked for resources while not online")
            return resources

        with mock.patch.object(dns, "run", run), mock.patch("builtins.print"):
            dns.narrow()
        return next((set(c[3:]) for c in calls if c[1] == "domain" and len(c) > 3), None)

    def test_the_claim_is_narrowed_once(self):
        text = listing(row("a.example.test"))
        self.assertEqual(self.narrow("~.", text), {"~a.example.test"})
        self.assertIsNone(self.narrow("~a.example.test", text))

    def test_a_failed_read_changes_nothing(self):
        self.assertIsNone(self.narrow("~.", None))
        self.assertIsNone(self.narrow("~a.example.test", None))

    def test_the_list_is_not_asked_for_while_not_online(self):
        text = listing(row("a.example.test"))
        for status in ("offline\n", "authenticating\n", None):
            self.assertIsNone(self.narrow("~.", text, status), status)

    def test_a_list_that_stops_being_understood_gives_every_name_back(self):
        self.assertEqual(self.narrow("~a.example.test", listing(row("*"))), {"~."})


class NotSetUpTests(unittest.TestCase):
    """twingate.service is not started before there is something to sign in with"""

    def starts(self, files):
        command = next(line for line in ADDON["unit"]["dropins"]["quarkos-setup"].splitlines() if line.startswith("ExecCondition="))
        with tempfile.TemporaryDirectory() as etc:
            for name, text in files.items():
                with open(os.path.join(etc, name), "w", encoding="utf-8") as fh:
                    fh.write(text)
            script = shlex.split(command.partition("=")[2])[2].replace("/etc/twingate", etc)
            return subprocess.run(["/bin/sh", "-c", script], check=False).returncode == 0

    def test_only_once_set_up(self):
        self.assertFalse(self.starts({}))
        self.assertFalse(self.starts({"network.conf": "\n"}))
        self.assertTrue(self.starts({"network.conf": "example\n"}))
        self.assertTrue(self.starts({"network.conf": "\n", "service_key.json": "{}"}))


if __name__ == "__main__":
    unittest.main()
