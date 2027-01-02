#!/usr/bin/python3
"""The base image is pinned: both FROM lines name the same image by digest, and the stages that read
the release from the Containerfile still find it. Run: python3 tests/test_base_image.py (also run by
test-scripts)."""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PINNED = re.compile(r"^FROM (quay\.io/fedora/fedora-bootc:\d+@sha256:[0-9a-f]{64})(?: AS \w+)?$")


def text(*path):
    with open(os.path.join(REPO, *path), encoding="utf-8") as f:
        return f.read()


class Pin(unittest.TestCase):
    def test_both_stages_build_on_the_same_pinned_image(self):
        lines = [line for line in text("Containerfile").splitlines() if "fedora-bootc" in line and line.startswith("FROM ")]
        found = [PINNED.match(line) for line in lines]
        self.assertEqual(len(lines), 2)
        self.assertTrue(all(found), lines)
        self.assertEqual(len({m.group(1) for m in found}), 1, lines)

    def test_the_stages_read_the_base_from_the_containerfile(self):
        for stage, want in (("build", r"quay\.io/\S+@sha256:[0-9a-f]{64}"), ("base-watch", r"quay\.io/\S+@sha256:[0-9a-f]{64}"), ("image-watch", r"\d+")):
            command = re.search(r"\$\((sed -n 's/\^FROM [^\n]*?Containerfile \| tail -n 1)\)", text("ci", "stages", stage + ".sh")).group(1)
            got = subprocess.run(["bash", "-c", command], cwd=REPO, capture_output=True, text=True, check=True).stdout.strip()
            self.assertRegex(got, "^" + want + "$", stage)


if __name__ == "__main__":
    unittest.main()
