#!/usr/bin/python3
"""Tests of quarkos tools (the provenance policy of the mise lock file) with a fake mise on a scratch
home folder: what audit, policy and lock print, the exit statuses the image build relies on, and that a
lock the policy refuses is put back. Run: python3 tests/test_tools.py (also run by the test-scripts
stage)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPT = os.path.join(ROOT, "system_files", "usr", "libexec", "quarkos", "cmd", "tools")
SHARE = os.path.join(ROOT, "system_files", "usr", "share", "quarkos")

# what `mise lock --check --json` says: the data of the fake, and the file that `mise lock` writes
FAKE_MISE = """#!/bin/sh
case "$*" in
    "lock --check --json --global") cat "$FAKE_JSON" ;;
    "lock --global"*) [ -z "$FAKE_LOCK" ] || printf '%s\\n' "$FAKE_LOCK" > "$HOME/.config/mise/mise.lock"; echo "mise locked" ;;
    *) echo "fake mise: $*" >&2; exit 1 ;;
esac
"""

SIGNED = {"tool": "sofka", "version": "0.4.0", "provenance": "github-attestations"}
SUMMED = {"tool": "kubectl", "version": "1.36.3", "provenance": "checksum"}
BARE = {"tool": "npm:yaml-language-server", "version": "1.2.3", "provenance": "none"}


class Tools(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = os.path.join(self.tmp.name, "home")
        self.cfg = os.path.join(self.home, ".config", "mise")
        self.bin = os.path.join(self.tmp.name, "bin")
        os.makedirs(self.cfg)
        os.makedirs(self.bin)
        with open(os.path.join(self.bin, "mise"), "w") as f:
            f.write(FAKE_MISE)
        os.chmod(os.path.join(self.bin, "mise"), 0o755)

    def tearDown(self):
        self.tmp.cleanup()

    def policy(self, text):
        with open(os.path.join(self.cfg, "provenance.toml"), "w") as f:
            f.write(text)

    def run_tools(self, *args, tools=(), lock="", columns="64", color="0", path=None):
        data = os.path.join(self.tmp.name, "tools.json")
        with open(data, "w") as f:
            json.dump(list(tools), f)
        env = {
            "HOME": self.home, "PATH": self.bin + ":/usr/bin:/bin" if path is None else path, "QUARKOS_SHARE": SHARE,
            "QUARKOS_UI_COLOR": color, "NO_COLOR": "1", "COLUMNS": columns, "LANG": "C.UTF-8",
            "FAKE_JSON": data, "FAKE_LOCK": lock,
        }
        r = subprocess.run([sys.executable, "-I", SCRIPT, *args], env=env, capture_output=True, text=True)
        return r.returncode, r.stdout, r.stderr

    def test_audit_all_signed(self):
        code, out, _ = self.run_tools("audit", tools=[SIGNED])
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("quarkos tools audit"))
        self.assertIn("✓ sofka", out)
        self.assertIn("0.4.0  signed (github-attestations)", out)
        self.assertIn("1 tool accepted, all as strong as the policy asks", out)
        self.assertNotIn("next", out)

    def test_audit_is_the_default_verb(self):
        code, out, _ = self.run_tools(tools=[SIGNED])
        self.assertEqual(code, 0)
        self.assertIn("quarkos tools audit", out)

    def test_audit_weak_tool_fails_the_build(self):
        # no policy file: every tool must be signed, and the image build relies on the status 1
        code, out, _ = self.run_tools("audit", tools=[SIGNED, SUMMED])
        self.assertEqual(code, 1)
        self.assertIn("✗ kubectl", out)
        self.assertIn("1.36.3  checksum, needs signed", out)
        self.assertIn("1 of 2 are weaker than the policy allows", out)

    def test_audit_exception_is_a_warning_with_its_reason(self):
        self.policy('[tools]\n"kubectl" = { min = "checksum", why = "dl.k8s.io publishes SHA-256 hashes" }\n')
        code, out, _ = self.run_tools("audit", tools=[SIGNED, SUMMED])
        self.assertEqual(code, 0)
        self.assertIn("! kubectl", out)
        self.assertIn("accepted by your policy", out)
        self.assertIn("dl.k8s.io publishes SHA-256 hashes", out)
        self.assertIn("2 tools accepted, 1 of them by an exception in your policy", out)
        self.assertIn("~/.config/mise/provenance.toml", out)

    def test_audit_a_signer_in_the_lock_file_counts_as_signed(self):
        with open(os.path.join(self.cfg, "mise.lock"), "w") as f:
            f.write('[tools.fnox]\nversion = "1.0"\n[tools.fnox."platforms.linux-x64"]\nsigner = "https://github.com/x/y/.github/workflows/r.yml"\n')
        code, out, _ = self.run_tools("audit", tools=[{"tool": "fnox", "version": "1.0", "provenance": "checksum"}])
        self.assertEqual(code, 0)
        self.assertIn("signed (packslip, signer github.com/x/y)", out)

    def test_audit_narrow_terminal_breaks_long_records(self):
        code, out, _ = self.run_tools("audit", tools=[SIGNED, BARE], columns="64")
        self.assertEqual(code, 1)
        for line in out.splitlines():
            self.assertLessEqual(len(line), 64, line)
        # the long name takes a line of its own, its detail is under it
        lines = out.splitlines()
        i = next(n for n, line in enumerate(lines) if line.startswith("✗ npm:yaml-language-server"))
        self.assertIn("1.2.3  none, needs signed", lines[i + 1])

    def test_audit_colour_when_asked(self):
        _, out, _ = self.run_tools("audit", tools=[SIGNED], color="1")
        self.assertIn("\033[32m✓", out)

    def test_policy_shows_the_file_the_default_and_the_exceptions(self):
        self.policy('default = "signed"\n[tools]\n"kubectl" = { min = "checksum", why = "hashes only" }\n')
        code, out, _ = self.run_tools("policy")
        self.assertEqual(code, 0)
        self.assertIn("file", out)
        self.assertIn("~/.config/mise/provenance.toml", out)
        self.assertIn("! kubectl", out)
        self.assertIn("needs checksum", out)
        self.assertIn("hashes only", out)

    def test_policy_without_a_file_is_the_built_in_one(self):
        code, out, _ = self.run_tools("policy")
        self.assertEqual(code, 0)
        self.assertIn("none, so every tool must be signed", out)
        self.assertIn("exceptions", out)

    def test_a_bad_policy_is_an_error_with_a_fix(self):
        self.policy('default = "strong"\n')
        code, out, err = self.run_tools("policy")
        self.assertEqual(code, 1)
        self.assertIn("default must be signed, checksum or none", err)
        self.assertIn("fix   edit ~/.config/mise/provenance.toml", err)

    def test_lock_accepted_lists_the_changes_and_points_to_install(self):
        with open(os.path.join(self.cfg, "mise.lock"), "w") as f:
            f.write('[tools.sofka]\nversion = "0.3.0"\n')
        code, out, _ = self.run_tools("lock", "--bump", tools=[SIGNED], lock='[tools.sofka]\nversion = "0.4.0"')
        self.assertEqual(code, 0)
        self.assertIn("quarkos tools lock", out)
        self.assertIn("running       mise lock --global --bump", out)
        self.assertIn("accepted", out)
        self.assertIn("sofka", out)
        self.assertIn("0.3.0 -> 0.4.0", out)
        self.assertIn("next\n  mise install", out)

    def test_lock_refused_puts_the_lock_file_back(self):
        path = os.path.join(self.cfg, "mise.lock")
        with open(path, "w") as f:
            f.write('[tools.sofka]\nversion = "0.3.0"\n')
        code, out, _ = self.run_tools("lock", tools=[SIGNED, SUMMED], lock='[tools.kubectl]\nversion = "1.36.3"')
        self.assertEqual(code, 1)
        self.assertIn("not accepted: the lock file is back as it was", out)
        self.assertIn("quarkos tools policy", out)
        with open(path) as f:
            self.assertEqual(f.read(), '[tools.sofka]\nversion = "0.3.0"\n')

    def test_unknown_verb_and_option_are_usage_errors(self):
        for args in (("bogus",), ("lock", "--bum"), ("policy", "x"), ("audit", "a", "b")):
            code, out, err = self.run_tools(*args)
            self.assertEqual(code, 2, args)
            self.assertIn("fix   quarkos tools --help", err)

    def test_help_is_short_and_not_the_header(self):
        for flag in ("--help", "-h", "help"):
            code, out, _ = self.run_tools(flag)
            self.assertEqual(code, 0)
            self.assertIn("usage  quarkos tools", out)
            self.assertIn("verbs", out)
            self.assertIn("examples", out)
            self.assertNotIn("Policy file", out)
            self.assertLess(len(out.splitlines()), 20)

    def test_no_mise_is_an_error(self):
        empty = os.path.join(self.tmp.name, "empty")
        os.makedirs(empty)
        code, _, err = self.run_tools("audit", path=empty)
        self.assertEqual(code, 1)
        self.assertIn("mise is not installed", err)


if __name__ == "__main__":
    unittest.main()
