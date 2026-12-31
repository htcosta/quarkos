"""tests of ci/promote-notes.py: a candidate's notes become the notes of a release"""
import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "ci", "promote-notes.py")
spec = importlib.util.spec_from_file_location("promote_notes", SCRIPT)
pn = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pn)

IMAGE = "ghcr.io/o/quarkos"
CANDIDATE = f"""quarkos `20261229.0`, a candidate: image `{IMAGE}:20261229.0`, on the tag `testing`, not on `stable` until it is promoted after two days of use.

Digest: `sha256:aaa`

It passed the pipeline.

```
cosign verify --key cosign.pub --insecure-ignore-tlog=true {IMAGE}@sha256:aaa
```

A machine installed from the quarkos installer follows it with: `run0 bootc switch {IMAGE}:testing`

Changes:
- a candidate change (111)
- another one (222)

Installer: image `{IMAGE}-installer:20261229.0` (the tag `testing` follows it), signed with the same key as the system image.

Get the ISO.

bash flash.sh --image {IMAGE}-installer:testing /dev/sdX
"""
CHANGES = "- since the release (333)\n- and this (444)\n"


class Rewrite(unittest.TestCase):
    def test_the_first_paragraph_says_it_was_promoted_and_no_longer_that_it_is_a_candidate(self):
        text = pn.rewrite(CANDIDATE, "20261229.0", IMAGE, "2026-12-28", "20261218.0", CHANGES)
        first = text.split("\n\n")[0]
        self.assertIn("the tag `stable` follows it", first)
        self.assertIn("was promoted on 2026-12-28", first)
        self.assertNotIn("a candidate:", text)
        self.assertNotIn("not on `stable`", text)

    def test_the_command_and_the_installer_note_name_stable(self):
        text = pn.rewrite(CANDIDATE, "20261229.0", IMAGE, "2026-12-28")
        self.assertIn(f"bootc switch {IMAGE}:stable", text)
        self.assertNotIn(f"bootc switch {IMAGE}:testing", text)
        self.assertIn("(the tag `stable` follows it)", text)
        self.assertNotIn("(the tag `testing` follows it)", text)

    def test_the_installer_commands_name_the_version_that_was_promoted(self):
        text = pn.rewrite(CANDIDATE, "20261229.0", IMAGE, "2026-12-28")
        self.assertIn(f"bash flash.sh --image {IMAGE}-installer:20261229.0 /dev/sdX", text)
        self.assertNotIn("-installer:testing", text)

    def test_the_changes_are_those_since_the_previous_release_and_the_candidates_list_is_gone(self):
        text = pn.rewrite(CANDIDATE, "20261229.0", IMAGE, "2026-12-28", "20261218.0", CHANGES)
        self.assertIn("Changes since the release `20261218.0`:\n- since the release (333)\n- and this (444)\n", text)
        self.assertNotIn("a candidate change", text)
        self.assertNotIn("another one", text)

    def test_what_follows_the_list_of_changes_is_kept(self):
        text = pn.rewrite(CANDIDATE, "20261229.0", IMAGE, "2026-12-28", "20261218.0", CHANGES)
        self.assertIn("\n\nInstaller: image", text)
        self.assertIn("Get the ISO.", text)
        self.assertIn("Digest: `sha256:aaa`", text)
        self.assertIn("cosign verify --key cosign.pub", text)

    def test_without_a_previous_release_the_heading_is_plain(self):
        text = pn.rewrite(CANDIDATE, "20261229.0", IMAGE, "2026-12-28", "", CHANGES)
        self.assertIn("\nChanges:\n- since the release (333)", text)

    def test_a_skipped_wait_names_its_reason_and_only_then(self):
        with_reason = pn.rewrite(CANDIDATE, "20261229.0", IMAGE, "2026-12-28", reason="a fix for a bug that loses the clipboard")
        self.assertIn("The wait of two days in `testing` was skipped. Reason: a fix for a bug that loses the clipboard", with_reason.split("\n\n")[0])
        self.assertNotIn("was skipped", pn.rewrite(CANDIDATE, "20261229.0", IMAGE, "2026-12-28", reason="  "))
        self.assertNotIn("was skipped", pn.rewrite(CANDIDATE, "20261229.0", IMAGE, "2026-12-28"))

    def test_the_list_at_the_very_end_of_the_notes_is_replaced_too(self):
        text = pn.rewrite("quarkos `v`: first\n\nChanges:\n- x (1)\n", "v", IMAGE, "d", "p", "- y (2)\n")
        self.assertTrue(text.endswith("Changes since the release `p`:\n- y (2)\n"), text)


class Program(unittest.TestCase):
    def test_it_reads_the_notes_on_standard_input_and_the_changes_from_a_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "changes.txt")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(CHANGES)
            p = subprocess.run([sys.executable, "-I", SCRIPT, "20261229.0", IMAGE, "2026-12-28", "--previous", "20261218.0", "--changes", path,
                                "--reason", "urgent"], input=CANDIDATE, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("Changes since the release `20261218.0`:", p.stdout)
        self.assertIn("Reason: urgent", p.stdout)


if __name__ == "__main__":
    unittest.main()
