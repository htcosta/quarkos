"""Tests of ci/advisories.py with made up answers: no network."""
import contextlib
import importlib.util
import io
import os
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("advisories", os.path.join(ROOT, "ci", "advisories.py"))
adv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adv)


def run(osv=(), github=(), accepted="", locked=True):
    def get(url, body=None):
        if url == adv.OSV:
            return {"vulns": [{"id": i} for i in osv]}
        return [{"ghsa_id": i, "vulnerabilities": [{"vulnerable_version_range": r}]} for i, r in github]

    with tempfile.TemporaryDirectory() as tmp:
        os.mkdir(os.path.join(tmp, "tools"))
        for path, text in (("tools/age.toml", 'name = "age"\nrepo = "a/age"\nosv = "Go:filippo.io/age"\n'),
                           ("lock.toml", '[age]\ntag = "v1.4.0"\n' if locked else ""),
                           ("accepted.toml", "[accepted]\n" + accepted)):
            with open(os.path.join(tmp, path), "w") as f:
                f.write(text)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = adv.main(["advisories.py", "--lock", f"{tmp}/lock.toml", "--manifests", f"{tmp}/tools",
                             "--accepted", f"{tmp}/accepted.toml"], get=get)
    return code, out.getvalue()


class Advisories(unittest.TestCase):
    def test_nothing_known(self):
        self.assertEqual(run()[0], 0)

    def test_osv_and_the_project_are_both_asked(self):
        self.assertEqual(run(osv=["GO-1"])[0], 1)
        self.assertEqual(run(github=[("GHSA-1", "< 1.5.0")])[0], 1)
        self.assertEqual(run(github=[("GHSA-1", "< 1.4.0")])[0], 0)

    def test_an_accepted_one_passes_and_says_why(self):
        code, out = run(osv=["GO-1"], accepted='"GO-1" = "not built here"\n')
        self.assertEqual(code, 0)
        self.assertIn("not built here", out)

    def test_an_unlocked_program_is_named(self):
        self.assertIn("not checked", run(locked=False)[1])

    def test_ranges(self):
        for version, text, expected in (("1.4.0", ">= 1.0, < 1.4.1", True), ("1.4.0", "<= 1.3", False), ("1.4", "= 1.4.0", True),
                                        ("1.4.0", "all versions", True), ("1.4.0", None, True)):
            self.assertEqual(adv.in_range(version, text), expected, (version, text))

    def test_a_list_that_cannot_be_read_is_an_error(self):
        def broken(url, body=None):
            raise OSError("down")

        with self.assertRaises(OSError):
            adv.advisories_of("a/b", "Go", "x", "1", broken)


if __name__ == "__main__":
    unittest.main()
