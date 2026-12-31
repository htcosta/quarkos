#!/usr/bin/env python3
"""The add-ons package that ci/addons-package.py builds from the add-ons of the repository: a
machine takes it, and the same input gives the same bytes. Run: python3 tests/test_addons_publish.py
(also run by test-scripts)."""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDONS = os.path.join(REPO, "system_files", "usr", "share", "quarkos", "addons")
spec = importlib.util.spec_from_file_location("addons_package", os.path.join(REPO, "ci", "addons-package.py"))
package = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package)
addonpkg = package.addonpkg


class Package(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def build(self, name, serial=7, folder=ADDONS):
        out = os.path.join(self.tmp, name)
        return package.build(folder, serial, out), out

    def fetched(self, digest, layout):
        """the layout as skopeo's dir: transport would leave it on a machine"""
        blobs = os.path.join(layout, "blobs", "sha256")
        image = os.path.join(self.tmp, "image")
        shutil.copytree(blobs, image)
        shutil.copy(os.path.join(blobs, digest.split(":")[1]), os.path.join(image, "manifest.json"))
        return addonpkg.layer_of(image)

    def test_a_machine_reads_every_add_on_of_the_repository(self):
        digest, layout = self.build("a")
        tar, seen = self.fetched(digest, layout)
        self.assertEqual(seen, digest)
        files = addonpkg.files_of(tar)
        self.assertEqual(addonpkg.check(files), 7)
        os.makedirs(addonpkg.base(os.path.join(self.tmp, "root")))
        addonpkg.switch(os.path.join(self.tmp, "root"), files, 7, seen)
        stored = os.path.join(self.tmp, "root", ".package", "current")
        for name in os.listdir(ADDONS):
            self.assertEqual(addonpkg.read_addon(os.path.join(stored, name)), addonpkg.read_addon(os.path.join(ADDONS, name)), name)

    def test_the_same_input_is_the_same_image(self):
        self.assertEqual(self.build("a")[0], self.build("b")[0])
        self.assertNotEqual(self.build("c", serial=8)[0], self.build("d")[0])

    def test_a_file_a_machine_would_refuse_is_not_published(self):
        folder = os.path.join(self.tmp, "addons")
        shutil.copytree(ADDONS, folder)
        with open(os.path.join(folder, "netbird", "notes.txt"), "w") as fh:
            fh.write("x")
        with self.assertRaises(SystemExit):
            self.build("a", folder=folder)

    def test_the_layout_names_one_manifest(self):
        digest, layout = self.build("a")
        with open(os.path.join(layout, "index.json")) as fh:
            (only,) = json.load(fh)["manifests"]
        self.assertEqual(only["digest"], digest)


if __name__ == "__main__":
    sys.exit(unittest.main())
