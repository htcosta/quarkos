#!/usr/bin/python3
"""The copy of the base image (ci/stages/base-watch.sh), with a made-up registry: what is copied,
what the Containerfile pins, and that the other stages still find the release. Run:
python3 tests/test_base_image.py (also run by test-scripts)."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NEW = "sha256:" + "a" * 64
INDEX = '{"manifests":[{"digest":"sha256:%s","platform":{"architecture":"arm64","os":"linux"}},' % ("b" * 64) + \
    '{"digest":"%s","platform":{"architecture":"amd64","os":"linux"}}]}' % NEW
SKOPEO = """#!/bin/bash
echo "$*" >> "$LOG"
case "$*" in
  "inspect --raw"*) printf '%s' "$INDEX" ;;
  inspect*) echo "$NEW" ;;
  list-tags*) echo '{"Tags":["45"]}' ;;
  login*) cat > /dev/null ;;
esac
"""
OLD = "FROM quay.io/fedora/fedora-bootc:45 AS niri\nRUN true\nFROM quay.io/fedora/fedora-bootc:45\n"
PINNED = f"FROM ghcr.io/me/os-base:45-{'a' * 12}@{NEW}"


class Copy(unittest.TestCase):
    def watch(self, containerfile, push="1"):
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copytree(os.path.join(REPO, "ci"), os.path.join(tmp, "ci"))
            fake = os.path.join(tmp, "bin")
            os.mkdir(fake)
            with open(os.path.join(fake, "skopeo"), "w") as f:
                f.write(SKOPEO)
            os.chmod(os.path.join(fake, "skopeo"), 0o755)
            with open(os.path.join(tmp, "Containerfile"), "w") as f:
                f.write(containerfile)
            log = os.path.join(tmp, "log")
            open(log, "w").close()
            # without CI the stage leaves the settings of the machine's container tools alone
            env = {"PATH": fake + os.pathsep + os.environ["PATH"], "HOME": tmp, "LOG": log, "INDEX": INDEX, "NEW": NEW, "PUSH": push,
                   "IMAGE": "ghcr.io/me/os", "REGISTRY": "ghcr.io", "REGISTRY_USER": "me", "REGISTRY_TOKEN": "t"}
            done = subprocess.run(["bash", "ci/stages/base-watch.sh"], cwd=tmp, env=env, capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            with open(os.path.join(tmp, "Containerfile")) as f, open(log) as calls:
                return f.read(), calls.read()

    def test_the_amd64_image_is_copied_and_both_stages_pin_the_copy(self):
        text, calls = self.watch(OLD)
        self.assertEqual(text, f"{PINNED} AS niri\nRUN true\n{PINNED}\n")
        self.assertIn(f"docker://quay.io/fedora/fedora-bootc@{NEW} docker://ghcr.io/me/os-base:45-{'a' * 12}", calls)

    def test_nothing_is_copied_when_the_pin_is_the_newest_or_without_push(self):
        for text, push in ((f"{PINNED}\n", "1"), (OLD, "0")):
            got, calls = self.watch(text, push)
            self.assertEqual(got, text)
            self.assertNotIn("copy", calls)

    def test_the_release_is_found_in_both_forms(self):
        with open(os.path.join(REPO, "ci", "stages", "image-watch.sh")) as f:
            command = re.search(r"\$\((sed -n 's/\^FROM [^\n]*?Containerfile \| tail -n 1)\)", f.read()).group(1)
        for text in (OLD, f"{PINNED}\n"):
            with tempfile.TemporaryDirectory() as tmp:
                with open(os.path.join(tmp, "Containerfile"), "w") as f:
                    f.write(text)
                got = subprocess.run(["bash", "-c", command], cwd=tmp, capture_output=True, text=True, check=True).stdout.strip()
            self.assertEqual(got, "45")


if __name__ == "__main__":
    unittest.main()
