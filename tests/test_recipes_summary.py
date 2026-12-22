"""tests of ci/policy/recipes-summary.py: the findings of the recipes' software, for each recipe"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ci", "policy"))
import importlib.util  # noqa: E402

spec = importlib.util.spec_from_file_location("recipes_summary", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ci", "policy", "recipes-summary.py"))
rs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rs)

ROOT = "/tmp/scan/var"


def match(path, severity, vid, fixed=None, name="golang.org/x/net", version="0.1.0"):
    fix = {"state": "fixed", "versions": [fixed]} if fixed else {"state": "not-fixed", "versions": []}
    return {"vulnerability": {"id": vid, "severity": severity, "fix": fix},
            "artifact": {"name": name, "version": version, "locations": [{"path": path}]}}


class Summary(unittest.TestCase):
    def test_a_finding_is_counted_for_the_recipe_whose_folder_holds_its_file(self):
        report = {"matches": [match("/netbird/versions/0.85.2/bin/netbird", "High", "GHSA-1", "0.2.0"),
                              match("/netbird/versions/0.85.2/bin/netbird", "Low", "CVE-2"),
                              match(ROOT + "/tailscale/versions/1.9/bin/tailscaled", "Critical", "CVE-3", "9.9")]}
        text, urgent = rs.summarize(report, ROOT, ["netbird", "tailscale", "twingate"])
        self.assertEqual(urgent, 2)
        self.assertIn("| netbird | 0 | 1 | 0 | 1 | 1 |", text)
        self.assertIn("| tailscale | 1 | 0 | 0 | 0 | 1 |", text)
        self.assertIn("| twingate | 0 | 0 | 0 | 0 | 0 |", text)

    def test_only_critical_and_high_findings_with_a_fix_are_listed_and_are_the_ones_counted(self):
        report = {"matches": [match("/a/x", "Critical", "CVE-NOFIX"), match("/a/x", "Medium", "CVE-MED", "2.0"),
                              match("/a/x", "High", "CVE-HI", "1.5")]}
        text, urgent = rs.summarize(report, ROOT, ["a"])
        self.assertEqual(urgent, 1)
        self.assertIn("a: High CVE-HI in golang.org/x/net 0.1.0, fixed in 1.5", text)
        self.assertNotIn("CVE-NOFIX in", text)
        self.assertNotIn("CVE-MED in", text)

    def test_a_finding_outside_every_recipe_still_shows(self):
        text, _ = rs.summarize({"matches": [match("/stray/file", "Low", "CVE-9")]}, ROOT, ["a"])
        self.assertIn("| (not in a recipe) | 0 | 0 | 0 | 1 | 0 |", text)

    def test_no_findings_is_a_table_of_zeros(self):
        text, urgent = rs.summarize({"matches": []}, ROOT, ["a", "b"])
        self.assertEqual(urgent, 0)
        self.assertIn("| a | 0 | 0 | 0 | 0 | 0 |", text)
        self.assertNotIn("Critical or High with a fix (at most", text)

    def test_the_list_of_one_recipe_is_cut_short_and_critical_comes_first(self):
        report = {"matches": [match("/a/x", "High", f"H-{i:02d}", "1") for i in range(12)] + [match("/a/x", "Critical", "C-1", "1")]}
        text, urgent = rs.summarize(report, ROOT, ["a"])
        self.assertEqual(urgent, 13)
        lines = [ln for ln in text.splitlines() if ln.startswith("- a:")]
        self.assertEqual(len(lines), rs.LISTED)
        self.assertIn("Critical C-1", lines[0])


if __name__ == "__main__":
    unittest.main()
