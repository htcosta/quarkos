#!/usr/bin/env python3
"""Tests of ci/policy/release-age.py: the minimum age of a release, and the checks that keep it."""
import contextlib
import datetime
import importlib.util
import io
import os
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("release_age", os.path.join(HERE, "..", "ci", "policy", "release-age.py"))
ra = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ra)
UTC = datetime.timezone.utc
NOW = datetime.datetime(2026, 12, 24, 12, 0, 0, tzinfo=UTC)


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.real = ra.POLICY

    def tearDown(self):
        ra.POLICY = self.real

    def write(self, name, text):
        path = os.path.join(self.tmp.name, name)
        with open(path, "w") as fh:
            fh.write(text)
        return path

    def policy(self, text):
        ra.POLICY = self.write("p.toml", text)


class Days(Case):
    def test_the_default_applies_to_every_consumer(self):
        self.policy("default_days = 4\n[overrides]\n[exceptions]\n")
        self.assertEqual(ra.days(), 4)
        for c in ra.CONSUMERS:
            self.assertEqual(ra.days(c), 4)

    def test_an_override_changes_one_consumer_only(self):
        self.policy('default_days = 5\n[overrides]\nimage-tools = 2\n')
        self.assertEqual(ra.days("image-tools"), 2)
        self.assertEqual(ra.days("dependabot"), 5)
        self.assertEqual(ra.days(), 5)

    def test_zero_is_allowed(self):
        self.policy("default_days = 0\n")
        self.assertEqual(ra.days(), 0)

    def test_bad_values_and_unknown_consumers_are_refused(self):
        for text in ('default_days = "5"\n', "default_days = -1\n", "default_days = 1.5\n", "default_days = true\n",
                     "[overrides]\nimage-tools = 2\n", "default_days = 5\n[overrides]\nimage-tools = -2\n",
                     "default_days = 5\n[overrides]\nthe-moon = 2\n"):
            self.policy(text)
            with self.assertRaises(SystemExit, msg=text):
                ra.days()

    def test_the_command_refuses_a_consumer_it_does_not_know(self):
        self.policy("default_days = 5\n")
        with self.assertRaises(SystemExit):
            ra.main(["x", "days", "the-moon"])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ra.main(["x", "nothing"]), 2)


class Dependabot(Case):
    def test_every_cooldown_must_be_the_policy(self):
        self.policy("default_days = 5\n")
        ok = self.write("d.yml", "    cooldown:\n      default-days: 5   # x\n    cooldown:\n      default-days: 5\n")
        self.assertEqual(ra.dependabot(ok), [])
        bad = self.write("d2.yml", "    cooldown:\n      default-days: 5\n    cooldown:\n      default-days: 7\n")
        errors = ra.dependabot(bad)
        self.assertEqual(len(errors), 1)
        self.assertIn("is 7", errors[0])

    def test_a_file_without_a_cooldown_is_refused(self):
        self.policy("default_days = 5\n")
        self.assertEqual(len(ra.dependabot(self.write("e.yml", "version: 2\n"))), 1)

    def test_the_override_for_dependabot_is_used(self):
        self.policy("default_days = 5\n[overrides]\ndependabot = 3\n")
        self.assertEqual(ra.dependabot(self.write("f.yml", "default-days: 3\n")), [])
        self.assertEqual(len(ra.dependabot(self.write("g.yml", "default-days: 5\n"))), 1)


class Tools(Case):
    LOCK = '[[tools.a]]\nversion = "1.0.0"\n[[tools.b]]\nversion = "2.0.0"\n[[tools."npm:c"]]\nversion = "3.0.0"\n'

    def run_tools(self, dates, policy="default_days = 5\n[exceptions]\n"):
        self.policy(policy)
        lock = self.write("mise.lock", self.LOCK)

        def lookup(name):
            r = dates[name]
            if isinstance(r, Exception):
                raise r
            return r
        return ra.tools(lock, NOW, lookup)

    @staticmethod
    def ago(days):
        return (NOW - datetime.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S.0Z")

    def test_old_enough_tools_pass(self):
        errors, notes = self.run_tools({"a": {"1.0.0": self.ago(5)}, "b": {"2.0.0": self.ago(40)},
                                        "npm:c": {"3.0.0": self.ago(6)}})
        self.assertEqual((errors, notes), ([], []))

    def test_a_tool_younger_than_the_minimum_fails_and_names_the_version(self):
        errors, _ = self.run_tools({"a": {"1.0.0": self.ago(4.9)}, "b": {"2.0.0": self.ago(40)},
                                    "npm:c": {"3.0.0": self.ago(1)}})
        self.assertEqual(len(errors), 2)
        self.assertTrue(errors[0].startswith("a@1.0.0:"))
        self.assertTrue(errors[1].startswith("npm:c@3.0.0:"))

    def test_an_exception_for_that_exact_version_allows_it_with_the_reason(self):
        young = {"a": {"1.0.0": self.ago(1)}, "b": {"2.0.0": self.ago(40)}, "npm:c": {"3.0.0": self.ago(40)}}
        errors, notes = self.run_tools(young, 'default_days = 5\n[exceptions]\n"a@1.0.0" = "fixes CVE-1"\n')
        self.assertEqual(errors, [])
        self.assertIn("fixes CVE-1", notes[0])
        errors, _ = self.run_tools(young, 'default_days = 5\n[exceptions]\n"a@0.9.0" = "an older version"\n')
        self.assertEqual(len(errors), 1)

    def test_a_missing_date_is_a_note_and_an_unreadable_one_is_an_error(self):
        errors, notes = self.run_tools({"a": {"1.0.0": None}, "b": {"2.0.0": self.ago(40)}, "npm:c": {}})
        self.assertEqual(errors, [])
        self.assertEqual(len(notes), 2)
        errors, _ = self.run_tools({"a": RuntimeError("no network"), "b": {"2.0.0": self.ago(40)},
                                    "npm:c": {"3.0.0": self.ago(40)}})
        self.assertEqual(len(errors), 1)
        self.assertIn("no network", errors[0])

    def test_dates_of_every_form_mise_gives_are_read(self):
        for text in ("2026-12-01T10:00:00.0Z", "2026-12-01T10:00:00Z", "2026-12-01T10:00:00.123456Z"):
            self.assertEqual(ra.parse_date(text).day, 1)


class RealFiles(unittest.TestCase):
    def test_the_policy_and_dependabot_agree(self):
        self.assertGreaterEqual(ra.days(), 1)
        self.assertEqual(ra.dependabot(), [])

    def test_the_image_tools_read_the_same_number(self):
        spec2 = importlib.util.spec_from_file_location("ft", os.path.join(HERE, "..", "build_files", "fetch-tools.py"))
        ft = importlib.util.module_from_spec(spec2)
        spec2.loader.exec_module(ft)
        os.environ.pop("QUARKOS_TOOLS_MIN_AGE_DAYS", None)
        self.assertEqual(ft.min_age_days(), ra.days("image-tools"))

    def test_every_pinned_tool_of_the_lock_file_is_looked_at(self):
        import tomllib
        with open(os.path.join(HERE, "..", "mise.lock"), "rb") as fh:
            names = set(tomllib.load(fh)["tools"])
        asked = []
        ra.tools(None, NOW, lambda n: asked.append(n) or {})
        self.assertEqual(set(asked), names)


if __name__ == "__main__":
    unittest.main()
