#!/usr/bin/env python3
"""Offline tests of build_files/fetch-tools.py: what it must refuse, and how it lays files out."""
import contextlib
import hashlib
import importlib.util
import io
import os
import shutil
import subprocess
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
        ft.fetch = lambda url, binary=True: (f"{'0' * 64}  t.tgz\n" if not binary else b"")
        with self.assertRaises(SystemExit):
            ft.verify({"name": "t", "check": "checksums", "checksums": "sums.txt"}, "b/", "v1", "1", "t.tgz", b"payload", "/tmp", {})

    def test_checksum_list_that_matches_is_accepted(self):
        data = b"payload"
        ft.fetch = lambda url, binary=True: f"{sha(data)}  t.tgz\n"
        how = ft.verify({"name": "t", "check": "checksums", "checksums": "sums.txt"}, "b/", "v1", "1", "t.tgz", data, "/tmp", {"t.tgz": "sha256:" + sha(data)})
        self.assertIn("GitHub's recorded SHA-256 matches", how)

    def test_unsafe_archive_path_is_refused(self):
        with self.assertRaises(SystemExit):
            ft.members(tar_gz({"../evil": (b"x", 0o644)}), "t.tar.gz")

    def test_a_zip_keeps_the_dot_of_a_dot_file_and_refuses_a_path_with_dots(self):
        def zipped(names):
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as zf:
                for n in names:
                    zf.writestr(n, b"x")
            return buf.getvalue()
        out = ft.members(zipped(["./bin/tool", ".hidden", "dir/.config"]), "t.zip")
        self.assertIn(".hidden", out)
        self.assertIn("bin/tool", out)
        self.assertIn("dir/.config", out)
        with self.assertRaises(SystemExit):
            ft.members(zipped(["../evil"]), "t.zip")
        with self.assertRaises(SystemExit):
            ft.members(zipped(["./../evil"]), "t.zip")

    @staticmethod
    def fresh():
        """the module as it is on disk: other tests replace fetch in the shared one"""
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m

    def test_an_address_that_is_not_https_is_refused_before_anything_is_sent(self):
        calls = []
        ft = self.fresh()

        def urlopen(req, timeout=0):
            calls.append(req.full_url)
            raise OSError("never")
        import unittest.mock as mock
        with mock.patch("urllib.request.urlopen", urlopen):
            for url in ("http://x.test/f", "file:///etc/passwd", "ftp://x.test/f"):
                with self.assertRaises(RuntimeError):
                    ft.fetch(url)
        self.assertEqual(calls, [])

    def test_a_redirect_to_http_is_refused_and_not_asked_again(self):
        import unittest.mock as mock
        import urllib.request
        ft = self.fresh()
        handler = ft.HttpsOnlyRedirects()
        req = urllib.request.Request("https://x.test/f")
        with self.assertRaises(ft.Refused):
            handler.redirect_request(req, None, 302, "Found", {}, "http://x.test/g")
        self.assertIsNotNone(handler.redirect_request(req, mock.MagicMock(), 302, "Found", {}, "https://y.test/g"))
        calls = []

        def urlopen(r, timeout=0):
            calls.append(r.full_url)
            raise ft.Refused("to http")
        with mock.patch("urllib.request.urlopen", urlopen), mock.patch("time.sleep") as sleep:
            with self.assertRaises(RuntimeError) as ctx:
                ft.fetch("https://x.test/f")
        self.assertIn("refused", str(ctx.exception))
        self.assertEqual(len(calls), 1)
        sleep.assert_not_called()

    def test_two_matches_are_refused(self):
        with self.assertRaises(SystemExit):
            ft.one({"a/LICENSE": (b"", 0), "b/LICENSE": (b"", 0)}, "*/LICENSE", "t")


ARMOUR = b"-----BEGIN PGP SIGNATURE-----\n\niQEzBAABCAAdFiEE\n=abcd\n-----END PGP SIGNATURE-----\n"


class DetachedSignature(unittest.TestCase):
    """what may stand in for a signature: only detached ones (these run without gpg, which they must not need)"""

    def test_an_armoured_detached_signature_is_accepted(self):
        self.assertTrue(ft.detached_signature(ARMOUR))
        self.assertTrue(ft.detached_signature(b"\n" + ARMOUR.replace(b"\n", b"\r\n")))

    def test_several_detached_signatures_are_accepted(self):
        self.assertTrue(ft.detached_signature(ARMOUR + ARMOUR))

    def test_a_binary_detached_signature_is_accepted(self):
        for first in (0x88, 0x89, 0x8A, 0xC2):
            self.assertTrue(ft.detached_signature(bytes([first, 0x33, 0x04])))

    def test_a_clear_signed_message_is_refused(self):
        text = b"-----BEGIN PGP SIGNED MESSAGE-----\nHash: SHA256\n\nany text\n" + ARMOUR
        self.assertFalse(ft.detached_signature(text))

    def test_a_signed_or_encrypted_message_is_refused(self):
        self.assertFalse(ft.detached_signature(b"-----BEGIN PGP MESSAGE-----\n\nowEB\n-----END PGP MESSAGE-----\n"))

    def test_a_key_block_is_refused(self):
        self.assertFalse(ft.detached_signature(b"-----BEGIN PGP PUBLIC KEY BLOCK-----\n\nmQ\n-----END PGP PUBLIC KEY BLOCK-----\n"))

    def test_a_detached_signature_with_a_message_after_it_is_refused(self):
        self.assertFalse(ft.detached_signature(ARMOUR + b"-----BEGIN PGP MESSAGE-----\n\nowEB\n-----END PGP MESSAGE-----\n"))

    def test_text_before_the_armour_is_refused(self):
        self.assertFalse(ft.detached_signature(b"see below\n" + ARMOUR))

    def test_a_binary_signed_message_and_garbage_are_refused(self):
        for blob in (bytes([0xA3, 0x01, 0x01]), bytes([0x90, 0x0D, 0x03]), b"not a signature", b"", b"\x88"):
            self.assertFalse(ft.detached_signature(blob), blob)

    def test_an_inline_signed_file_is_refused_before_gpg_is_started(self):
        def no_gpg(*a, **k):
            raise AssertionError("gpg was started")
        old, ft.subprocess.run = ft.subprocess.run, no_gpg
        try:
            with self.assertRaises(SystemExit):
                with tempfile.TemporaryDirectory() as work:
                    ft.pgp_verify("t", b"anything", b"-----BEGIN PGP SIGNED MESSAGE-----\n\nx\n" + ARMOUR, "/nonexistent.asc", "A" * 40, work)
        finally:
            ft.subprocess.run = old

    def test_a_key_name_with_a_path_is_refused_before_anything_is_fetched(self):
        def no_fetch(*a, **k):
            raise AssertionError("something was downloaded")
        old, ft.fetch = ft.fetch, no_fetch
        try:
            for key in ("../evil.asc", "sub/evil.asc", "/etc/passwd", ".hidden.asc"):
                with self.assertRaises(SystemExit):
                    ft.verify({"name": "t", "check": "pgp", "checksums": "SUMS", "signature": "SUMS.asc", "key": key, "fingerprint": "A" * 40},
                              "b/", "v1", "1", "t.tgz", b"x", "/tmp", {})
        finally:
            ft.fetch = old


if os.environ.get("QUARKOS_REQUIRE_GPG") and not shutil.which("gpg"):
    raise SystemExit("gpg is required here and is not installed: its tests would be skipped without a word")


@unittest.skipUnless(shutil.which("gpg"), "gpg is not installed")
class Pgp(unittest.TestCase):
    """the pgp check, with throw-away keys: a good signature, and every way it must be refused"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.home = os.path.join(cls.tmp, "home")
        os.makedirs(cls.home, mode=0o700)
        cls.keys = {}
        for who in ("project", "stranger"):
            subprocess.run(["gpg", "--homedir", cls.home, "--batch", "--no-tty", "--passphrase", "", "--quick-generate-key", f"{who} <{who}@example.org>", "ed25519", "sign", "never"],
                           check=True, capture_output=True)
            out = subprocess.run(["gpg", "--homedir", cls.home, "--with-colons", "--fingerprint", f"{who}@example.org"], check=True, capture_output=True, text=True).stdout
            fpr = next(ln.split(":")[9] for ln in out.splitlines() if ln.startswith("fpr:"))
            asc = subprocess.run(["gpg", "--homedir", cls.home, "--armor", "--export", fpr], check=True, capture_output=True).stdout
            cls.keys[who] = (fpr, asc)
        cls.old_keys = ft.KEYS
        ft.KEYS = os.path.join(cls.tmp, "keys")
        os.makedirs(ft.KEYS)
        for who, (_, asc) in cls.keys.items():
            with open(os.path.join(ft.KEYS, who + ".asc"), "wb") as fh:
                fh.write(asc)

    @classmethod
    def tearDownClass(cls):
        ft.KEYS = cls.old_keys
        subprocess.run(["gpgconf", "--homedir", cls.home, "--kill", "gpg-agent"], check=False, capture_output=True)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def sign(self, who, data):
        path = os.path.join(self.tmp, "payload")
        with open(path, "wb") as fh:
            fh.write(data)
        return subprocess.run(["gpg", "--homedir", self.home, "--batch", "--no-tty", "--armor", "--detach-sign", "--local-user", self.keys[who][0], "--output", "-", path],
                              check=True, capture_output=True).stdout

    def run_check(self, files, tool, data=b"payload"):
        ft.fetch = lambda url, binary=True: files[url.rsplit("/", 1)[-1]]
        with tempfile.TemporaryDirectory() as work:
            return ft.verify(tool, "b/", "v1", "1", "t.tgz", data, work, {})

    def tool(self, who="project", **kw):
        t = {"name": "t", "check": "pgp", "checksums": "SUMS", "signature": "SUMS.asc", "key": who + ".asc", "fingerprint": self.keys[who][0]}
        t.update(kw)
        return t

    def test_a_good_signature_of_the_checksum_list_is_accepted(self):
        sums = f"{sha(b'payload')}  t.tgz\n".encode()
        how = self.run_check({"SUMS": sums, "SUMS.asc": self.sign("project", sums)}, self.tool())
        self.assertIn(self.keys["project"][0], how)

    def test_the_fingerprint_may_be_written_in_groups(self):
        sums = f"{sha(b'payload')}  t.tgz\n".encode()
        fpr = self.keys["project"][0]
        spaced = " ".join(fpr[i:i + 4] for i in range(0, 40, 4))
        self.run_check({"SUMS": sums, "SUMS.asc": self.sign("project", sums)}, self.tool(fingerprint=spaced.lower()))

    def test_a_changed_checksum_list_is_refused(self):
        sums = f"{sha(b'payload')}  t.tgz\n".encode()
        with self.assertRaises(SystemExit):
            self.run_check({"SUMS": sums + b"x", "SUMS.asc": self.sign("project", sums)}, self.tool())

    def test_a_signature_of_another_key_is_refused(self):
        sums = f"{sha(b'payload')}  t.tgz\n".encode()
        with self.assertRaises(SystemExit):
            self.run_check({"SUMS": sums, "SUMS.asc": self.sign("stranger", sums)}, self.tool())

    def test_a_good_signature_from_a_key_other_than_the_pinned_one_is_refused(self):
        # the key file holds the stranger's key and the stranger signed: the signature is good,
        # but it is not the pinned fingerprint
        sums = f"{sha(b'payload')}  t.tgz\n".encode()
        with self.assertRaises(SystemExit):
            self.run_check({"SUMS": sums, "SUMS.asc": self.sign("stranger", sums)}, self.tool("stranger", fingerprint=self.keys["project"][0]))

    def test_a_download_that_is_not_in_the_signed_list_is_refused(self):
        sums = f"{sha(b'payload')}  t.tgz\n".encode()
        with self.assertRaises(SystemExit):
            self.run_check({"SUMS": sums, "SUMS.asc": self.sign("project", sums)}, self.tool(), data=b"tampered")

    def test_a_signature_of_the_file_itself(self):
        t = self.tool(signature="{asset}.asc")
        del t["checksums"]
        self.run_check({"t.tgz.asc": self.sign("project", b"payload")}, t)
        with self.assertRaises(SystemExit):
            self.run_check({"t.tgz.asc": self.sign("project", b"payload")}, t, data=b"tampered")

    def test_a_missing_or_garbled_signature_is_refused(self):
        sums = f"{sha(b'payload')}  t.tgz\n".encode()
        with self.assertRaises(SystemExit):
            self.run_check({"SUMS": sums, "SUMS.asc": b"not a signature"}, self.tool())

    def test_a_message_that_the_project_key_signed_does_not_stand_in_for_the_signature(self):
        # the project's key really signed this text (clear-signed, so not a detached signature):
        # with gpg --verify SIG FILE alone it would pass, whatever FILE holds
        text = os.path.join(self.tmp, "message")
        with open(text, "wb") as fh:
            fh.write(b"an old announcement\n")
        message = subprocess.run(["gpg", "--homedir", self.home, "--batch", "--no-tty", "--clearsign", "--local-user", self.keys["project"][0], "--output", "-", text],
                                 check=True, capture_output=True).stdout
        sums = f"{sha(b'tampered')}  t.tgz\n".encode()
        with self.assertRaises(SystemExit):
            self.run_check({"SUMS": sums, "SUMS.asc": message}, self.tool(), data=b"tampered")

    def test_a_bad_fingerprint_in_the_manifest_is_refused(self):
        with self.assertRaises(SystemExit):
            ft.pgp_verify("t", b"x", ARMOUR, os.path.join(ft.KEYS, "project.asc"), "1234", self.tmp)


class Layout(unittest.TestCase):
    def test_a_program_that_is_compiled_is_handed_over_unopened(self):
        with tempfile.TemporaryDirectory() as out:
            t = {"name": "n", "source": True, "install": [{"to": "src/vendor.tar.xz"}, {"archive": True, "to": "src/n.tar.gz"}]}
            done = ft.install(t, {"n-1-vendor.tar.xz": (b"libraries", 0o644)}, out, None, lambda: b"source")
            self.assertEqual(done, ["/src/vendor.tar.xz", "/src/n.tar.gz"])
            for name, want in (("vendor.tar.xz", b"libraries"), ("n.tar.gz", b"source")):
                with open(f"{out}/src/{name}", "rb") as fh:
                    self.assertEqual(fh.read(), want)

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
            zf.writestr("y-1/tool", b"bin")
        self.assertIn("y-1/tool", ft.members(buf.getvalue(), "y.zip"))
        import bz2
        self.assertEqual(ft.members(bz2.compress(b"prog"), "restic_1_linux_amd64.bz2")["restic_1_linux_amd64"][0], b"prog")

    def test_every_description_is_complete(self):
        every = ft.load_tools([])
        # mise is the one RPM: its signature is checked in the image build, not here
        self.assertEqual([t["name"] for t in every if t["check"] == "rpm-signature"], ["mise"])
        tools = [t for t in every if t["check"] != "rpm-signature"]
        self.assertEqual(len(tools), 7)
        for t in tools:
            self.assertIn(t["check"], ("sigstore", "pgp", "checksums", "sha256-file", "github-digest", "sigsum"), t["name"])
            if t["check"] == "sigsum":
                self.assertIn("policy", t)
                self.assertTrue(os.path.isfile(os.path.join(ft.KEYS, t["key"])), t["name"] + ": key file missing")
            where = {"nerd-font": "usr/share/fonts/", "niri": "src/"}.get(t["name"], ("usr/bin/", "usr/lib64/"))
            self.assertTrue(any(i.get("to", "").startswith(where) for i in t["install"]), t["name"] + " installs nothing")
            if t["check"] == "sigstore":
                self.assertIn("checksums", t)
            if t["check"] == "pgp":
                for k in ("signature", "key", "fingerprint"):
                    self.assertIn(k, t, t["name"])
                self.assertTrue(os.path.isfile(os.path.join(ft.KEYS, t["key"])), t["name"] + ": key file missing")
                self.assertRegex(t["fingerprint"].replace(" ", ""), "^[0-9A-F]{40}$")


class ReleaseAge(unittest.TestCase):
    def setUp(self):
        import datetime
        self.dt = datetime
        self.now = datetime.datetime(2026, 12, 24, 12, 0, 0, tzinfo=datetime.timezone.utc)

    @staticmethod
    def rel(tag, published, **kw):
        return dict({"tag_name": tag, "published_at": published, "draft": False, "prerelease": False}, **kw)

    def test_a_release_younger_than_the_minimum_is_skipped_for_the_one_before(self):
        rels = [self.rel("v3", "2026-12-23T13:00:00Z"), self.rel("v2", "2026-12-20T10:00:00Z"),
                self.rel("v1", "2026-11-01T10:00:00Z")]
        self.assertEqual(ft.choose_release(rels, self.now, 2), ("v2", "2026-12-20T10:00:00Z"))

    def test_a_release_exactly_as_old_as_the_minimum_is_taken(self):
        rels = [self.rel("v3", "2026-12-22T12:00:00Z"), self.rel("v2", "2026-12-20T10:00:00Z")]
        self.assertEqual(ft.choose_release(rels, self.now, 2)[0], "v3")

    def test_drafts_and_pre_releases_are_never_taken(self):
        rels = [self.rel("v4", "2026-12-01T00:00:00Z", draft=True), self.rel("v3", "2026-12-01T00:00:00Z", prerelease=True),
                self.rel("v2", "2026-11-01T00:00:00Z")]
        self.assertEqual(ft.choose_release(rels, self.now, 2)[0], "v2")

    def test_the_newest_by_date_wins_whatever_the_order_of_the_list(self):
        rels = [self.rel("v1", "2026-11-01T00:00:00Z"), self.rel("v2", "2026-12-01T00:00:00Z")]
        self.assertEqual(ft.choose_release(rels, self.now, 2)[0], "v2")

    def test_no_release_old_enough_gives_none_and_zero_days_takes_the_newest(self):
        rels = [self.rel("v1", "2026-12-24T11:00:00Z")]
        self.assertIsNone(ft.choose_release(rels, self.now, 2))
        self.assertEqual(ft.choose_release(rels, self.now, 0)[0], "v1")
        self.assertIsNone(ft.choose_release([], self.now, 2))

    def test_a_release_without_a_date_is_skipped(self):
        self.assertIsNone(ft.choose_release([self.rel("v1", None)], self.now, 0))

    def test_the_minimum_is_the_policy_unless_the_variable_says_otherwise(self):
        import unittest.mock as mock
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("QUARKOS_TOOLS_MIN_AGE_DAYS", None)
            self.assertEqual(ft.min_age_days(), 5)
            os.environ["QUARKOS_TOOLS_MIN_AGE_DAYS"] = "0"
            self.assertEqual(ft.min_age_days(), 0)
            os.environ["QUARKOS_TOOLS_MIN_AGE_DAYS"] = "7"
            self.assertEqual(ft.min_age_days(), 7)
            for bad in ("-1", "two", "1.5"):
                os.environ["QUARKOS_TOOLS_MIN_AGE_DAYS"] = bad
                with self.assertRaises(SystemExit):
                    ft.min_age_days()

    def test_a_failed_lookup_stops_the_build_instead_of_taking_latest(self):
        import unittest.mock as mock
        with mock.patch.object(ft, "gh_json", side_effect=RuntimeError("GitHub API: 403")):
            with self.assertRaises(SystemExit):
                ft.newest_release("a/b")

    def test_every_tool_asks_for_the_release_list_not_for_latest(self):
        import unittest.mock as mock
        asked = []

        def gh(path):
            asked.append(path)
            return [self.rel("v9", "2020-01-01T00:00:00Z")]
        with mock.patch.object(ft, "gh_json", gh):
            self.assertEqual(ft.newest_release("a/b")[0], "v9")
        self.assertEqual(asked, ["repos/a/b/releases?per_page=30"])
        self.assertFalse(hasattr(ft, "latest_tag"))


class AgeExceptions(unittest.TestCase):
    NOW = ft.datetime.datetime(2027, 1, 10, tzinfo=ft.datetime.timezone.utc)
    RELEASES = [{"tag_name": "v2027.1.2", "published_at": "2027-01-09T00:00:00Z"},
                {"tag_name": "v2027.1.1", "published_at": "2027-01-01T00:00:00Z"}]

    def test_a_young_release_is_taken_only_when_it_is_excepted(self):
        self.assertEqual(ft.choose_release(self.RELEASES, self.NOW, 5)[0], "v2027.1.1")
        self.assertEqual(ft.choose_release(self.RELEASES, self.NOW, 5, {"2027.1.2"})[0], "v2027.1.2")

    def test_the_exception_ends_with_the_next_version(self):
        newer = [{"tag_name": "v2027.1.3", "published_at": "2027-01-03T00:00:00Z"}, *self.RELEASES]
        self.assertEqual(ft.choose_release(newer, self.NOW, 5, {"2027.1.1"})[0], "v2027.1.3")


class Locked(unittest.TestCase):
    def test_the_lock_is_read_back_as_written(self):
        entries = {"b": {"tag": "v2", "published": "2027-01-01T00:00:00Z", "sha256": {"b.tar.gz": "ab"}},
                   "a": {"tag": "v1", "published": "2027-01-01T00:00:00Z", "sha256": {"a-1.x": "cd", "extra": "ef"}}}
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "lock.toml")
            ft.write_lock(entries, path)
            self.assertEqual(ft.read_lock(path), entries)
            self.assertEqual(ft.read_lock(os.path.join(tmp, "none")), {})

    def test_another_file_under_the_locked_release_is_refused(self):
        entry = {"sha256": {"x": ft.sha256(b"good")}}
        ft.check_locked("t", entry, "x", b"good")
        for asset, data in (("x", b"bad"), ("y", b"good")):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                ft.check_locked("t", entry, asset, data)

    def test_niri_is_locked_with_the_source_that_github_has_no_sum_for(self):
        entry = ft.read_lock()["niri"]
        self.assertIn(entry["tag"] + ".tar.gz", entry["sha256"])
        self.assertEqual(len(entry["sha256"]), 2)

    def test_the_font_is_locked(self):
        entry = ft.read_lock()["nerd-font"]
        self.assertRegex(entry["sha256"]["JetBrainsMono.tar.xz"], "^[0-9a-f]{64}$")


class Sigsum(unittest.TestCase):
    """the call of sigsum-verify, with a stand-in that accepts one content"""

    def verify(self, data, with_tool=True):
        t = {"name": "age", "check": "sigsum", "key": "age-sigsum.pub", "policy": "p"}
        with tempfile.TemporaryDirectory() as tmp:
            if with_tool:
                tool = os.path.join(tmp, "sigsum-verify")
                with open(tool, "w") as fh:
                    fh.write('#!/bin/sh\n[ "$1 $3 $4" = "-k -P p" ] && [ "$(cat "$5")" = proof ] && [ "$(cat)" = good ]\n')
                os.chmod(tool, 0o755)
            path = tmp + os.pathsep + "/usr/bin:/bin" if with_tool else tmp
            with unittest.mock.patch.dict(os.environ, {"PATH": path}), unittest.mock.patch.object(ft, "fetch", return_value=b"proof"):
                return ft.verify(t, "https://x/", "v1", "1", "a.tar.gz", data, tmp, {})

    def test_a_good_proof_passes_and_anything_else_is_refused(self):
        self.assertIn("Sigsum proof", self.verify(b"good"))
        for data, with_tool in ((b"bad", True), (b"good", False)):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                self.verify(data, with_tool)


class Blocked(unittest.TestCase):
    def test_a_blocked_release_is_passed_over(self):
        now = ft.datetime.datetime(2027, 1, 10, tzinfo=ft.datetime.timezone.utc)
        releases = [{"tag_name": "v2", "published_at": "2027-01-02T00:00:00Z"}, {"tag_name": "v1", "published_at": "2027-01-01T00:00:00Z"}]
        self.assertEqual(ft.choose_release(releases, now, 5, (), {"2": "bad"})[0], "v1")
        # blocked wins over an exception to the age
        self.assertEqual(ft.choose_release(releases, now, 30, {"2", "1"}, {"2": "bad"})[0], "v1")

    def test_the_block_list_of_the_repository_can_be_read(self):
        self.assertIsInstance(ft.blocked_versions("brave-origin"), dict)


if __name__ == "__main__":
    unittest.main()
