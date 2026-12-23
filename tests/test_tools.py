#!/usr/bin/python3
"""Tests of quarkos tools (the provenance policy of the mise lock file) with a fake mise on a scratch
home folder: what audit, policy and lock print, the exit statuses the image build relies on, and that a
lock the policy refuses is put back. Run: python3 tests/test_tools.py (also run by the test-scripts
stage)."""
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPT = os.path.join(ROOT, "system_files", "usr", "libexec", "quarkos", "cmd", "tools")
SHARE = os.path.join(ROOT, "system_files", "usr", "share", "quarkos")

# what `mise lock --check --json` says: the data of the fake, and the file that `mise lock` writes
FAKE_MISE = """#!/bin/sh
case "$*" in
    "lock --check --json --global") cat "$FAKE_JSON" ;;
    "lock --global"*) [ -z "$FAKE_LOCK" ] || printf '%s\\n' "$FAKE_LOCK" > "$HOME/.config/mise/mise.lock"; echo "mise locked"
        # the test stops the program here: the new lock file is written and nothing has checked it
        [ -z "$FAKE_PAUSE" ] || { touch "$HOME/.written"; sleep "$FAKE_PAUSE"; } ;;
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

    # a lock that is stopped half way must not leave a lock file that no policy has seen
    OLD = '[tools.sofka]\nversion = "0.3.0"\n'
    NEW = '[tools.kubectl]\nversion = "1.36.3"'

    def spawn_lock(self, json_text=None, tools=(SIGNED, SUMMED)):
        data = os.path.join(self.tmp.name, "tools.json")
        with open(data, "w") as f:
            f.write(json_text if json_text is not None else json.dumps(list(tools)))
        env = {
            "HOME": self.home, "PATH": self.bin + ":/usr/bin:/bin", "QUARKOS_SHARE": SHARE, "QUARKOS_UI_COLOR": "0",
            "NO_COLOR": "1", "COLUMNS": "64", "LANG": "C.UTF-8", "FAKE_JSON": data, "FAKE_LOCK": self.NEW, "FAKE_PAUSE": "30",
        }
        marker = os.path.join(self.home, ".written")
        if os.path.exists(marker):
            os.remove(marker)
        proc = subprocess.Popen([sys.executable, "-I", SCRIPT, "lock"], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, start_new_session=True)
        for _ in range(100):
            if os.path.exists(marker):
                return proc
            time.sleep(0.1)
        proc.kill()
        self.fail("the fake mise never wrote the lock file")

    def lock_text(self):
        with open(os.path.join(self.cfg, "mise.lock")) as f:
            return f.read()

    def put_old_lock(self):
        with open(os.path.join(self.cfg, "mise.lock"), "w") as f:
            f.write(self.OLD)

    def leftovers(self):
        return sorted(n for n in os.listdir(self.cfg) if n.startswith("mise.lock") and n != "mise.lock")

    def test_a_lock_stopped_by_a_signal_puts_the_old_lock_file_back(self):
        for sig, code in ((signal.SIGINT, 130), (signal.SIGTERM, 130), (signal.SIGHUP, 130)):
            self.put_old_lock()
            proc = self.spawn_lock()
            self.assertEqual(self.lock_text().strip(), self.NEW, "the new lock file is in place until the policy has seen it")
            proc.send_signal(sig)
            out, _ = proc.communicate(timeout=20)
            self.assertEqual(proc.returncode, code, sig)
            self.assertEqual(self.lock_text(), self.OLD, f"{sig.name}: the old lock file is back")
            self.assertEqual(self.leftovers(), [], f"{sig.name}: no note and no half written file is left")
            self.assertIn("interrupted: the lock file is back as it was", out)

    def test_a_lock_that_fails_after_mise_puts_the_old_lock_file_back(self):
        self.put_old_lock()
        data = os.path.join(self.tmp.name, "tools.json")
        with open(data, "w") as f:
            f.write("this is not json")  # garbage where the audit expects data: it raises
        env = {
            "HOME": self.home, "PATH": self.bin + ":/usr/bin:/bin", "QUARKOS_SHARE": SHARE, "QUARKOS_UI_COLOR": "0",
            "NO_COLOR": "1", "COLUMNS": "64", "LANG": "C.UTF-8", "FAKE_JSON": data, "FAKE_LOCK": self.NEW, "FAKE_PAUSE": "",
        }
        r = subprocess.run([sys.executable, "-I", SCRIPT, "lock"], env=env, capture_output=True, text=True, timeout=30)
        self.assertNotEqual(r.returncode, 0, r.stdout)
        self.assertEqual(self.lock_text(), self.OLD, "the lock file of a run that ended in an error is the old one")
        self.assertEqual(self.leftovers(), [])

    def test_a_killed_lock_leaves_a_note_that_audit_reports_and_the_next_lock_uses(self):
        self.put_old_lock()
        proc = self.spawn_lock()
        os.killpg(proc.pid, signal.SIGKILL)
        proc.communicate(timeout=20)
        self.assertEqual(self.lock_text().strip(), self.NEW, "nothing could put the file back")
        self.assertEqual(self.leftovers(), ["mise.lock.quarkos-pending"])
        code, out, _ = self.run_tools("audit", tools=[SIGNED])
        self.assertEqual(code, 1, "the audit does not pass while an unchecked lock file may be in place")
        self.assertIn("a lock was stopped before it was checked", out)
        # the next lock puts the saved file back first, then locks again and is accepted
        code, out, _ = self.run_tools("lock", tools=[SIGNED], lock='[tools.sofka]\nversion = "0.4.0"')
        self.assertEqual(code, 0, out)
        self.assertIn("an earlier lock was stopped", out)
        self.assertIn("0.3.0 -> 0.4.0", out, "the changes are measured against the saved file, not the unchecked one")
        self.assertEqual(self.leftovers(), [])

    def test_a_lock_is_written_whole_or_not_at_all(self):
        self.put_old_lock()
        code, out, _ = self.run_tools("lock", tools=[SIGNED, SUMMED], lock=self.NEW)
        self.assertEqual(code, 1)
        self.assertEqual(self.lock_text(), self.OLD)
        self.assertEqual(self.leftovers(), [], "the file written through is not left behind")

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
