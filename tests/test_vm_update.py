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


def run_snippet(policy_path):
    """the python of the guest script, run on a copy of that policy file: returns the file as it is afterwards"""
    snippet = re.search(r"python3 - << 'PY'\n(.*?)\nPY\n", run_update.trust_script(), re.S).group(1)
    with tempfile.TemporaryDirectory() as d:
        copy = os.path.join(d, "policy.json")
        with open(policy_path, encoding="utf-8") as fh, open(copy, "w", encoding="utf-8") as out:
            out.write(fh.read())
        subprocess.run([sys.executable, "-I", "-c", snippet.replace("/etc/containers/policy.json", copy)], check=True, capture_output=True)
        with open(copy, encoding="utf-8") as fh:
            return json.load(fh)


class Trust(unittest.TestCase):
    def test_the_guest_learns_the_registry_its_signatures_and_the_scopes_for_the_keys(self):
        s = run_update.trust_script()
        for part in ("10.0.2.2 vmreg.test", 'location = "vmreg.test:5000"', "insecure = true", "use-sigstore-attachments: true",
                     "vmreg.test:5000/quarkos-vmtest", "/etc/pki/containers/vmtest-stable.pub", "/etc/pki/containers/vmtest-testing.pub",
                     "restorecon"):
            self.assertIn(part, s)

    def test_the_test_registry_gets_a_copy_of_the_production_scopes_with_the_keys_of_the_test(self):
        with open(POLICY, encoding="utf-8") as fh:
            before = json.load(fh)
        after = run_snippet(POLICY)
        docker, prod = after["transports"]["docker"], before["transports"]["docker"]
        repo = docker["vmreg.test:5000/quarkos-vmtest"][0]
        self.assertEqual(repo["keyPath"], "/etc/pki/containers/vmtest-stable.pub", "the repository, and with it the tag stable: the stable key only")
        testing = docker["vmreg.test:5000/quarkos-vmtest:testing"][0]
        self.assertEqual(testing["keyPaths"], ["/etc/pki/containers/vmtest-stable.pub", "/etc/pki/containers/vmtest-testing.pub"],
                         "the tag testing: the stable key or the testing key")
        self.assertEqual(testing["signedIdentity"], prod["ghcr.io/htcosta/quarkos:testing"][0]["signedIdentity"])
        self.assertNotIn("vmreg.test:5000/quarkos-vmtest-installer", " ".join(docker), "only the scopes of the image repository are copied")

    def test_every_production_entry_stays_as_it_was(self):
        with open(POLICY, encoding="utf-8") as fh:
            before = json.load(fh)
        after = run_snippet(POLICY)
        self.assertEqual(after["default"], [{"type": "reject"}])
        for scope in [s for s in after["transports"]["docker"] if s.startswith("vmreg.test")]:
            del after["transports"]["docker"][scope]
        self.assertEqual(after, before, "something of the shipped policy changed")

    def test_a_policy_without_a_scope_for_the_testing_tag_gives_the_test_registry_none(self):
        # this is how the test fails on an image whose policy has only one key: the step that looks
        # for the scope of the testing tag says so
        with tempfile.TemporaryDirectory() as d:
            old = os.path.join(d, "old.json")
            with open(POLICY, encoding="utf-8") as fh:
                policy = json.load(fh)
            del policy["transports"]["docker"]["ghcr.io/htcosta/quarkos:testing"]
            with open(old, "w", encoding="utf-8") as fh:
                json.dump(policy, fh)
            after = run_snippet(old)
        self.assertNotIn("vmreg.test:5000/quarkos-vmtest:testing", after["transports"]["docker"])


class Classify(unittest.TestCase):
    def test_rejections_of_the_policy_a_registry_not_reached_and_success(self):
        self.assertEqual(run_update.classify(1, "Error: Source image rejected: A signature was required, but no signature exists"), "policy")
        self.assertEqual(run_update.classify(1, "Signature validation failed: signature does not verify with key"), "policy")
        self.assertEqual(run_update.classify(1, "Get https://x/v2/: dial tcp 10.0.2.2:5000: connect: connection refused"), "network")
        self.assertEqual(run_update.classify(0, "Queued for next boot"), "ok")
        self.assertTrue(run_update.classify(1, "Error: disk full").startswith("other: Error: disk full"))


class Status(unittest.TestCase):
    def test_booted_staged_and_rollback_are_read_from_bootc_status(self):
        status = {"status": {"booted": {"image": {"image": {"image": "vmreg.test:5000/quarkos-vmtest:stable"}, "imageDigest": "sha256:a"}},
                             "staged": {"image": {"image": {"image": "vmreg.test:5000/quarkos-vmtest:testing"}, "imageDigest": "sha256:b"}},
                             "rollback": {"image": {"imageDigest": "sha256:c"}}}}
        got = run_update.bootc_status(FakeGuest(json.dumps(status)))
        self.assertEqual(got, {"booted": "sha256:a", "staged": "sha256:b", "rollback": "sha256:c",
                               "follows": "vmreg.test:5000/quarkos-vmtest:stable",
                               "staged_follows": "vmreg.test:5000/quarkos-vmtest:testing"})

    def test_nothing_staged_is_none_and_garbage_is_an_empty_answer(self):
        status = {"status": {"booted": {"image": {"imageDigest": "sha256:a"}}, "staged": None, "rollback": None}}
        self.assertIsNone(run_update.bootc_status(FakeGuest(json.dumps(status)))["staged"])
        self.assertEqual(run_update.bootc_status(FakeGuest("not json")), {})


class Sequence:
    """a guest that answers each call of run with the next answer"""
    def __init__(self, *answers):
        self.answers, self.commands = list(answers), []

    def run(self, command, timeout=60):
        self.commands.append(command)
        return self.answers.pop(0)


def status_text(staged=None, follows=None):
    s = {"status": {"booted": {"image": {"imageDigest": "sha256:a"}}, "rollback": None,
                    "staged": {"image": {"image": {"image": follows}, "imageDigest": staged}} if staged else None}}
    return json.dumps(s)


class Upgrade(unittest.TestCase):
    def test_a_switch_is_accepted_when_the_staged_image_is_the_one_and_comes_from_the_tag(self):
        steps = run_update.Steps()
        g = Sequence((0, "Queued for next boot"), (0, status_text("sha256:e", "vmreg.test:5000/quarkos-vmtest:testing")))
        self.assertTrue(run_update.upgrade(g, steps, "x", "ok", "sha256:e", cmd="bootc switch vmreg.test:5000/quarkos-vmtest:testing",
                                           staged_follows="vmreg.test:5000/quarkos-vmtest:testing"))
        self.assertTrue(g.commands[0].startswith("bootc switch "))
        self.assertIn("staged: sha256:e from testing", steps.rows[0]["detail"])

    def test_a_staged_image_that_comes_from_another_tag_is_not_accepted(self):
        steps = run_update.Steps()
        g = Sequence((0, "Queued"), (0, status_text("sha256:e", "vmreg.test:5000/quarkos-vmtest:stable")))
        self.assertFalse(run_update.upgrade(g, steps, "x", "ok", "sha256:e", cmd="bootc switch r", staged_follows="vmreg.test:5000/quarkos-vmtest:testing"))

    def test_a_rejection_means_the_policy_said_no_and_nothing_is_staged(self):
        steps = run_update.Steps()
        g = Sequence((1, "Error: Source image rejected: A signature was required"), (0, status_text()))
        self.assertTrue(run_update.upgrade(g, steps, "x", "policy", cmd="bootc switch r"))
        steps = run_update.Steps()
        g = Sequence((0, "Queued"), (0, status_text("sha256:c", "x:testing")))
        self.assertFalse(run_update.upgrade(g, steps, "x", "policy", cmd="bootc switch r"), "an unsigned image that was staged is a failure")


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
        self.assertEqual(data["image"]["target"], "vmreg.test:5000/quarkos-vmtest:stable")
        self.assertEqual(data["disk"]["device"], "/dev/vda")

    def test_without_a_target_there_is_no_image_section(self):
        self.assertNotIn("image", tomllib.loads(run_install.answers_file("passphrase", "pp", "1234", "pw")))


if __name__ == "__main__":
    unittest.main()
