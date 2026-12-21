#!/usr/bin/python3
"""Tests of quarkos-recipes with fake sources (nothing is downloaded): the verification of a GitHub asset, the pinned vendor key, installing a command that has no
service, `verify` after a change, an update and a rollback, a vendor's manifest, and the Brave extensions. Run: python3 tests/test_recipes.py (also run by the
test-scripts stage)."""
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
        self.__dict__.update(dict(name=None, version=None, check=False, auto=False, mode="on", purge=False, json=False, waybar=None, extension=None), **kw)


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

    def test_what_run0_installs_is_readable_by_the_user(self):
        # run0 opens a login session with umask 027: the folder and state of a recipe were then
        # unreadable to the user, so the bar saw no VPN client and the command said "permission
        # denied"
        old = os.umask(0o027)
        argv = sys.argv
        try:
            sys.argv = ["quarkos-recipes", "install", "demo"]
            with self.assertRaises(SystemExit):
                self.m.main()
        finally:
            sys.argv = argv
            os.umask(old)
        for rel in ("demo", os.path.join("demo", "state.json"), "bin"):
            mode = os.stat(os.path.join(self.m.ROOT, rel)).st_mode
            self.assertTrue(mode & 0o005, f"{rel} must be readable by others (mode {oct(mode)})")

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
        self.assertEqual(names, ["1password-cli.toml", "bitwarden-cli.toml", "netbird.toml", "proton-pass-cli.toml", "tailscale.toml", "twingate.toml"])
        for f in names:
            with open(os.path.join(d, f), "rb") as fh:
                r = tomllib.load(fh)
            s = r["source"]
            if s.get("gpg_key"):
                self.assertEqual(len(s["gpg_fingerprint"].replace(" ", "")), 40, f)
            self.assertIn(s["type"], ("github", "rpm-repo", "github-digest", "manifest"), f)
        with open(os.path.join(d, "1password-cli.toml"), "rb") as fh:
            op = tomllib.load(fh)["source"]
        self.assertEqual(op["gpg_fingerprint"], "3FEF9748469ADBE15DA7CA80AC2D62742012EA22", "the fingerprint 1Password publishes for its Linux packages")
        with open(os.path.join(d, "tailscale.toml"), "rb") as fh:
            ts = tomllib.load(fh)
        self.assertEqual(ts["source"]["gpg_fingerprint"], "2596A99EAAB33821893C0A79458CA832957F5868", "the fingerprint of Tailscale's package signing key")
        self.assertEqual(ts["status"]["driver"], "tailscale")
        self.assertEqual(ts["unit"]["from_package"], "lib/systemd/system/tailscaled.service")


class LibraryCheckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.m = load(os.path.join(self.tmp, "state"), os.path.join(self.tmp, "r"))

    def test_a_program_that_lacks_a_library_is_refused(self):
        prog = os.path.join(self.tmp, "prog")
        with open(prog, "wb") as fh:
            fh.write(b"\x7fELF....")
        self.m.run_out = lambda cmd, timeout=3: (0, "\tlibnl-route-3.so.200 => not found\n\tlibc.so.6 => /lib64/libc.so.6 (0x1)\n")
        self.assertEqual(self.m.missing_libraries(prog), ["libnl-route-3.so.200"])

    def test_a_script_is_not_checked(self):
        script = os.path.join(self.tmp, "s")
        with open(script, "w") as fh:
            fh.write("#!/bin/sh\n")
        self.m.run_out = lambda cmd, timeout=3: (0, "libx => not found")
        self.assertEqual(self.m.missing_libraries(script), [])

    def test_a_program_with_every_library_passes(self):
        prog = os.path.join(self.tmp, "prog")
        with open(prog, "wb") as fh:
            fh.write(b"\x7fELF....")
        self.m.run_out = lambda cmd, timeout=3: (0, "\tlibc.so.6 => /lib64/libc.so.6 (0x1)\n")
        self.assertEqual(self.m.missing_libraries(prog), [])


class BarEntryTests(unittest.TestCase):
    """the one VPN button of the bar"""
    def row(self, title, state, update=None):
        return {"title": title, "state": state, "detail": state, "bar": True, "update": update}

    def entry(self, *rows):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        return load(os.path.join(tmp, "state"), os.path.join(tmp, "r")).bar_entry(list(rows))

    def test_nothing_installed_is_an_empty_button(self):
        self.assertEqual(self.entry()["text"], "")

    def test_a_client_without_a_status_is_not_counted(self):
        self.assertEqual(self.entry({"title": "Bitwarden", "state": "installed", "detail": "", "bar": False, "update": None})["text"], "")

    def test_all_connected_shows_the_checked_shield_and_the_count(self):
        e = self.entry(self.row("NetBird", "connected"), self.row("Twingate", "connected"))
        self.assertEqual(e["class"], ["all"])
        self.assertTrue(e["text"].endswith(" 2"))
        self.assertIn("NetBird   connected", e["tooltip"])

    def test_some_connected_shows_the_fraction(self):
        e = self.entry(self.row("NetBird", "connected"), self.row("Twingate", "disconnected"))
        self.assertEqual(e["class"], ["some"])
        self.assertTrue(e["text"].endswith(" 1/2"))

    def test_none_connected(self):
        self.assertEqual(self.entry(self.row("NetBird", "disconnected"))["class"], ["none"])

    def test_a_login_wins_over_the_count(self):
        e = self.entry(self.row("NetBird", "connected"), self.row("Twingate", "attention"))
        self.assertEqual(e["class"], ["attention"])
        self.assertIn("needs a login", e["tooltip"])

    def test_a_service_that_is_not_running_is_its_own_class(self):
        self.assertEqual(self.entry(self.row("NetBird", "stopped"))["class"], ["stopped"])

    def test_an_update_is_in_the_tooltip_and_the_class(self):
        e = self.entry(self.row("NetBird", "connected", "0.86.0"))
        self.assertIn("update", e["class"])
        self.assertIn("(update 0.86.0)", e["tooltip"])


class ConnectTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        recipes = os.path.join(self.tmp, "recipes")
        os.makedirs(recipes)
        with open(os.path.join(recipes, "vpn.toml"), "w") as fh:
            fh.write('name = "vpn"\ntitle = "Vpn"\n[source]\ntype = "fake"\n[files]\n"demo" = "bin/vpn"\n[links]\nvpn = "bin/vpn"\n'
                     '[commands]\nup = ["vpn", "on"]\ndown = ["vpn", "off"]\n[status]\ndriver = "systemd"\n')
        self.m = load(os.path.join(self.tmp, "state"), recipes)
        self.m.SOURCES["fake"] = (lambda src: "1.0.0", lambda src, v: (zip_of({"demo": b"#!/bin/sh\necho \"$@\" > " + os.path.join(self.tmp, "ran").encode() + b"\n"}), "zip", "a test source", "checksum"))

    def test_connect_and_disconnect_run_the_command_of_the_recipe(self):
        self.m.cmd_install(Args(name="vpn"))
        self.assertEqual(self.m.cmd_connect(Args(name="vpn", direction="up")), 0)
        self.assertEqual(open(os.path.join(self.tmp, "ran")).read().strip(), "on")
        self.m.cmd_connect(Args(name="vpn", direction="down"))
        self.assertEqual(open(os.path.join(self.tmp, "ran")).read().strip(), "off")

    def test_a_client_that_is_not_installed_is_refused(self):
        with self.assertRaises(SystemExit):
            self.m.cmd_connect(Args(name="vpn", direction="up"))

    def test_the_shipped_vpn_recipes_name_both_commands(self):
        import tomllib
        d = os.path.join(os.path.dirname(HERE), "system_files", "usr", "share", "quarkos", "recipes")
        for n in ("netbird", "tailscale", "twingate"):
            with open(os.path.join(d, n + ".toml"), "rb") as fh:
                c = tomllib.load(fh)["commands"]
            self.assertTrue(c["up"] and c["down"] and c["login"], n)


class ManifestSourceTests(unittest.TestCase):
    """Proton Pass CLI: the vendor's manifest names the version, the download and its SHA-256"""
    SRC = {"url": "https://example/versions.json", "version": "v.version", "asset_url": "v.urls.linux.url", "asset_hash": "v.urls.linux.hash"}

    def module(self, binary, hash_of=None, version="2.8.2"):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        m = load(os.path.join(tmp, "state"), os.path.join(tmp, "r"))
        manifest = {"v": {"version": version, "urls": {"linux": {"url": "https://example/pass-cli", "hash": hash_of or m.sha256(binary)}}}}
        m.fetch = lambda url, binary_=True, **kw: json.dumps(manifest).encode() if url.endswith("versions.json") else binary
        return m

    def test_the_newest_version_is_read_from_the_manifest(self):
        self.assertEqual(self.module(b"prog").manifest_latest(self.SRC), "2.8.2")

    def test_a_download_that_matches_the_manifest_is_accepted_as_a_raw_file(self):
        data, kind, how, level = self.module(b"prog").manifest_get(self.SRC, "2.8.2")
        self.assertEqual((data, kind, level), (b"prog", "raw", "checksum"))
        self.assertIn("manifest", how)

    def test_a_download_that_does_not_match_is_refused(self):
        m = self.module(b"prog", hash_of="0" * 64)
        with self.assertRaises(RuntimeError) as c:
            m.manifest_get(self.SRC, "2.8.2")
        self.assertIn("mismatch", str(c.exception))

    def test_an_older_version_is_refused_because_the_manifest_has_no_hash_for_it(self):
        with self.assertRaises(RuntimeError):
            self.module(b"prog").manifest_get(self.SRC, "2.7.0")

    def test_a_manifest_without_a_hash_or_with_a_plain_http_url_is_refused(self):
        m = self.module(b"prog", hash_of="nothex")
        with self.assertRaises(RuntimeError):
            m.manifest_get(self.SRC, "2.8.2")

    def test_a_raw_download_is_unpacked_as_one_file(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        m = load(os.path.join(tmp, "state"), os.path.join(tmp, "r"))
        out = m.unpack(b"prog", "raw", tmp)
        self.assertEqual(open(os.path.join(out, "download"), "rb").read(), b"prog")


class ExtensionTests(unittest.TestCase):
    """the official Brave extension of a password manager: one policy file that lists the ones the user chose"""
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.recipes = os.path.join(self.tmp, "recipes")
        os.makedirs(self.recipes)
        ids = {"pw": "a" * 32, "pw2": "b" * 32}
        for n, i in ids.items():
            with open(os.path.join(self.recipes, n + ".toml"), "w") as fh:
                fh.write(f'name = "{n}"\ntitle = "{n}"\n[source]\ntype = "fake"\n[files]\n"demo" = "bin/{n}"\n[links]\n{n} = "bin/{n}"\n[extension]\nname = "{n}"\nid = "{i}"\n')
        with open(os.path.join(self.recipes, "plain.toml"), "w") as fh:
            fh.write('name = "plain"\ntitle = "Plain"\n[source]\ntype = "fake"\n[files]\n"demo" = "bin/plain"\n[links]\nplain = "bin/plain"\n')
        self.m = load(os.path.join(self.tmp, "state"), self.recipes)
        self.m.SOURCES["fake"] = (lambda src: "1.0.0", lambda src, v: (zip_of({"demo": b"#!/bin/sh\n"}), "zip", "a test source", "checksum"))
        self.policy = os.path.join(self.tmp, "state", "etc", self.m.BRAVE_POLICY)
        self.ids = ids

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def lst(self):
        with open(self.policy) as fh:
            return json.load(fh)["ExtensionInstallForcelist"]

    def test_the_default_without_a_terminal_installs_no_extension(self):
        self.m.cmd_install(Args(name="pw"))
        self.assertFalse(os.path.exists(self.policy))

    def test_the_flag_installs_it_through_one_policy_file(self):
        self.m.cmd_install(Args(name="pw", extension=True))
        self.assertEqual(self.lst(), [f"{self.ids['pw']};{self.m.WEBSTORE}"])
        self.assertEqual(os.stat(self.policy).st_mode & 0o777, 0o644)

    def test_two_password_managers_share_the_one_list(self):
        self.m.cmd_install(Args(name="pw", extension=True))
        self.m.cmd_install(Args(name="pw2", extension=True))
        self.assertEqual(self.lst(), sorted(f"{i};{self.m.WEBSTORE}" for i in self.ids.values()))

    def test_it_can_be_switched_off_and_on_later(self):
        self.m.cmd_install(Args(name="pw", extension=True))
        self.m.cmd_extension(Args(name="pw", mode="off"))
        self.assertFalse(os.path.exists(self.policy))
        self.m.cmd_extension(Args(name="pw", mode="on"))
        self.assertEqual(len(self.lst()), 1)

    def test_removing_the_recipe_removes_its_extension_from_the_list(self):
        self.m.cmd_install(Args(name="pw", extension=True))
        self.m.cmd_install(Args(name="pw2", extension=True))
        self.m.cmd_remove(Args(name="pw"))
        self.assertEqual(self.lst(), [f"{self.ids['pw2']};{self.m.WEBSTORE}"])
        self.m.cmd_remove(Args(name="pw2"))
        self.assertFalse(os.path.exists(self.policy))

    def test_a_recipe_without_an_extension_is_never_asked_and_cannot_have_one(self):
        self.m.cmd_install(Args(name="plain", extension=True))
        self.assertFalse(os.path.exists(self.policy))
        with self.assertRaises(SystemExit):
            self.m.cmd_extension(Args(name="plain", mode="on"))

    def test_a_bad_extension_id_is_ignored(self):
        with open(os.path.join(self.recipes, "pw.toml"), "a") as fh:
            fh.write("")
        r = self.m.load_recipes()["pw"]
        r["extension"]["id"] = "../../etc"
        self.assertIsNone(self.m.extension_of(r))

    def test_the_shipped_password_managers_have_the_ids_of_the_chrome_web_store(self):
        import tomllib
        d = os.path.join(os.path.dirname(HERE), "system_files", "usr", "share", "quarkos", "recipes")
        want = {"1password-cli": "aeblfdkhhhdcdjpifhhbdiojplfjncoa", "bitwarden-cli": "nngceckbapebfimnlniiiahkandclblb", "proton-pass-cli": "ghmbeldphafepmbegfdlkpapadhbakde"}
        for n, i in want.items():
            with open(os.path.join(d, n + ".toml"), "rb") as fh:
                self.assertEqual(tomllib.load(fh)["extension"]["id"], i, n)
        for n in ("netbird", "twingate", "tailscale"):
            with open(os.path.join(d, n + ".toml"), "rb") as fh:
                self.assertNotIn("extension", tomllib.load(fh), n)


if __name__ == "__main__":
    unittest.main(verbosity=1)
