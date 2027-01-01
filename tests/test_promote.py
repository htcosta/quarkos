"""tests of ci/stages/promote.sh: what it checks before the stable key is used, the order of what it does
after, and that every refusal leaves everything as it was. cosign, skopeo and gh are fakes that record
their calls; git is real."""
import base64
import datetime
import json
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
IMAGE = "registry.example/quarkos"
VERSION = "20260102.1"
DIGEST, INSTALLER_DIGEST, STABLE_DIGEST = ("sha256:" + c * 64 for c in "abc")

COSIGN = """#!/bin/sh
echo "cosign $*" >> "$CALLS"
for a; do last=$a; done
case "$last" in *installer*) kind=installer ;; *) kind=image ;; esac
case "$1" in
  verify)
    case "$*" in
      *testing.pub*) [ -z "$FAKE_NO_TESTING_SIG" ] || exit 1 ;;
      *) [ -e "$STATE/signed-$kind" ] || exit 1 ;;
    esac ;;
  sign) touch "$STATE/signed-$kind" ;;
  attest) touch "$STATE/attested" ;;
  verify-attestation)
    case "$*" in
      *testing.pub*) echo "{\\"payload\\":\\"$FAKE_PAYLOAD\\"}" ;;
      *) [ -e "$STATE/attested" ] || exit 1 ;;
    esac ;;
esac
exit 0
"""
SKOPEO = """#!/bin/sh
case "$1" in
  login) cat > /dev/null; echo "skopeo login" >> "$CALLS" ;;
  copy) echo "skopeo copy $*" >> "$CALLS" ;;
  inspect)
    for a; do last=$a; done
    case "$*" in
      *image.version*) echo "$FAKE_STABLE_VERSION" ;;
      *Labels*) case "$last" in *:stable) echo "$FAKE_STABLE_REV" ;; *) echo "$FAKE_CAND_REV" ;; esac ;;
      *) case "$last" in
           *installer:*) [ -z "$FAKE_NO_INSTALLER" ] || exit 1; echo "$FAKE_INSTALLER_DIGEST" ;;
           *:stable) echo "$FAKE_STABLE_DIGEST" ;;
           *) echo "$FAKE_DIGEST" ;;
         esac ;;
    esac ;;
esac
"""
GH = """#!/bin/sh
case "$1 $2" in
  "run list") echo 4242 ;;
  "run view") printf '%s\\n' "gate=$FAKE_GATE" "candidate=success" "candidate-iso=success" "vmsoak=success" ;;
  "release view")
    case "$*" in
      *isPrerelease*) echo "$FAKE_PRE $FAKE_PUBLISHED" ;;
      *) cat "$BODY" ;;
    esac ;;
  "release list") echo "$FAKE_PREV" ;;
  "release edit") echo "gh release edit $*" >> "$CALLS" ;;
esac
"""
NOTES = f"""quarkos `{VERSION}`, a candidate: image `{IMAGE}:{VERSION}`, on the tag `testing`, not on `stable` until it is promoted.

Digest: `{DIGEST}`

A machine installed from the quarkos installer follows it with: `run0 bootc switch {IMAGE}:testing`

Changes:
- a candidate change (111)

Installer: image `{IMAGE}-installer:{VERSION}` (the tag `testing` follows it).
"""


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True,
                          env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e", GIT_COMMITTER_NAME="t",
                                   GIT_COMMITTER_EMAIL="t@e", GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null")).stdout.strip()


def commit(cwd, name):
    with open(os.path.join(cwd, name), "w") as fh:
        fh.write(name)
    git(cwd, "add", name)
    git(cwd, "commit", "-q", "-m", name)
    return git(cwd, "rev-parse", "HEAD")


class Promote(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.work = os.path.join(self.tmp, "work")
        os.makedirs(os.path.join(self.work, "ci/stages"))
        os.makedirs(os.path.join(self.work, "build_files"))
        os.makedirs(os.path.join(self.work, "system_files/etc/pki/containers"))
        for f in ("ci/lib.sh", "ci/stages/promote.sh", "ci/promote-notes.py", "ci/advisories.py", "build_files/blocked.toml"):
            shutil.copy(os.path.join(ROOT, f), os.path.join(self.work, f))
        for pub in ("quarkos-cosign.pub", "quarkos-cosign-testing.pub"):
            with open(os.path.join(self.work, "system_files/etc/pki/containers", pub), "w") as fh:
                fh.write("key")
        git(self.work, "init", "-q", "-b", "main")
        self.old_stable = commit(self.work, "one")
        git(self.work, "tag", "20260101.1")
        self.candidate = commit(self.work, "two")
        git(self.work, "tag", VERSION)
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)
        for name, text in (("cosign", COSIGN), ("skopeo", SKOPEO), ("gh", GH)):
            path = os.path.join(self.bin, name)
            with open(path, "w") as fh:
                fh.write(text)
            os.chmod(path, 0o755)
        self.calls, self.state, self.out = (os.path.join(self.tmp, n) for n in ("calls", "state", "out"))
        os.makedirs(self.state)
        os.makedirs(self.out)
        self.body = os.path.join(self.tmp, "body.md")
        with open(self.body, "w") as fh:
            fh.write(NOTES)
        payload = base64.b64encode(json.dumps({"predicate": {"bomFormat": "CycloneDX"}}).encode()).decode()
        self.payload = payload

    def run_stage(self, hours_old=72, skip_wait="false", reason="", version=VERSION, key="k", pre="true", **fake):
        published = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=hours_old)).strftime("%Y-%m-%dT%H:%M:%SZ")
        env = dict(os.environ, PATH=self.bin + ":" + os.environ["PATH"], HOME=self.tmp, CALLS=self.calls, STATE=self.state, CI_OUT=self.out,
                   IMAGE=IMAGE, VERSION=version, GITHUB_REPOSITORY="o/r", REGISTRY="registry.example", REGISTRY_USER="u",
                   REGISTRY_TOKEN="t", COSIGN_PRIVATE_KEY=key, COSIGN_PASSWORD="p", SKIP_WAIT=skip_wait, REASON=reason, BODY=self.body,
                   FAKE_DIGEST=DIGEST, FAKE_INSTALLER_DIGEST=INSTALLER_DIGEST, FAKE_STABLE_DIGEST=STABLE_DIGEST, FAKE_PAYLOAD=self.payload,
                   FAKE_STABLE_REV=self.old_stable, FAKE_CAND_REV=self.candidate, FAKE_GATE="success", FAKE_PRE=pre, FAKE_PUBLISHED=published,
                   FAKE_PREV="20260101.1", GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null")
        env.pop("CI", None)
        env.pop("GITHUB_STEP_SUMMARY", None)
        for k, v in fake.items():
            env["FAKE_" + k.upper()] = v
        p = subprocess.run(["bash", "ci/stages/promote.sh"], cwd=self.work, env=env, capture_output=True, text=True)
        calls = []
        if os.path.exists(self.calls):
            with open(self.calls) as fh:
                calls = fh.read().splitlines()
        return p.returncode, calls, p.stdout + p.stderr

    def assert_nothing_changed(self, calls):
        changed = [c for c in calls if c.startswith(("cosign sign", "cosign attest", "skopeo copy", "gh release edit"))]
        self.assertEqual(changed, [], "a refusal must leave everything as it was")

    # the promotion
    def test_a_promotion_signs_then_moves_stable_and_changes_the_page_last(self):
        rc, calls, out = self.run_stage()
        self.assertEqual(rc, 0, out)
        steps = [c.split()[1] if c.startswith("cosign") else " ".join(c.split()[:2]) for c in calls]
        acts = [s for s in steps if s in ("sign", "attest", "skopeo copy", "gh release")]
        self.assertEqual(acts, ["sign", "attest", "sign", "skopeo copy", "skopeo copy", "gh release"])
        copies = [c for c in calls if c.startswith("skopeo copy")]
        self.assertTrue(copies[0].endswith(f"{IMAGE}:stable"))
        self.assertTrue(copies[1].endswith(f"{IMAGE}-installer:stable"))
        self.assertIn("--preserve-digests", copies[0])
        self.assertIn(f"{IMAGE}@{DIGEST}", copies[0])
        self.assertIn(f"{IMAGE}-installer@{INSTALLER_DIGEST}", copies[1])

    def test_it_signs_the_digest_with_the_stable_key_and_never_the_testing_one(self):
        rc, calls, out = self.run_stage()
        self.assertEqual(rc, 0, out)
        for c in [c for c in calls if c.startswith(("cosign sign", "cosign attest"))]:
            self.assertIn("env://COSIGN_PRIVATE_KEY", c)
        self.assertTrue([c for c in calls if f"cosign sign" in c and f"{IMAGE}@{DIGEST}" in c])
        verifies = [c for c in calls if c.startswith("cosign verify ") and "testing.pub" in c]
        self.assertEqual(len(verifies), 2, "the testing signature of the image and of the installer")

    def test_the_sbom_of_the_candidate_is_attested_again_with_the_stable_key(self):
        rc, calls, out = self.run_stage()
        self.assertEqual(rc, 0, out)
        att = [c for c in calls if c.startswith("cosign attest")]
        self.assertEqual(len(att), 1)
        self.assertIn("--type cyclonedx", att[0])
        with open(os.path.join(self.out, "image.cdx.json")) as fh:
            self.assertEqual(json.load(fh), {"bomFormat": "CycloneDX"})

    def test_the_release_page_becomes_a_release_with_notes_since_the_previous_release(self):
        rc, calls, out = self.run_stage()
        self.assertEqual(rc, 0, out)
        edit = [c for c in calls if c.startswith("gh release edit")][0]
        self.assertIn("--prerelease=false", edit)
        self.assertIn("--latest", edit)
        with open(os.path.join(self.out, "release-notes.md")) as fh:
            notes = fh.read()
        self.assertIn("the tag `stable` follows it", notes)
        self.assertIn("Changes since the release `20260101.1`:", notes)
        self.assertIn("- two (", notes)
        self.assertNotIn("a candidate change", notes)
        self.assertNotIn("was skipped", notes)

    def test_a_promotion_that_stopped_after_the_signatures_can_be_run_again(self):
        for marker in ("signed-image", "signed-installer", "attested"):
            open(os.path.join(self.state, marker), "w").close()
        rc, calls, out = self.run_stage()
        self.assertEqual(rc, 0, out)
        self.assertEqual([c for c in calls if c.startswith(("cosign sign", "cosign attest"))], [], "the signatures are there already")
        self.assertEqual(len([c for c in calls if c.startswith("skopeo copy")]), 2)

    # the refusals: before the key is used, and nothing changes
    def test_less_than_two_days_in_testing_is_refused(self):
        rc, calls, out = self.run_stage(hours_old=10)
        self.assertNotEqual(rc, 0)
        self.assertIn("10 hours", out)
        self.assertIn("48 are needed", out)
        self.assert_nothing_changed(calls)

    def test_an_urgent_fix_may_skip_the_wait_with_a_reason_that_goes_into_the_notes(self):
        rc, calls, out = self.run_stage(hours_old=1, skip_wait="true", reason="a bug that loses the clipboard")
        self.assertEqual(rc, 0, out)
        self.assertIn("THE WAIT IS SKIPPED", out)
        with open(os.path.join(self.out, "release-notes.md")) as fh:
            self.assertIn("Reason: a bug that loses the clipboard", fh.read())

    def test_skipping_the_wait_without_a_reason_is_refused_before_anything(self):
        for reason in ("", "   "):
            rc, calls, out = self.run_stage(hours_old=1, skip_wait="true", reason=reason)
            self.assertNotEqual(rc, 0)
            self.assertIn("needs a reason", out)
            self.assertEqual(calls, [], "not even the registry is touched")

    def test_skipping_the_wait_does_not_mention_a_skip_when_the_wait_was_over_anyway(self):
        rc, calls, out = self.run_stage(hours_old=100, skip_wait="true", reason="just in case")
        self.assertEqual(rc, 0, out)
        with open(os.path.join(self.out, "release-notes.md")) as fh:
            self.assertNotIn("was skipped", fh.read())

    def test_an_image_without_the_testing_signature_is_not_a_candidate(self):
        rc, calls, out = self.run_stage(no_testing_sig="1")
        self.assertNotEqual(rc, 0)
        self.assertIn("not signed with the testing key", out)
        self.assert_nothing_changed(calls)

    def test_a_candidate_whose_pipeline_gate_did_not_pass_is_refused(self):
        for state in ("failure", "skipped"):
            rc, calls, out = self.run_stage(gate=state)
            self.assertNotEqual(rc, 0, state)
            self.assertIn("the job gate did not succeed", out)
            self.assert_nothing_changed(calls)

    def test_a_version_that_is_a_release_already_is_refused(self):
        rc, calls, out = self.run_stage(pre="false")
        self.assertNotEqual(rc, 0)
        self.assertIn("not a pre-release", out)
        self.assert_nothing_changed(calls)

    def test_a_candidate_that_would_take_stable_backwards_is_refused(self):
        rc, calls, out = self.run_stage(stable_rev=self.candidate, cand_rev=self.old_stable)
        self.assertNotEqual(rc, 0)
        self.assertIn("a release never goes back", out)
        self.assert_nothing_changed(calls)

    def test_the_same_image_as_stable_is_not_going_back(self):
        rc, calls, out = self.run_stage(stable_rev=self.candidate, cand_rev=self.candidate)
        self.assertEqual(rc, 0, out)

    def test_an_older_candidate_of_the_commit_on_stable_is_refused(self):
        rc, calls, out = self.run_stage(stable_rev=self.candidate, cand_rev=self.candidate, stable_version="20260102.2")
        self.assertNotEqual(rc, 0)
        self.assertIn("a release never goes back", out)
        self.assert_nothing_changed(calls)

    def test_a_newer_candidate_of_the_commit_on_stable_is_promoted(self):
        rc, calls, out = self.run_stage(stable_rev=self.candidate, cand_rev=self.candidate, stable_version="20260102.0")
        self.assertEqual(rc, 0, out)

    def test_a_candidate_without_its_installer_image_is_refused_before_any_signature(self):
        rc, calls, out = self.run_stage(no_installer="1")
        self.assertNotEqual(rc, 0)
        self.assertIn("has no installer image", out)
        self.assert_nothing_changed(calls)

    def test_a_missing_stable_key_or_a_wrong_version_is_refused_first(self):
        rc, calls, out = self.run_stage(key="")
        self.assertNotEqual(rc, 0)
        self.assertEqual(calls, [])
        for bad in ("stable", "2026-01-02", "20260102", "20260102.1; rm -rf /", ""):
            rc, calls, out = self.run_stage(version=bad)
            self.assertNotEqual(rc, 0, bad)

    def test_nothing_is_signed_or_moved_when_the_run_is_too_new_even_with_a_good_signature(self):
        # the order: the wait is checked before the key is used
        rc, calls, out = self.run_stage(hours_old=2)
        self.assertNotEqual(rc, 0)
        self.assertFalse([c for c in calls if c.startswith("cosign sign")], calls)


if __name__ == "__main__":
    unittest.main()
