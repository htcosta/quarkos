#!/usr/bin/env python3
"""The answer Twingate gets about the firewall follows the loaded nftables rules."""

import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# the script and its drop-in are the add-on's own files, not the image's
sys.path.insert(0, os.path.join(REPO, "system_files/usr/share/quarkos"))
from addonpkg import read_addon  # noqa: E402

ADDON = read_addon(os.path.join(REPO, "system_files/usr/share/quarkos", "addons/twingate"))
TMP = tempfile.mkdtemp()
SCRIPT = os.path.join(TMP, "firewall-cmd")
with open(SCRIPT, "w") as fh:
    fh.write(ADDON["support"]["fwshim/firewall-cmd"]["text"])
os.chmod(SCRIPT, 0o755)

HEAD = "table inet quarkos {\n\tchain input {\n"
DROP = "\t\ttype filter hook input priority filter; policy drop;\n"
RULES = '\t\tct state { established, related } accept\n\t\tiifname "lo" accept\n'
TAIL = "\t}\n}\n"


class TwingateFirewallTests(unittest.TestCase):
    def answer(self, listing, status=0, args=("--state",)):
        """Run the script with a fake nft; return what Twingate would read."""
        with tempfile.TemporaryDirectory() as tmp:
            nft = os.path.join(tmp, "nft")
            data = os.path.join(tmp, "listing")
            with open(data, "w") as fh:
                fh.write(listing)
            with open(nft, "w") as fh:
                fh.write(
                    "#!/bin/sh\n"
                    '[ "$*" = "list chain inet quarkos input" ] || exit 9\n'
                    f"cat '{data}'\necho 'some warning' >&2\nexit {status}\n"
                )
            os.chmod(nft, 0o755)
            with open(SCRIPT) as fh:
                text = fh.read()
            self.assertIn("/usr/sbin/nft ", text)
            copy = os.path.join(tmp, "firewall-cmd")
            with open(copy, "w") as fh:
                fh.write(text.replace("/usr/sbin/nft ", nft + " "))
            p = subprocess.run(["sh", copy, *args], capture_output=True, text=True)
            return (p.stdout + p.stderr).strip()

    def test_the_quarkos_rules_are_a_running_firewall(self):
        self.assertEqual(self.answer(HEAD + DROP + RULES + TAIL), "running")

    def test_a_port_opened_by_the_user_still_is_a_firewall(self):
        listing = HEAD + DROP + RULES + "\t\ttcp dport 22 accept\n" + TAIL
        self.assertEqual(self.answer(listing), "running")

    def test_no_table(self):
        self.assertEqual(self.answer("", status=1), "not running")

    def test_a_policy_of_accept(self):
        listing = HEAD + DROP.replace("policy drop", "policy accept") + RULES + TAIL
        self.assertEqual(self.answer(listing), "not running")

    def test_a_chain_without_a_hook_filters_nothing(self):
        self.assertEqual(self.answer(HEAD + RULES + TAIL), "not running")

    def test_a_rule_that_accepts_everything(self):
        for rule in (
            "accept",
            "counter accept",
            "counter packets 3 bytes 180 accept",
            'accept comment "open"',
        ):
            with self.subTest(rule=rule):
                listing = HEAD + DROP + RULES + f"\t\t{rule}\n" + TAIL
                self.assertEqual(self.answer(listing), "not running")

    def test_any_other_question_is_not_answered(self):
        listing = HEAD + DROP + RULES + TAIL
        for args in ((), ("status",), ("--state", "--permanent")):
            with self.subTest(args=args):
                self.assertEqual(self.answer(listing, args=args), "not running")

    def test_the_service_alone_sees_it_as_firewall_cmd(self):
        lines = ADDON["unit"]["dropins"]["quarkos-firewall"].splitlines()
        self.assertIn("BindReadOnlyPaths={current}/support/fwshim:/usr/local/sbin", lines)
        # systemd may not create mount points here: nothing but a folder that exists is bound
        self.assertFalse([x for x in lines if x.startswith("TemporaryFileSystem=")])
        self.assertEqual([k for k in ADDON["support"] if k.startswith("fwshim/")], ["fwshim/firewall-cmd"])
        self.assertTrue(ADDON["support"]["fwshim/firewall-cmd"]["exec"])
        self.assertTrue(os.access(SCRIPT, os.X_OK))


if __name__ == "__main__":
    unittest.main()
