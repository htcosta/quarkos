"""tests of ci/vm/run_update.py: what the guest is told, how answers are classified, and the report"""
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "ci", "vm"))
import run_install  # noqa: E402
import run_update  # noqa: E402

POLICY = os.path.join(HERE, "..", "system_files", "etc", "containers", "policy.json")


class FakeGuest:
    def __init__(self, text, rc=0):
        self.text, self.rc = text, rc

    def run(self, command, timeout=60):
        return self.rc, self.text


class Trust(unittest.TestCase):
    def test_the_guest_learns_the_registry_its_signatures_and_a_scope_for_the_key(self):
        s = run_update.trust_script()
        for part in ("10.0.2.2 vmreg.test", 'location = "vmreg.test:5000"', "insecure = true", "use-sigstore-attachments: true",
                     "vmreg.test:5000/quarkos-vmtest", "/etc/pki/containers/vmtest-cosign.pub", "restorecon"):
            self.assertIn(part, s)

    def test_the_policy_snippet_adds_a_scope_and_leaves_every_production_entry_alone(self):
        s = run_update.trust_script()
        snippet = re.search(r"python3 - << 'PY'\n(.*?)\nPY\n", s, re.S).group(1)
        with tempfile.TemporaryDirectory() as d:
            copy = os.path.join(d, "policy.json")
            with open(POLICY, encoding="utf-8") as fh, open(copy, "w", encoding="utf-8") as out:
                out.write(fh.read())
            subprocess.run([sys.executable, "-I", "-c", snippet.replace("/etc/containers/policy.json", copy)], check=True)
            with open(POLICY, encoding="utf-8") as fh:
                before = json.load(fh)
            with open(copy, encoding="utf-8") as fh:
                after = json.load(fh)
        self.assertEqual(after["default"], [{"type": "reject"}])
        scope = after["transports"]["docker"].pop("vmreg.test:5000/quarkos-vmtest")
        self.assertEqual(scope[0]["type"], "sigstoreSigned")
        self.assertEqual(scope[0]["keyPath"], "/etc/pki/containers/vmtest-cosign.pub")
        self.assertEqual(after, before, "something of the shipped policy changed")

    def test_the_test_never_touches_the_production_scope(self):
        s = run_update.trust_script()
        self.assertNotIn("ghcr.io", s)
        self.assertNotIn("quarkos-cosign.pub", s)


class Classify(unittest.TestCase):
    def test_rejections_of_the_policy_a_registry_not_reached_and_success(self):
        self.assertEqual(run_update.classify(1, "Error: Source image rejected: A signature was required, but no signature exists"), "policy")
        self.assertEqual(run_update.classify(1, "Signature validation failed: signature does not verify with key"), "policy")
        self.assertEqual(run_update.classify(1, "Get https://x/v2/: dial tcp 10.0.2.2:5000: connect: connection refused"), "network")
        self.assertEqual(run_update.classify(0, "Queued for next boot"), "ok")
        self.assertTrue(run_update.classify(1, "Error: disk full").startswith("other: Error: disk full"))


class Status(unittest.TestCase):
    def test_booted_staged_and_rollback_are_read_from_bootc_status(self):
        status = {"status": {"booted": {"image": {"image": {"image": "vmreg.test:5000/quarkos-vmtest:channel"}, "imageDigest": "sha256:a"}},
                             "staged": {"image": {"imageDigest": "sha256:b"}}, "rollback": {"image": {"imageDigest": "sha256:c"}}}}
        got = run_update.bootc_status(FakeGuest(json.dumps(status)))
        self.assertEqual(got, {"booted": "sha256:a", "staged": "sha256:b", "rollback": "sha256:c",
                               "follows": "vmreg.test:5000/quarkos-vmtest:channel"})

    def test_nothing_staged_is_none_and_garbage_is_an_empty_answer(self):
        status = {"status": {"booted": {"image": {"imageDigest": "sha256:a"}}, "staged": None, "rollback": None}}
        self.assertIsNone(run_update.bootc_status(FakeGuest(json.dumps(status)))["staged"])
        self.assertEqual(run_update.bootc_status(FakeGuest("not json")), {})


class Report(unittest.TestCase):
    def test_a_passing_run_and_a_failing_one(self):
        steps = run_update.Steps()
        steps.add("it boots image A", True, "mark 'A'")
        self.assertIn("**PASS**", run_update.render("img", steps))
        steps.add("the tag moves to an unsigned image: rejected", False, "bootc upgrade: ok; staged: sha256:c")
        page = run_update.render("img", steps)
        self.assertIn("**FAIL**: the tag moves to an unsigned image: rejected", page)
        self.assertIn("**FAILED**", page)
        self.assertTrue(steps.failed)

    def test_a_detail_with_a_pipe_does_not_break_the_table(self):
        steps = run_update.Steps()
        steps.add("x", True, "a | b")
        self.assertNotIn("a | b", run_update.render("img", steps))


class Answers(unittest.TestCase):
    def test_the_target_goes_into_the_image_section_and_the_file_is_valid_toml(self):
        text = run_install.answers_file("passphrase", "pp", "1234", "pw", target=run_update.CHANNEL)
        data = tomllib.loads(text)
        self.assertEqual(data["image"]["target"], "vmreg.test:5000/quarkos-vmtest:channel")
        self.assertEqual(data["disk"]["device"], "/dev/vda")

    def test_without_a_target_there_is_no_image_section(self):
        self.assertNotIn("image", tomllib.loads(run_install.answers_file("passphrase", "pp", "1234", "pw")))


if __name__ == "__main__":
    unittest.main()
