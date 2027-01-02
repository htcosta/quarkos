#!/usr/bin/python3
"""Tests of the parts of the add-on checks in a virtual machine (ci/vm/run_addons.py and
make_addon_packages.py) that need no machine: what is read from the guest's lines, what fails the
check, and the packages the guest is given. Run: python3 tests/test_vm_addons.py (also run by
test-scripts)."""
import gzip
import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "ci", "vm"))
sys.path.insert(0, os.path.join(REPO, "system_files", "usr", "share", "quarkos"))
import addonpkg  # noqa: E402
import make_addon_packages  # noqa: E402
import run_addons  # noqa: E402

ADDONS = os.path.join(REPO, "system_files", "usr", "share", "quarkos", "addons")


def read(out, tag):
    """the files of a built package, read the way a machine reads them"""
    with open(os.path.join(out, tag, "index.json")) as fh:
        digest = json.load(fh)["manifests"][0]["digest"].split(":")[1]
    with open(os.path.join(out, tag, "blobs", "sha256", digest)) as fh:
        layer = json.load(fh)["layers"][0]["digest"].split(":")[1]
    with open(os.path.join(out, tag, "blobs", "sha256", layer), "rb") as fh:
        files = addonpkg.files_of(gzip.decompress(fh.read()))
    return addonpkg.check(files), files


class Report(unittest.TestCase):
    def test_the_lines_of_a_phase_are_read(self):
        report = run_addons.Report()
        report.take("install", "ok: install netbird\r\nlog: it said ok: x\nnoise\nnet: tailscale\ndone: install\n")
        self.assertEqual(report.rows, [("install", "ok", "install netbird"), ("install", "net", "tailscale")])
        self.assertEqual(report.log, ["[install] it said ok: x"])
        self.assertEqual(report.failures(), [])
        self.assertEqual(len(report.notes()), 1)

    def test_a_failed_check_fails(self):
        report = run_addons.Report()
        report.take("after", "ok: a\nFAIL: b: is 'x', not 'y'\ndone: after\n")
        self.assertEqual(report.failures(), ["after: b: is 'x', not 'y'"])
        self.assertIn("FAILED: 1 checks ok, 1 failed", report.markdown("all"))

    def test_a_phase_that_stops_early_fails(self):
        report = run_addons.Report()
        report.take("install", "ok: a\n")
        self.assertEqual(report.failures(), ["install: the phase did not finish"])

    def test_nothing_checked_is_not_a_pass(self):
        self.assertEqual(run_addons.Report().failures(), ["no phase ran"])

    def test_every_plan_of_the_stage_is_known(self):
        with open(os.path.join(REPO, "ci", "stages", "vmaddons.sh")) as fh:
            stage = fh.read()
        for plan in run_addons.PLANS:
            self.assertIn(f"run {plan}", stage)


class KnownDenial(unittest.TestCase):
    """the hostnamed denial is accepted only from a systemd that causes it (#170)"""

    LINE = ('audit: avc:  denied  { unlink } for  pid=9 comm="systemd-hostnam" name="default-hostname" '
            'dev="tmpfs" ino=1 permissive=0')

    def no_denials(self, systemd):
        script = f'rpm() {{ echo {systemd}; }}; journalctl() {{ echo "$LINE"; }}; . "$LIB"; no_denials check'
        env = dict(os.environ, LINE=self.LINE, LIB=os.path.join(REPO, "ci", "vm", "addon-lib.sh"))
        return subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True, check=True).stdout

    def test_it_is_only_logged_before_the_fix(self):
        for version in ("262", "262.2"):
            out = self.no_denials(version)
            self.assertIn("ok: check", out, version)
            self.assertIn("known denial", out, version)

    def test_it_fails_from_the_fixed_systemd_on(self):
        for version in ("262.3", "262.10", "263"):
            self.assertIn("FAIL: check", self.no_denials(version), version)


class Packages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        make_addon_packages.build(ADDONS, cls.tmp.name)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_every_package_reads_and_has_its_serial(self):
        for tag, serial in make_addon_packages.SERIALS.items():
            self.assertEqual(read(self.tmp.name, tag)[0], serial, tag)

    def test_the_first_adds_an_add_on_and_changes_none(self):
        files = read(self.tmp.name, "s10")[1]
        self.assertIn(b'vmtest-tool = "bin/pass-cli"', files["vmtest-tool/addon.toml"])
        self.assertNotIn(b"[extension]", files["vmtest-tool/addon.toml"])
        with open(os.path.join(ADDONS, "netbird", "addon.toml"), "rb") as fh:
            self.assertEqual(files["netbird/addon.toml"], fh.read())

    def test_the_change_is_a_root_part_and_a_shown_one(self):
        files = read(self.tmp.name, "s13")[1]
        self.assertIn(b"VMTEST_MARK=13", files["netbird/addon.toml"])
        self.assertIn(b"Tailscale (vmtest)", files["tailscale/addon.toml"])

    def test_the_last_drops_one_and_needs_a_newer_system_for_another(self):
        files = read(self.tmp.name, "s14")[1]
        self.assertNotIn("vmtest-tool/addon.toml", files)
        self.assertIn(b'needs_quarkos = "99999999.0"', files["vmtest-future/addon.toml"])


class Reaching(unittest.TestCase):
    def line(self, command):
        script = '. ci/vm/addon-lib.sh; reaching name bash -c "$1"'
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        out = subprocess.run(["bash", "-c", script, "bash", command], cwd=root, capture_output=True, text=True, check=True)
        return out.stdout.splitlines()[0]

    def test_a_limit_of_a_server_is_a_note_and_a_broken_update_a_failure(self):
        self.assertEqual(self.line("true"), "ok: name")
        self.assertEqual(self.line("echo 'HTTP Error 403: rate limit exceeded'; false"), "net: name")
        self.assertEqual(self.line("echo 'no such file'; false"), "FAIL: name: exit 1")


if __name__ == "__main__":
    unittest.main()
