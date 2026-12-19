#!/usr/bin/env python3
"""ci/policy/grype-evidence.py: an accepted Go finding fails when govulncheck finds the vulnerable function in the program, unless the
line is marked reviewed. govulncheck is replaced by a function that gives a fixed answer, so this runs without it.
Run: python3 tests/test_grype_evidence.py"""
import importlib.util
import json
import os
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("evidence", os.path.join(HERE, "..", "ci", "policy", "grype-evidence.py"))
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)

POLICY = """ignore:
# a comment
  - vulnerability: GO-2026-0001
    package:
      location: /usr/bin/tool
      name: stdlib
      version: go1.27.0   # fixed in go 1.27.5
  - vulnerability: GHSA-aaaa-bbbb-cccc   # reviewed: only encodes
    package:
      location: /usr/bin/tool
      name: example.org/lib
      version: v1.0.0
  - package:
      location: /sysroot/**
  - vulnerability: CVE-2026-9999
    package:
      type: linux-kernel
  - vulnerability: GO-2026-0002
    package:
      location: /usr/bin/elsewhere
      name: stdlib
      version: go1.27.0
"""


def tree(files):
    root = tempfile.mkdtemp()
    for rel, data in files.items():
        path = os.path.join(root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(data)
    return root


def rules(text=POLICY):
    with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as fh:
        fh.write(text)
    return ev.parse_rules(fh.name)


def fake(answer):
    return lambda binary: answer


class Parsing(unittest.TestCase):
    def test_rules_have_their_fields_and_the_marker(self):
        r = rules()
        by = {x["vulnerability"]: x for x in r}
        self.assertEqual(by["GO-2026-0001"]["location"], "/usr/bin/tool")
        self.assertEqual(by["GO-2026-0001"]["version"], "go1.27.0")
        self.assertIsNone(by["GO-2026-0001"]["reviewed"])
        self.assertEqual(by["GHSA-aaaa-bbbb-cccc"]["reviewed"], "only encodes")

    def test_a_rule_without_a_vulnerability_is_kept_apart(self):
        r = rules()
        self.assertEqual([x["location"] for x in r if x["vulnerability"] == ""], ["/sysroot/**"])

    def test_govulncheck_output_is_read_with_aliases_and_calls(self):
        stream = json.dumps({"osv": {"id": "GO-1", "aliases": ["CVE-1", "GHSA-1"]}}) + "\n" + json.dumps(
            {"finding": {"osv": "GO-1", "trace": [{"module": "m"}]}}) + json.dumps(
            {"finding": {"osv": "GO-1", "trace": [{"module": "m", "package": "p", "function": "F"}]}})
        got = ev.parse_govulncheck(stream)
        self.assertEqual(got["GO-1"]["aliases"], {"CVE-1", "GHSA-1"})
        self.assertEqual(got["GO-1"]["calls"], [("p", "F")])


class InTheBinary(unittest.TestCase):
    blob = b"\x00example.org/lib.Plain\x00example.org/lib.(*Type).Method\x00example.org/lib.Type.Value\x00example.org/lib.PlainX\x00"

    def test_a_function_is_found_in_its_three_spellings(self):
        for fn in ("Plain", "Method", "Value"):
            self.assertTrue(ev.in_binary(self.blob, "example.org/lib", fn), fn)

    def test_a_longer_name_or_another_package_is_not_a_match(self):
        self.assertFalse(ev.in_binary(self.blob, "example.org/lib", "Pla"))
        self.assertFalse(ev.in_binary(self.blob, "example.org/other", "Plain"))

    def test_a_wildcard_placeholder_is_not_a_function(self):
        self.assertFalse(ev.in_binary(b"x/crypto/openpgp.org/x/crypto/openpgp/*", "x/crypto/openpgp", "org/x/crypto/openpgp/*"))


class Checking(unittest.TestCase):
    tool = b"\x00example.org/lib.Plain\x00net/http.Serve\x00"

    def run_check(self, answer, text=POLICY, files=None):
        root = tree(files if files is not None else {"usr/bin/tool": self.tool})
        return ev.check(rules(text), root, fake(answer))

    def test_no_call_passes(self):
        failures, reviewed, checked, skipped = self.run_check({"GO-2026-0001": {"aliases": set(), "calls": []}})
        self.assertEqual((failures, reviewed), ([], []))
        self.assertEqual(checked, 2)

    def test_a_call_that_is_in_the_binary_fails(self):
        failures, _, _, _ = self.run_check({"GO-2026-0001": {"aliases": set(), "calls": [("net/http", "Serve")]}})
        self.assertEqual([f[0]["vulnerability"] for f in failures], ["GO-2026-0001"])

    def test_a_call_that_is_not_in_the_binary_is_not_evidence(self):
        failures, _, _, _ = self.run_check({"GO-2026-0001": {"aliases": set(), "calls": [("net/http", "NotThere")]}})
        self.assertEqual(failures, [])

    def test_a_reviewed_call_passes_and_is_reported(self):
        failures, reviewed, _, _ = self.run_check({"GO-9": {"aliases": {"GHSA-aaaa-bbbb-cccc"}, "calls": [("example.org/lib", "Plain")]}})
        self.assertEqual(failures, [])
        self.assertEqual([r[0]["vulnerability"] for r in reviewed], ["GHSA-aaaa-bbbb-cccc"])

    def test_an_alias_of_the_advisory_is_matched(self):
        failures, _, _, _ = self.run_check({"GO-9": {"aliases": {"GO-2026-0001"}, "calls": [("net/http", "Serve")]}})
        self.assertEqual([f[0]["vulnerability"] for f in failures], ["GO-2026-0001"])

    def test_a_program_that_is_not_in_the_tree_is_skipped_not_failed(self):
        failures, _, checked, skipped = self.run_check({}, files={"usr/bin/tool": self.tool})
        self.assertEqual(skipped, ["/usr/bin/elsewhere"])
        self.assertEqual(failures, [])

    def test_a_path_rule_and_a_kernel_rule_are_not_checked(self):
        _, _, checked, skipped = self.run_check({}, files={"usr/bin/tool": self.tool})
        self.assertEqual(checked, 2)
        self.assertNotIn("/sysroot/**", skipped)

    def test_govulncheck_that_cannot_run_stops_the_check(self):
        def broken(binary):
            raise RuntimeError("govulncheck failed")
        with self.assertRaises(RuntimeError):
            ev.check(rules(), tree({"usr/bin/tool": self.tool}), broken)


class Main(unittest.TestCase):
    def test_exit_code_follows_the_failures(self):
        root = tree({"usr/bin/tool": b"\x00net/http.Serve\x00"})
        with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as fh:
            fh.write(POLICY)
        self.assertEqual(ev.main(fh.name, root, fake({"GO-2026-0001": {"aliases": set(), "calls": [("net/http", "Serve")]}})), 1)
        self.assertEqual(ev.main(fh.name, root, fake({})), 0)


if __name__ == "__main__":
    unittest.main()
