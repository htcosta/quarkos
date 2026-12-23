"""tests of ci/policy/osv-gate.py: a High or Critical finding fails the deps stage when a fix exists,
and is only listed when there is none"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

POLICY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ci", "policy", "osv-gate.py")
spec = importlib.util.spec_from_file_location("osv_gate", POLICY)
og = importlib.util.module_from_spec(spec)
spec.loader.exec_module(og)


def package(name="domutils", version="3.2.2", findings=()):
    """findings: (id, rating, fixed version or None, package the advisory is about)"""
    groups, vulns = [], []
    for vid, rating, fixed, about in findings:
        groups.append({"ids": [vid], "aliases": [vid], "max_severity": rating})
        events = [{"introduced": "0"}] + ([{"fixed": fixed}] if fixed else [{"last_affected": "9.9"}])
        vulns.append({"id": vid, "affected": [{"package": {"name": about or name, "ecosystem": "npm"}, "ranges": [{"events": events, "type": "SEMVER"}]}]})
    return {"package": {"name": name, "version": version, "ecosystem": "npm"}, "groups": groups, "vulnerabilities": vulns}


def report(*packages):
    return {"results": [{"source": {"path": "x", "type": "lockfile"}, "packages": list(packages)}]}


class Rule(unittest.TestCase):
    def test_a_high_finding_with_a_fixed_version_fails(self):
        fixable, unfixable = og.judge(report(package(findings=[("GHSA-1", "7.5", "4.1.0", None)])))
        self.assertEqual((len(fixable), len(unfixable)), (1, 0))
        self.assertIn("domutils 3.2.2: GHSA-1, rated 7.5", fixable[0])

    def test_a_critical_finding_without_a_fixed_version_is_listed_and_does_not_fail(self):
        fixable, unfixable = og.judge(report(package(findings=[("GHSA-2", "9.8", None, None)])))
        self.assertEqual((len(fixable), len(unfixable)), (0, 1))

    def test_a_finding_below_seven_is_ignored_with_or_without_a_fix(self):
        fixable, unfixable = og.judge(report(package(findings=[("GHSA-3", "5.3", "4.1.0", None), ("GHSA-4", "6.9", None, None)])))
        self.assertEqual((fixable, unfixable), ([], []))

    def test_a_fix_of_another_package_does_not_count(self):
        # the advisory names a fixed version, but of a different package: nothing to raise here
        fixable, unfixable = og.judge(report(package(findings=[("GHSA-5", "8.0", "2.0", "something-else")])))
        self.assertEqual((len(fixable), len(unfixable)), (0, 1))

    def test_a_finding_with_no_rating_is_not_judged(self):
        self.assertEqual(og.judge(report(package(findings=[("GHSA-6", "", "1.0", None), ("GHSA-7", "n/a", "1.0", None)]))), ([], []))

    def test_both_kinds_in_one_report_are_told_apart(self):
        fixable, unfixable = og.judge(report(package(findings=[("A", "7.0", "1", None), ("B", "9.0", None, None)]), package("pnpm", "12.3.4", [("C", "10.0", "12.10.0", None)])))
        self.assertEqual(len(fixable), 2)
        self.assertEqual(len(unfixable), 1)

    def test_an_empty_report_and_a_report_with_no_results_have_nothing(self):
        self.assertEqual(og.judge({}), ([], []))
        self.assertEqual(og.judge({"results": None}), ([], []))
        self.assertEqual(og.judge(report()), ([], []))


class Program(unittest.TestCase):
    def run_gate(self, content):
        d = tempfile.mkdtemp()
        path = os.path.join(d, "osv.json")
        if content is not None:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(content)
        return subprocess.run([sys.executable, "-I", POLICY, path], capture_output=True, text=True)

    def test_exit_status_and_words(self):
        bad = self.run_gate(json.dumps(report(package(findings=[("GHSA-1", "7.5", "4.1.0", None)]))))
        self.assertEqual(bad.returncode, 1)
        self.assertIn("HAS A FIXED VERSION, raise it", bad.stdout)
        ok = self.run_gate(json.dumps(report(package(findings=[("GHSA-2", "9.8", None, None)]))))
        self.assertEqual(ok.returncode, 0)
        self.assertIn("no fixed version yet (listed, does not fail)", ok.stdout)
        clean = self.run_gate(json.dumps(report()))
        self.assertEqual(clean.returncode, 0)

    def test_a_report_that_cannot_be_read_fails(self):
        self.assertEqual(self.run_gate(None).returncode, 1)
        self.assertEqual(self.run_gate("not json").returncode, 1)
        self.assertIn("nothing was checked", self.run_gate("").stdout)


if __name__ == "__main__":
    unittest.main()
