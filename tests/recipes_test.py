#!/usr/bin/python3
"""Tests of quarkos-recipes with fake sources (nothing is downloaded): the verification of a GitHub asset, the pinned vendor key, installing a command that has no
service, `verify` after a change, an update and a rollback. Run: python3 tests/recipes_test.py (also run by tests/scripts.sh)."""
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(HERE), "system_files", "usr", "bin", "quarkos-recipes")


def load(root, recipes_dir):
    os.environ["QUARKOS_RECIPES_ROOT"] = root
    os.environ["QUARKOS_RECIPES_DIRS"] = recipes_dir
    os.environ["QUARKOS_RECIPES_ETC"] = os.path.join(root, "etc")
    os.environ["QUARKOS_RECIPES_NO_SYSTEMCTL"] = "1"
    loader = importlib.machinery.SourceFileLoader("quarkos_recipes", SCRIPT)
    spec = importlib.util.spec_from_loader("quarkos_recipes", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def zip_of(files):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return b.getvalue()


class Args:
    def __init__(self, **kw):
        self.__dict__.update(dict(name=None, version=None, check=False, auto=False, mode="on", purge=False, json=False, waybar=None), **kw)


class RecipeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.recipes = os.path.join(self.tmp, "recipes")
        os.makedirs(self.recipes)
        with open(os.path.join(self.recipes, "demo.toml"), "w") as fh:
            fh.write('name = "demo"\ntitle = "Demo"\n[source]\ntype = "fake"\n[files]\n"demo" = "bin/demo"\n[links]\ndemo = "bin/demo"\n')
        self.m = load(os.path.join(self.tmp, "state"), self.recipes)
        self.versions = {"1.0.0": b"#!/bin/sh\necho one\n", "1.1.0": b"#!/bin/sh\necho two\n"}
        self.latest = "1.0.0"
        self.m.SOURCES["fake"] = (lambda src: self.latest, lambda src, v: (zip_of({"demo": self.versions[v]}), "zip", "a test source", "checksum"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_install_a_command_without_a_service(self):
        self.m.cmd_install(Args(name="demo"))
        st = self.m.read_state("demo")
        self.assertEqual(st["version"], "1.0.0")
        self.assertEqual(st["level"], "checksum")
        link = os.path.join(self.m.ROOT, "bin", "demo")
        self.assertTrue(os.access(link, os.X_OK), "the command is on the PATH folder and executable")
        self.assertEqual(subprocess.run([link], capture_output=True, text=True).stdout.strip(), "one")
        self.assertFalse(os.path.exists(os.path.join(self.m.ROOT, "demo", "unit")), "a command has no unit")

    def test_verify_notices_a_changed_file_and_a_clean_install_passes(self):
        self.m.cmd_install(Args(name="demo"))
        self.assertEqual(self.m.cmd_verify(Args()), 0)
        p = os.path.join(self.m.ROOT, "demo", "versions", "1.0.0", "bin", "demo")
        with open(p, "ab") as fh:
            fh.write(b"# changed\n")
        self.assertEqual(self.m.cmd_verify(Args()), 1)
        os.unlink(p)
        self.assertEqual(self.m.cmd_verify(Args(name="demo")), 1, "a missing file is noticed too")

    def test_update_check_records_and_update_installs_and_rollback_returns(self):
        self.m.cmd_install(Args(name="demo"))
        self.latest = "1.1.0"
        self.m.cmd_update(Args(check=True))
        self.assertEqual(self.m.read_updates()["demo"]["latest"], "1.1.0")
        self.assertEqual(self.m.read_state("demo")["version"], "1.0.0", "--check changes nothing")
        self.m.cmd_update(Args(auto=True))
        self.assertEqual(self.m.read_state("demo")["version"], "1.0.0", "the timer (--auto) updates only what was switched on")
        self.m.cmd_update(Args(name="demo"))
        self.assertEqual(self.m.read_state("demo")["version"], "1.1.0")
        self.m.cmd_rollback(Args(name="demo"))
        self.assertEqual(self.m.read_state("demo")["version"], "1.0.0")
        self.assertEqual(self.m.cmd_verify(Args()), 0)

    def test_status_lists_a_command_but_not_in_the_bar(self):
        self.m.cmd_install(Args(name="demo"))
        rows = self.m.gather()
        self.assertEqual(len(rows), 1)
        self.assertFalse(rows[0]["bar"], "only services with a [status] take a slot of the bar")

    def test_remove(self):
        self.m.cmd_install(Args(name="demo"))
        self.m.cmd_remove(Args(name="demo"))
        self.assertIsNone(self.m.read_state("demo"))
        self.assertFalse(os.path.lexists(os.path.join(self.m.ROOT, "bin", "demo")))


class GithubDigestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.m = load(os.path.join(self.tmp, "state"), self.tmp)
        self.data = zip_of({"bw": b"binary"})
        import hashlib
        self.digest = "sha256:" + hashlib.sha256(self.data).hexdigest()
        self.rel = {"tag_name": "cli-v1.2.3", "assets": [{"name": "bw-1.2.3.zip", "digest": self.digest, "browser_download_url": "https://example/bw.zip"}]}
        self.src = {"repo": "x/y", "tag_prefix": "cli-v", "asset": "bw-{version}.zip", "crosscheck": "https://vendor/download"}
        self.m.gh_api = lambda path: [self.rel] if "releases?" in path else self.rel
        self.m.fetch = lambda url, binary=True: self.data
        self.m.first_redirect = lambda url: "https://github.com/x/y/releases/download/cli-v1.2.3/bw-1.2.3.zip"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_good_download(self):
        self.assertEqual(self.m.ghdigest_latest(self.src), "1.2.3")
        data, kind, how, level = self.m.ghdigest_get(self.src, "1.2.3")
        self.assertEqual((kind, level), ("zip", "checksum"))
        self.assertIn("same release", how)

    def test_a_download_that_differs_from_the_recorded_digest_is_refused(self):
        self.m.fetch = lambda url, binary=True: self.data + b"tampered"
        with self.assertRaises(RuntimeError) as c:
            self.m.ghdigest_get(self.src, "1.2.3")
        self.assertIn("mismatch", str(c.exception))

    def test_the_vendors_link_must_lead_to_the_same_release(self):
        self.m.first_redirect = lambda url: "https://github.com/x/y/releases/download/cli-v9.9.9/bw-9.9.9.zip"
        with self.assertRaises(RuntimeError) as c:
            self.m.ghdigest_get(self.src, "1.2.3")
        self.assertIn("not to release", str(c.exception))

    def test_an_asset_without_a_recorded_digest_is_refused(self):
        self.rel["assets"][0]["digest"] = None
        with self.assertRaises(RuntimeError):
            self.m.ghdigest_get(self.src, "1.2.3")

    def test_prereleases_are_not_offered(self):
        self.rel["prerelease"] = True
        with self.assertRaises(RuntimeError):
            self.m.ghdigest_latest(self.src)


@unittest.skipUnless(shutil.which("gpg"), "gpg is not installed")
class VendorKeyTests(unittest.TestCase):
    def test_a_key_with_another_fingerprint_is_refused_and_the_pinned_one_accepted(self):
        tmp = tempfile.mkdtemp()
        try:
            home = os.path.join(tmp, "h")
            os.makedirs(home, mode=0o700)
            subprocess.run(["gpg", "--homedir", home, "--batch", "--passphrase", "", "--quick-generate-key", "Test <t@example.org>", "rsa2048", "sign", "never"],
                           capture_output=True, check=True)
            asc = subprocess.run(["gpg", "--homedir", home, "--armor", "--export"], capture_output=True, check=True).stdout
            fpr = [l.split(":")[9] for l in subprocess.run(["gpg", "--homedir", home, "--with-colons", "--list-keys"], capture_output=True, text=True).stdout.splitlines() if l.startswith("fpr:")][0]
            m = load(os.path.join(tmp, "state"), tmp)
            m.fetch = lambda url, binary=True: asc
            work = os.path.join(tmp, "w")
            os.makedirs(work)
            key = m.VendorKey({"gpg_key": "https://example/key.asc", "gpg_fingerprint": fpr}, work)
            self.assertEqual(key.fpr, fpr)
            work2 = os.path.join(tmp, "w2")
            os.makedirs(work2)
            with self.assertRaises(RuntimeError) as c:
                m.VendorKey({"gpg_key": "https://example/key.asc", "gpg_fingerprint": "0" * 40}, work2)
            self.assertIn("refused", str(c.exception))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TailscaleProbeTests(unittest.TestCase):
    """the bar's colour comes from `tailscale status --json` (BackendState); a fake command stands in for it"""
    def probe(self, out):
        tmp = tempfile.mkdtemp()
        try:
            fake = os.path.join(tmp, "tailscale")
            with open(fake, "w") as fh:
                fh.write("#!/bin/sh\ncat <<'EOF'\n%s\nEOF\n" % out)
            os.chmod(fake, 0o755)
            return load(os.path.join(tmp, "state"), os.path.join(tmp, "r")).probe_tailscale(fake)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_states(self):
        self.assertEqual(self.probe('{"BackendState":"Running"}')[0], "connected")
        self.assertEqual(self.probe('{"BackendState":"Starting"}')[0], "connecting")
        self.assertEqual(self.probe('{"BackendState":"Stopped"}')[0], "disconnected")
        self.assertEqual(self.probe('{"BackendState":"NeedsLogin"}')[0], "attention")
        self.assertEqual(self.probe('{"BackendState":"NeedsMachineAuth"}')[0], "attention")
        self.assertEqual(self.probe("not json")[0], "stopped")


class ShippedRecipesTests(unittest.TestCase):
    def test_every_recipe_that_names_a_key_pins_its_fingerprint(self):
        import tomllib
        d = os.path.join(os.path.dirname(HERE), "system_files", "usr", "share", "quarkos", "recipes")
        names = sorted(f for f in os.listdir(d) if f.endswith(".toml"))
        self.assertEqual(names, ["1password-cli.toml", "bitwarden-cli.toml", "netbird.toml", "tailscale.toml", "twingate.toml"])
        for f in names:
            with open(os.path.join(d, f), "rb") as fh:
                r = tomllib.load(fh)
            s = r["source"]
            if s.get("gpg_key"):
                self.assertEqual(len(s["gpg_fingerprint"].replace(" ", "")), 40, f)
            self.assertIn(s["type"], ("github", "rpm-repo", "github-digest"), f)
        with open(os.path.join(d, "1password-cli.toml"), "rb") as fh:
            op = tomllib.load(fh)["source"]
        self.assertEqual(op["gpg_fingerprint"], "3FEF9748469ADBE15DA7CA80AC2D62742012EA22", "the fingerprint 1Password publishes for its Linux packages")
        with open(os.path.join(d, "tailscale.toml"), "rb") as fh:
            ts = tomllib.load(fh)
        self.assertEqual(ts["source"]["gpg_fingerprint"], "2596A99EAAB33821893C0A79458CA832957F5868", "the fingerprint of Tailscale's package signing key")
        self.assertEqual(ts["status"]["driver"], "tailscale")
        self.assertEqual(ts["unit"]["from_package"], "lib/systemd/system/tailscaled.service")


if __name__ == "__main__":
    unittest.main(verbosity=1)
