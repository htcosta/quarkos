#!/usr/bin/python3
"""Tests of the parts of the recipe check in a virtual machine (ci/vm/run_addons.py) that need no
machine: what is read from the guest's lines and what fails the check. Run:
python3 tests/test_vm_addons.py (also run by test-scripts)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ci", "vm"))
import run_addons  # noqa: E402


def good(phase):
    values = dict(phase, service_state="active", firewall_check="running", dns_unit_started="1")
    return dict(values, install="ok")


class Addons(unittest.TestCase):
    def test_lines_are_read_and_a_log_is_kept_apart(self):
        values, log = run_addons.parse("install=failed\r\nlog: it said x=1\nnoise\ndropins=quarkos-dns quarkos-setup\n")
        self.assertEqual(values, {"install": "failed", "dropins": "quarkos-dns quarkos-setup"})
        self.assertEqual(log, ["it said x=1"])

    def test_all_good(self):
        self.assertEqual(run_addons.verdict(good(run_addons.INSTALL), good(run_addons.AFTER)), ([], []))

    def test_a_vendor_that_does_not_answer_is_a_note(self):
        failures, notes = run_addons.verdict({"install": "network"}, {})
        self.assertEqual(failures, [])
        self.assertEqual(len(notes), 1)

    def test_an_install_that_fails_or_says_nothing_fails(self):
        for install in ({"install": "failed"}, {}):
            self.assertEqual(run_addons.verdict(install, {})[0], ["the recipe did not install"])

    def test_missing_dropins_after_the_reboot_fail(self):
        after = dict(good(run_addons.AFTER), dropins="")
        failures, _ = run_addons.verdict(good(run_addons.INSTALL), after)
        self.assertEqual(len(failures), 1)
        self.assertIn("after the reboot: dropins", failures[0])

    def test_a_phase_that_never_reported_fails(self):
        failures, _ = run_addons.verdict(good(run_addons.INSTALL), {})
        self.assertGreaterEqual(len(failures), len(run_addons.AFTER))

    def test_a_service_that_a_made_up_network_does_not_keep_up_is_a_note(self):
        install = dict(good(run_addons.INSTALL), service_state="activating", firewall_check="")
        failures, notes = run_addons.verdict(install, good(run_addons.AFTER))
        self.assertEqual(failures, [])
        self.assertIn("activating", notes[0])


if __name__ == "__main__":
    unittest.main()
