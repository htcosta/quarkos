"""tests of ci/stages/release.sh: the order of the steps and what stops them. The stage runs on a
scratch repository with a fake cosign and a fake skopeo that log every call, so the tests can say
what was signed and which tag was set, and in what order."""
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
DIGEST = "sha256:" + "a" * 64
OTHER = "sha256:" + "b" * 64

COSIGN = """#!/bin/sh
echo "cosign $*" >> "$CALLS"
exit 0
"""
SKOPEO = """#!/bin/sh
case "$1" in
  inspect)
    [ -n "$FAKE_ERR" ] && { echo "$FAKE_ERR" >&2; exit 1; }
    [ -n "$FAKE_HAVE" ] && { echo "$FAKE_HAVE"; exit 0; }
    echo "FATA[0000] Error parsing image name: reading manifest in registry.example: manifest unknown" >&2; exit 1 ;;
  login) cat > /dev/null; echo "skopeo login" >> "$CALLS" ;;
  copy) echo "skopeo copy $*" >> "$CALLS" ;;
esac
"""


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                   env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e", GIT_COMMITTER_NAME="t",
                            GIT_COMMITTER_EMAIL="t@e", GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null"))


def commit(cwd, name):
    with open(os.path.join(cwd, name), "w") as fh:
        fh.write(name)
    git(cwd, "add", name)
    git(cwd, "commit", "-q", "-m", name)


class Release(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.origin = os.path.join(self.tmp, "origin.git")
        self.work = os.path.join(self.tmp, "work")
        git(self.tmp, "init", "-q", "--bare", "-b", "main", self.origin)
        git(self.tmp, "clone", "-q", self.origin, self.work)
        git(self.work, "checkout", "-q", "-b", "main")
        os.makedirs(os.path.join(self.work, "ci/stages"))
        os.makedirs(os.path.join(self.work, "system_files/etc/pki/containers"))
        for f in ("ci/lib.sh", "ci/stages/release.sh"):
            shutil.copy(os.path.join(ROOT, f), os.path.join(self.work, f))
        for pub in ("quarkos-cosign.pub", "quarkos-cosign-testing.pub"):
            with open(os.path.join(self.work, "system_files/etc/pki/containers", pub), "w") as fh:
                fh.write("key")
        commit(self.work, "one")
        git(self.work, "tag", "20260101.1")
        commit(self.work, "two")
        git(self.work, "push", "-q", "origin", "main")
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)
        for name, text in (("cosign", COSIGN), ("skopeo", SKOPEO)):
            path = os.path.join(self.bin, name)
            with open(path, "w") as fh:
                fh.write(text)
            os.chmod(path, 0o755)
        self.calls = os.path.join(self.tmp, "calls")
        self.out = os.path.join(self.tmp, "out")
        os.makedirs(self.out)
        with open(os.path.join(self.out, "image.cdx.json"), "w") as fh:
            fh.write("{}")

    def run_stage(self, have="", sbom=True, key="k", channel=None, err=""):
        if not sbom:
            os.remove(os.path.join(self.out, "image.cdx.json"))
        env = dict(os.environ, PATH=self.bin + ":" + os.environ["PATH"], HOME=self.tmp, CALLS=self.calls, FAKE_HAVE=have, FAKE_ERR=err,
                   IMAGE="registry.example/quarkos", DIGEST=DIGEST, VERSION="20260102.1", CI_OUT=self.out,
                   REGISTRY="registry.example", REGISTRY_USER="u", REGISTRY_TOKEN="t", COSIGN_PRIVATE_KEY=key,
                   COSIGN_PASSWORD="p", GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null")
        env.pop("CI", None)
        env.pop("GITHUB_STEP_SUMMARY", None)
        env.pop("CHANNEL", None)
        if channel:
            env["CHANNEL"] = channel
        git(self.work, "tag", "-f", "20260102.1")
        p = subprocess.run(["bash", "ci/stages/release.sh"], cwd=self.work, env=env, capture_output=True, text=True)
        calls = []
        if os.path.exists(self.calls):
            with open(self.calls) as fh:
                calls = fh.read().splitlines()
        return p.returncode, calls, p.stdout + p.stderr

    def test_a_release_signs_attests_and_sets_both_tags_last(self):
        rc, calls, out = self.run_stage()
        self.assertEqual(rc, 0, out)
        kinds = [c.split()[1] if c.startswith("cosign") else " ".join(c.split()[:2]) for c in calls]
        self.assertEqual([k for k in kinds if k in ("sign", "attest", "skopeo copy")],
                         ["sign", "attest", "skopeo copy", "skopeo copy"])
        copies = [c for c in calls if c.startswith("skopeo copy")]
        self.assertTrue(copies[0].endswith("registry.example/quarkos:20260102.1"))
        self.assertTrue(copies[1].endswith("registry.example/quarkos:stable"))
        with open(os.path.join(self.out, "release-tag")) as fh:
            self.assertEqual(fh.read().strip(), "20260102.1")

    def test_a_commit_that_is_not_on_main_is_refused_before_the_key_is_used(self):
        git(self.work, "checkout", "-q", "-b", "other")
        commit(self.work, "three")
        rc, calls, out = self.run_stage()
        self.assertNotEqual(rc, 0)
        self.assertIn("not on main", out)
        self.assertFalse([c for c in calls if c.startswith("cosign sign") or c.startswith("skopeo copy")], calls)

    def test_a_commit_behind_another_release_is_refused(self):
        # main has moved on and a newer release exists: tagging the older commit would go back
        commit(self.work, "three")
        git(self.work, "tag", "20260103.1")
        git(self.work, "push", "-q", "origin", "main")
        git(self.work, "checkout", "-q", "main~1")
        rc, calls, out = self.run_stage()
        self.assertNotEqual(rc, 0)
        self.assertIn("never goes back", out)
        self.assertFalse([c for c in calls if c.startswith("cosign sign")], calls)

    def test_the_commit_of_the_last_release_can_be_released_again(self):
        git(self.work, "tag", "20260101.2")
        rc, calls, out = self.run_stage()
        self.assertEqual(rc, 0, out)
        with open(os.path.join(self.out, "release-notes.md")) as fh:
            self.assertIn("rebuilt with the current packages", fh.read())

    def test_an_older_version_of_the_same_commit_is_refused(self):
        git(self.work, "tag", "20260102.2")
        rc, calls, out = self.run_stage()
        self.assertNotEqual(rc, 0)
        self.assertIn("never goes back", out)
        self.assertFalse([c for c in calls if c.startswith("cosign sign")], calls)

    def test_a_missing_sbom_stops_the_release_before_any_tag(self):
        rc, calls, out = self.run_stage(sbom=False)
        self.assertNotEqual(rc, 0)
        self.assertIn("no SBOM", out)
        self.assertFalse([c for c in calls if c.startswith("skopeo copy")], calls)

    def test_a_failed_signature_sets_no_tag(self):
        rc, calls, out = self.run_stage(key="")
        self.assertNotEqual(rc, 0)
        self.assertFalse([c for c in calls if c.startswith("skopeo copy")], calls)

    def test_a_version_that_exists_with_another_image_is_never_replaced(self):
        rc, calls, out = self.run_stage(have=OTHER)
        self.assertNotEqual(rc, 0)
        self.assertIn("already exists", out)
        self.assertFalse([c for c in calls if c.startswith("skopeo copy")], calls)

    def test_a_registry_that_cannot_be_asked_does_not_mean_the_version_is_free(self):
        for err in ("dial tcp: lookup registry.example: no such host", "unauthorized: authentication required",
                    "context deadline exceeded"):
            rc, calls, out = self.run_stage(err=err)
            self.assertNotEqual(rc, 0, err)
            self.assertIn("cannot tell whether version", out)
            self.assertFalse([c for c in calls if c.startswith("skopeo copy")], calls)

    def test_a_version_that_does_not_exist_is_free(self):
        rc, calls, out = self.run_stage(err="FATA[0000] reading manifest 20260102.1 in registry.example/quarkos: manifest unknown")
        self.assertEqual(rc, 0, out)

    def test_the_same_image_under_the_same_version_can_be_released_again(self):
        # a release that stopped before "stable" moved is repaired by running it again
        rc, calls, out = self.run_stage(have=DIGEST)
        self.assertEqual(rc, 0, out)
        copies = [c for c in calls if c.startswith("skopeo copy")]
        self.assertEqual(len(copies), 1)
        self.assertTrue(copies[0].endswith(":stable"))


    def test_a_candidate_is_signed_with_the_testing_key_and_put_on_testing_never_on_stable(self):
        rc, calls, out = self.run_stage(channel="testing")
        self.assertEqual(rc, 0, out)
        copies = [c for c in calls if c.startswith("skopeo copy")]
        self.assertTrue(copies[0].endswith("registry.example/quarkos:20260102.1"))
        self.assertTrue(copies[1].endswith("registry.example/quarkos:testing"))
        self.assertFalse([c for c in calls if ":stable" in c], calls)
        verifies = [c for c in calls if c.startswith("cosign verify")]
        self.assertTrue(verifies)
        for c in verifies:
            self.assertIn("system_files/etc/pki/containers/quarkos-cosign-testing.pub", c)
            self.assertNotIn("quarkos-cosign.pub", c)
        with open(os.path.join(self.out, "release-tag")) as fh:
            self.assertEqual(fh.read().strip(), "20260102.1")

    def test_a_candidate_says_so_in_its_notes_and_the_stable_notes_stay_as_they_were(self):
        self.run_stage(channel="testing")
        with open(os.path.join(self.out, "release-notes.md")) as fh:
            candidate = fh.read()
        self.assertIn("a candidate", candidate)
        self.assertIn("bootc switch registry.example/quarkos:testing", candidate)
        self.run_stage()
        with open(os.path.join(self.out, "release-notes.md")) as fh:
            stable = fh.read()
        self.assertNotIn("candidate", stable)
        self.assertIn("the tag `stable` follows it", stable)
        self.assertIn("bootc switch registry.example/quarkos:stable", stable)

    def test_the_stable_release_verifies_with_the_stable_key_only(self):
        rc, calls, out = self.run_stage()
        self.assertEqual(rc, 0, out)
        for c in [c for c in calls if c.startswith("cosign verify")]:
            self.assertIn("quarkos-cosign.pub", c)
            self.assertNotIn("testing.pub", c)

    def test_a_candidate_is_refused_like_a_release_when_the_commit_is_not_on_main(self):
        git(self.work, "checkout", "-q", "-b", "other")
        commit(self.work, "three")
        rc, calls, out = self.run_stage(channel="testing")
        self.assertNotEqual(rc, 0)
        self.assertIn("not on main", out)
        self.assertFalse([c for c in calls if c.startswith("cosign sign")], calls)

    def test_a_channel_that_is_neither_is_refused_before_anything_is_done(self):
        rc, calls, out = self.run_stage(channel="beta")
        self.assertNotEqual(rc, 0)
        self.assertIn("CHANNEL is stable or testing", out)
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
