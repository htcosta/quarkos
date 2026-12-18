#!/usr/bin/env python3
"""Offline tests of build_files/fetch-tools.py: what it must refuse, and how it lays files out."""
import hashlib
import importlib.util
import io
import os
import sys
import tarfile
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("fetch_tools", os.path.join(HERE, "..", "build_files", "fetch-tools.py"))
ft = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ft)


def tar_gz(files):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, (data, mode) in files.items():
            ti = tarfile.TarInfo(name)
            ti.size, ti.mode = len(data), mode
            tf.addfile(ti, io.BytesIO(data))
    return buf.getvalue()


def sha(b):
    return hashlib.sha256(b).hexdigest()


class Refusals(unittest.TestCase):
    def test_glob_does_not_cross_a_slash(self):
        self.assertTrue(ft.glob("*/hx", "helix-1/hx"))
        self.assertFalse(ft.glob("*/hx", "helix-1/runtime/hx"))
        self.assertTrue(ft.glob("target/completions-*/_eza", "target/completions-0.1/_eza"))

    def test_checksum_list_is_read_by_name(self):
        txt = f"{'a' * 64}  other.tgz\n{'b' * 64} *tool.tgz\n"
        self.assertEqual(ft.parse_sums(txt, "tool.tgz"), "b" * 64)
        self.assertIsNone(ft.parse_sums(txt, "missing.tgz"))

    def test_a_file_that_differs_from_github_digest_is_refused(self):
        with self.assertRaises(SystemExit):
            ft.check_digest(b"changed", "tool.tgz", {"tool.tgz": "sha256:" + sha(b"original")})

    def test_matching_digest_and_absent_digest(self):
        self.assertTrue(ft.check_digest(b"x", "t", {"t": "sha256:" + sha(b"x")}))
        self.assertFalse(ft.check_digest(b"x", "t", {}))

    def test_digest_only_tool_with_no_digest_is_refused(self):
        with self.assertRaises(SystemExit):
            ft.verify({"name": "t", "check": "github-digest"}, "b/", "v1", "1", "t.tgz", b"x", "/tmp", {})

    def test_checksum_list_mismatch_is_refused(self):
        ft.R.fetch = lambda url, binary=True: (f"{'0' * 64}  t.tgz\n" if not binary else b"")
        with self.assertRaises(SystemExit):
            ft.verify({"name": "t", "check": "checksums", "checksums": "sums.txt"}, "b/", "v1", "1", "t.tgz", b"payload", "/tmp", {})

    def test_checksum_list_that_matches_is_accepted(self):
        data = b"payload"
        ft.R.fetch = lambda url, binary=True: f"{sha(data)}  t.tgz\n"
        how = ft.verify({"name": "t", "check": "checksums", "checksums": "sums.txt"}, "b/", "v1", "1", "t.tgz", data, "/tmp", {"t.tgz": "sha256:" + sha(data)})
        self.assertIn("GitHub's recorded SHA-256 matches", how)

    def test_unsafe_archive_path_is_refused(self):
        with self.assertRaises(SystemExit):
            ft.members(tar_gz({"../evil": (b"x", 0o644)}), "t.tar.gz")

    def test_two_matches_are_refused(self):
        with self.assertRaises(SystemExit):
            ft.one({"a/LICENSE": (b"", 0), "b/LICENSE": (b"", 0)}, "*/LICENSE", "t")


class Layout(unittest.TestCase):
    def test_install_places_binary_licence_dir_and_link(self):
        arc = tar_gz({"pkg-1/bin/tool": (b"#!tool", 0o755), "pkg-1/LICENSE": (b"MIT", 0o644), "pkg-1/runtime/g/a.so": (b"so", 0o755), "pkg-1/runtime/t.toml": (b"t", 0o644)})
        files = ft.members(arc, "t.tar.gz")
        t = {"name": "t", "install": [
            {"from": "*/bin/tool", "to": "usr/lib64/t/tool", "mode": "0755"},
            {"from": "*/runtime", "dir": True, "to": "usr/lib64/t/runtime"},
            {"symlink": "../lib64/t/tool", "to": "usr/bin/tool"},
            {"from": "*/LICENSE", "to": "usr/share/licenses/t/LICENSE"}]}
        with tempfile.TemporaryDirectory() as out:
            ft.install(t, files, out, None)
            self.assertEqual(os.stat(f"{out}/usr/lib64/t/tool").st_mode & 0o777, 0o755)
            self.assertEqual(os.readlink(f"{out}/usr/bin/tool"), "../lib64/t/tool")
            self.assertTrue(os.path.exists(f"{out}/usr/lib64/t/runtime/g/a.so"))
            self.assertEqual(os.stat(f"{out}/usr/share/licenses/t/LICENSE").st_mode & 0o777, 0o644)

    def test_zip_and_bz2_members(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("y-1/yazi", b"bin")
        self.assertIn("y-1/yazi", ft.members(buf.getvalue(), "y.zip"))
        import bz2
        self.assertEqual(ft.members(bz2.compress(b"prog"), "restic_1_linux_amd64.bz2")["restic_1_linux_amd64"][0], b"prog")

    def test_every_description_is_complete(self):
        tools = ft.load_tools([])
        self.assertEqual(len(tools), 8)
        for t in tools:
            self.assertTrue(any(i.get("to", "").startswith(("usr/bin/", "usr/sbin/", "usr/lib64/")) for i in t["install"]), t["name"] + " installs no program")
            if t.get("source") == "rpm-repo":
                for key in ("base", "package"):
                    self.assertIn(key, t, t["name"])
                # a key is pinned by its fingerprint or the repository is unsigned (and says so)
                self.assertEqual("gpg_key" in t, "gpg_fingerprint" in t, t["name"])
                continue
            self.assertIn(t["check"], ("sigstore", "gpg", "checksums", "sha256-file", "github-digest"), t["name"])
            if t["check"] in ("sigstore", "gpg"):
                self.assertIn("checksums", t)

    def test_a_text_item_is_written_as_the_description_has_it(self):
        t = {"name": "t", "install": [{"to": "usr/lib/systemd/system/x.service.d/10.conf", "text": "[Service]\nRestartSec=30s\n"}]}
        with tempfile.TemporaryDirectory() as out:
            done = ft.install(t, {}, out, None)
            path = os.path.join(out, "usr/lib/systemd/system/x.service.d/10.conf")
            with open(path) as fh:
                self.assertEqual(fh.read(), "[Service]\nRestartSec=30s\n")
            self.assertEqual(oct(os.stat(path).st_mode & 0o777), "0o644")
        self.assertEqual(len(done), 1)


if __name__ == "__main__":
    unittest.main()
