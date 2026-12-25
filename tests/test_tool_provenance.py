#!/usr/bin/env python3
"""Tests of ci/policy/tool-provenance.py: the provenance of the tools of mise.lock."""
import importlib.util
import os
import shutil
import subprocess
import tempfile
import tomllib
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("tp", os.path.join(HERE, "..", "ci", "policy", "tool-provenance.py"))
tp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tp)


def plat(prov=None, url="https://x.test/f.tgz", checksum="sha256:" + "a" * 64):
    d = {"checksum": checksum, "url": url}
    if prov is not None:
        d["provenance"] = prov
    return d


def entry(*provs, version="1.0"):
    e = {"version": version}
    for i, p in enumerate(provs):
        e[f"platforms.p{i}"] = plat(p)
    return e


class Check(unittest.TestCase):
    def run_check(self, lock, policy):
        return tp.check({k: [v] for k, v in lock.items()}, policy)

    def test_a_tool_with_a_proof_everywhere_is_fine(self):
        fails, lines = self.run_check({"a": entry("github-attestations", "github-attestations")}, {})
        self.assertEqual(fails, [])
        self.assertIn("provenance recorded", lines[0])

    def test_a_proof_may_be_a_table(self):
        self.assertEqual(self.run_check({"a": entry({"slsa": {"url": "https://x.test/p"}})}, {})[0], [])

    def test_a_tool_without_a_proof_and_without_a_reason_fails(self):
        fails, _ = self.run_check({"a": entry(None, None)}, {})
        self.assertEqual(len(fails), 1)
        self.assertTrue(fails[0].startswith("a:"))

    def test_a_listed_tool_without_a_proof_is_accepted_with_its_reason(self):
        fails, lines = self.run_check({"a": entry(None)}, {"unverified": {"a": "publishes nothing at all"}})
        self.assertEqual(fails, [])
        self.assertIn("publishes nothing at all", lines[0])

    def test_a_listed_tool_that_gained_a_proof_must_leave_the_list(self):
        fails, _ = self.run_check({"a": entry("github-attestations")}, {"unverified": {"a": "publishes nothing at all"}})
        self.assertEqual(len(fails), 1)
        self.assertIn("delete", fails[0])

    def test_a_tool_that_comes_through_the_aqua_registry_fails(self):
        aqua = dict(entry("github-attestations"), backend="aqua:acme/tool")
        direct = dict(entry("github-attestations"), backend="github:acme/tool")
        fails, _ = self.run_check({"tool": aqua}, {})
        self.assertEqual(len(fails), 1)
        self.assertIn("aqua registry", fails[0])
        self.assertEqual(self.run_check({"tool": direct}, {})[0], [])

    def test_a_tool_that_lost_the_proof_of_some_platforms_fails(self):
        fails, _ = self.run_check({"a": entry("github-attestations", None)}, {})
        self.assertEqual(len(fails), 1)
        self.assertIn("some platforms", fails[0])

    def test_a_reason_is_needed_and_a_stale_line_is_found(self):
        fails, _ = self.run_check({"a": entry(None)}, {"unverified": {"a": "", "gone": "an old reason, long enough"}})
        self.assertEqual(len(fails), 2)

    def test_a_tool_without_files_is_held_to_its_pin(self):
        fails, lines = self.run_check({"npm:x": {"version": "1"}}, {})
        self.assertEqual(fails, [])
        self.assertIn("pin", lines[0])

    def test_a_tool_cannot_be_both_unverified_and_signed(self):
        fails, _ = self.run_check({"a": entry(None)}, {"unverified": {"a": "publishes nothing"}, "signed": {"a": {}}})
        self.assertTrue(any("both" in f for f in fails))

    def test_a_signed_tool_needs_no_proof_in_the_lock(self):
        self.assertEqual(self.run_check({"a": entry(None)}, {"signed": {"a": {}}})[0], [])

    def test_the_real_files_agree(self):
        with open(tp.LOCK, "rb") as fh:
            lock = tomllib.load(fh)["tools"]
        with open(tp.POLICY, "rb") as fh:
            policy = tomllib.load(fh)
        self.assertEqual(tp.check(lock, policy)[0], [])


@unittest.skipUnless(shutil.which("gpg"), "gpg is needed")
class Signed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.home = os.path.join(cls.tmp, "home")
        os.mkdir(cls.home, 0o700)
        cls.fps = {}
        for who in ("good", "other"):
            subprocess.run(["gpg", "--homedir", cls.home, "--batch", "--passphrase", "", "--quick-gen-key", f"{who} <{who}@x.test>",
                            "ed25519", "sign", "never"], check=True, capture_output=True)
            out = subprocess.run(["gpg", "--homedir", cls.home, "--list-keys", "--with-colons", f"{who}@x.test"],
                                 check=True, capture_output=True, text=True).stdout
            cls.fps[who] = next(ln.split(":")[9] for ln in out.splitlines() if ln.startswith("fpr"))
            path = os.path.join(cls.tmp, f"{who}.asc")
            with open(path, "wb") as fh:
                fh.write(subprocess.run(["gpg", "--homedir", cls.home, "--armor", "--export", cls.fps[who]],
                                        check=True, capture_output=True).stdout)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def sign(self, who, text, extra=()):
        r = subprocess.run(["gpg", "--homedir", self.home, "--batch", "--local-user", self.fps[who], "--clearsign", *extra],
                           input=text.encode(), capture_output=True, check=True)
        return r.stdout

    def key(self, who):
        return os.path.join(self.tmp, f"{who}.asc")

    def test_a_list_signed_by_the_pinned_key_is_read(self):
        text = f"{'a' * 64}  f.tgz\n"
        got = tp.verified_text(self.sign("good", text), self.key("good"), [self.fps["good"]])
        self.assertEqual(tp.list_sums(got), {"f.tgz": "a" * 64})

    def test_a_list_signed_by_another_key_is_refused(self):
        with self.assertRaises(RuntimeError):
            tp.verified_text(self.sign("other", "x\n"), self.key("good"), [self.fps["good"]])
        with self.assertRaises(RuntimeError):
            tp.verified_text(self.sign("other", "x\n"), self.key("other"), [self.fps["good"]])

    def test_a_key_file_with_more_or_other_keys_than_pinned_is_refused(self):
        both = os.path.join(self.tmp, "both.asc")
        with open(both, "wb") as fh:
            for who in ("good", "other"):
                with open(self.key(who), "rb") as src:
                    fh.write(src.read())
        with self.assertRaises(RuntimeError) as ctx:
            tp.verified_text(self.sign("good", "x\n"), both, [self.fps["good"]])
        self.assertIn("exactly", str(ctx.exception))

    def test_a_changed_list_is_refused(self):
        signed = self.sign("good", f"{'a' * 64}  f.tgz\n").replace(b"f.tgz", b"g.tgz")
        with self.assertRaises(RuntimeError):
            tp.verified_text(signed, self.key("good"), [self.fps["good"]])

    def test_text_before_or_after_the_message_is_refused(self):
        signed = self.sign("good", "x\n")
        for bad in (b"junk\n" + signed, signed + b"more text\n", signed + self.sign("good", "y\n")):
            with self.assertRaises(RuntimeError):
                tp.verified_text(bad, self.key("good"), [self.fps["good"]])

    def test_a_message_that_is_not_clear_signed_is_refused(self):
        r = subprocess.run(["gpg", "--homedir", self.home, "--batch", "--local-user", self.fps["good"], "--armor", "--sign"],
                           input=b"x\n", capture_output=True, check=True)
        with self.assertRaises(RuntimeError):
            tp.verified_text(r.stdout, self.key("good"), [self.fps["good"]])

    def lock(self, checksum, host="x.test"):
        return {"t": [{"version": "1.0", "platforms.p": plat(url=f"https://{host}/dl/t-1.0.tgz", checksum=checksum),
                       "platforms.q": plat(url="https://other.test/t-1.0-musl.tgz", checksum="sha256:" + "c" * 64)}]}

    def policy(self):
        return {"signed": {"t": {"list": "https://x.test/{version}/SUMS.asc", "keys": "good.asc", "hosts": ["x.test"],
                                 "fingerprints": [self.fps["good"]]}}}

    def run_lists(self, text, checksum):
        asked = []

        def get(url):
            asked.append(url)
            return self.sign("good", text)
        res = tp.signed_lists(self.lock(checksum), self.policy(), get, self.tmp)
        self.assertEqual(asked, ["https://x.test/1.0/SUMS.asc"])
        return res

    def test_files_that_agree_with_the_list_pass_and_other_hosts_are_not_compared(self):
        fails, lines = self.run_lists(f"{'b' * 64}  t-1.0.tgz\n", "sha256:" + "b" * 64)
        self.assertEqual(fails, [])
        self.assertTrue(any("not covered" in ln for ln in lines))

    def test_a_checksum_that_differs_from_the_signed_list_fails(self):
        fails, _ = self.run_lists(f"{'b' * 64}  t-1.0.tgz\n", "sha256:" + "d" * 64)
        self.assertEqual(len(fails), 1)

    def test_a_file_missing_from_the_list_fails(self):
        fails, _ = self.run_lists(f"{'b' * 64}  other.tgz\n", "sha256:" + "b" * 64)
        self.assertTrue(fails)

    def test_a_failed_download_fails(self):
        def get(url):
            raise RuntimeError("no network")
        fails, _ = tp.signed_lists(self.lock("sha256:" + "b" * 64), self.policy(), get, self.tmp)
        self.assertEqual(len(fails), 1)
        self.assertIn("no network", fails[0])

    def test_a_download_that_is_not_https_is_refused(self):
        with self.assertRaises(RuntimeError):
            tp.fetch("http://x.test/f")

    def test_the_real_policy_names_keys_that_are_the_pinned_ones(self):
        with open(tp.POLICY, "rb") as fh:
            policy = tomllib.load(fh)
        for tool, spec in policy["signed"].items():
            path = os.path.join(HERE, "..", "ci", "policy", spec["keys"])
            self.assertTrue(os.path.isfile(path), tool)
            with self.assertRaises(RuntimeError) as ctx:
                tp.verified_text(b"-----BEGIN PGP SIGNED MESSAGE-----\n\n-----BEGIN PGP SIGNATURE-----\n-----END PGP SIGNATURE-----\n",
                                 path, spec["fingerprints"])
            self.assertNotIn("exactly", str(ctx.exception), "the key file must hold exactly the pinned keys")


if __name__ == "__main__":
    unittest.main()
