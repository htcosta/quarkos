#!/usr/bin/python3
"""Tests of quarkos addons with fake sources (nothing is downloaded): the verification of a GitHub asset, the pinned vendor key, installing a command that has no
service, `verify` after a change, an update and one that is undone, a vendor's manifest, and the Brave extensions, and what the commands print (the look of ui.py at two
widths, the login and info verbs, the elevation). Run: python3 tests/test_addons.py (also run by the test-scripts stage)."""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import urllib.error
import urllib.request
import tempfile
import unittest
import zipfile
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
SCRIPT = os.path.join(REPO, "system_files", "usr", "libexec", "quarkos", "cmd", "addons")
SHARE = os.path.join(REPO, "system_files", "usr", "share", "quarkos")
SHIPPED = os.path.join(SHARE, "addons")
sys.path.insert(0, SHARE)
from addonpkg import read_addon  # noqa: E402


def shipped(name):
    """an add-on of the image as the tool reads it"""
    return read_addon(os.path.join(SHIPPED, name))



def load(root, addons_dir, key=None):
    # the add-ons package is off unless a test names a public key, also on a machine that has one
    os.environ["QUARKOS_ADDONS_KEY"] = key or os.path.join(root, "no-key")
    sys.modules.pop("addonpkg", None)
    os.environ["QUARKOS_SHARE"] = SHARE
    os.environ["QUARKOS_ADDONS_ROOT"] = root
    os.environ["QUARKOS_ADDONS_DIRS"] = addons_dir
    os.environ["QUARKOS_ADDONS_ETC"] = os.path.join(root, "etc")
    os.environ["QUARKOS_ADDONS_NO_SYSTEMCTL"] = "1"
    loader = importlib.machinery.SourceFileLoader("quarkos_addons", SCRIPT)
    spec = importlib.util.spec_from_loader("quarkos_addons", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    mod.ui.LABEL_W = 13  # `status` widens it for the names it shows
    return mod


def capture(fn, *args, columns="80", color="0", **kw):
    """(result, what fn printed) with the width of the terminal and the colour decided by the test"""
    env = {"COLUMNS": columns, "QUARKOS_UI_COLOR": color, "NO_COLOR": "1"}
    old = {k: os.environ.get(k) for k in env}
    os.environ.update(env)
    out, err = io.StringIO(), io.StringIO()
    fn_module = getattr(fn, "__globals__", {}).get("ui")
    if fn_module:
        fn_module._next_open = False  # a process prints one `next` block: here every call is one
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                rc = fn(*args, **kw)
            except SystemExit as e:
                rc = e.code
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    return rc, out.getvalue() + err.getvalue()


def zip_of(files):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return b.getvalue()


class Args:
    def __init__(self, **kw):
        self.__dict__.update(dict(name=None, version=None, check=False, auto=False, mode="on", purge=False, json=False, waybar=None, bar=False, direction="up", extension=None, boot=False), **kw)


class AddonTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addons = os.path.join(self.tmp, "addons")
        os.makedirs(self.addons)
        with open(os.path.join(self.addons, "demo.toml"), "w") as fh:
            fh.write('name = "demo"\ntitle = "Demo"\n[source]\ntype = "fake"\n[files]\n"demo" = "bin/demo"\n[links]\ndemo = "bin/demo"\n')
        self.m = load(os.path.join(self.tmp, "state"), self.addons)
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
        # run0 opens a login session with umask 027: the folder and state of an add-on were then
        # unreadable to the user, so the bar saw no VPN client and the command said "permission
        # denied"
        old = os.umask(0o027)
        argv = sys.argv
        try:
            sys.argv = ["quarkos-addons", "install", "demo"]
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

    def test_update_check_records_and_update_installs_and_keeps_no_old_version(self):
        self.m.cmd_install(Args(name="demo"))
        self.latest = "1.1.0"
        self.m.cmd_update(Args(check=True))
        self.assertEqual(self.m.read_updates()["demo"]["latest"], "1.1.0")
        self.assertEqual(self.m.read_state("demo")["version"], "1.0.0", "--check changes nothing")
        self.m.cmd_update(Args(auto=True))
        self.assertEqual(self.m.read_state("demo")["version"], "1.0.0", "the timer (--auto) updates only what was switched on")
        self.m.cmd_update(Args(name="demo"))
        self.assertEqual(self.m.read_state("demo")["version"], "1.1.0")
        self.assertEqual(os.listdir(os.path.join(self.m.ROOT, "demo", "versions")), ["1.1.0"])
        self.assertNotIn("previous", self.m.read_state("demo"))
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


class GenericRulesTests(unittest.TestCase):
    """what the image does for any add-on that asks: fonts fontconfig finds, and files in /etc"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.addons = os.path.join(self.tmp, "addons")
        os.makedirs(self.addons)
        self.write('fonts = true\n[etc]\n"demo/policy.json" = "from the add-on"\n')

    def write(self, more):
        with open(os.path.join(self.addons, "demo.toml"), "w") as fh:
            fh.write('name = "demo"\n' + more + '[source]\ntype = "fake"\n[files]\n"demo.ttf" = "fonts/demo.ttf"\n')
        self.m = load(os.path.join(self.tmp, "state"), self.addons)
        self.m.SOURCES["fake"] = (lambda src: "1", lambda src, v: (zip_of({"demo.ttf": b"a font"}), "zip", "a test source", "checksum"))
        self.link = os.path.join(self.m.ROOT, ".fonts", "demo")
        self.policy = os.path.join(self.m.ETC, "demo", "policy.json")

    def read(self, path):
        with open(path) as fh:
            return fh.read()

    def test_the_fonts_of_an_addon_are_linked_where_fontconfig_looks(self):
        self.m.cmd_install(Args(name="demo"))
        self.assertEqual(os.readlink(self.link), os.path.join("..", "demo", "current", "fonts"))
        self.assertEqual(self.read(os.path.join(self.link, "demo.ttf")), "a font")
        self.assertEqual(self.m.installed_names(), ["demo"], "the folder of links is not an add-on")
        self.m.cmd_remove(Args(name="demo"))
        self.assertFalse(os.path.lexists(self.link))

    def test_a_boot_completes_what_was_installed_before_the_image_changed(self):
        self.m.cmd_install(Args(name="demo"))
        os.unlink(self.link)
        os.unlink(self.policy)  # an image that no longer ships the file takes it out of /etc
        self.m.cmd_sync(Args(boot=True))
        self.assertTrue(os.path.islink(self.link))
        self.assertEqual(self.read(self.policy), "from the add-on")

    def test_a_settings_file_of_yours_is_not_written_over(self):
        self.m.cmd_install(Args(name="demo"))
        with open(self.policy, "w") as fh:
            fh.write("mine")
        self.m.cmd_sync(Args(boot=True))
        self.assertEqual(self.read(self.policy), "mine")

    def test_a_settings_file_cannot_lead_out_of_etc(self):
        for bad in ("../out", "/tmp/out", "a/../../out", "."):
            self.write(f'[etc]\n"{bad}" = "x"\n')
            with self.assertRaises(RuntimeError, msg=bad):
                self.m.check_own_files(self.m.load_addons()["demo"])
            self.m.seed_etc(self.m.load_addons()["demo"])
        self.assertFalse(os.path.exists(os.path.join(self.m.ROOT, "out")))


class HostileInputTests(unittest.TestCase):
    """a vendor, or whoever sits behind its HTTPS, controls the version string and the archive; the
    program runs as root and makes and removes paths from the first and unpacks the second"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.addons = os.path.join(self.tmp, "addons")
        os.makedirs(self.addons)
        with open(os.path.join(self.addons, "demo.toml"), "w") as fh:
            fh.write('name = "demo"\ntitle = "Demo"\n[source]\ntype = "fake"\n[files]\n"demo" = "bin/demo"\n[links]\ndemo = "bin/demo"\n')
        self.root = os.path.join(self.tmp, "state")
        self.m = load(self.root, self.addons)
        self.latest = "1.0.0"
        self.asked = []

        def get(src, v):
            self.asked.append(v)
            return zip_of({"demo": b"#!/bin/sh\necho one\n"}), "zip", "a test source", "checksum"

        self.m.SOURCES["fake"] = (lambda src: self.latest, get)

    def test_a_version_that_leaves_the_folder_is_refused_and_nothing_is_made(self):
        for bad in ("../../../../etc/x", "1.0/../..", "/etc", "1.0 ", "1.0\x1b[2J", "", ".hidden", "a" * 80):
            self.latest = bad
            with self.assertRaises(RuntimeError, msg=repr(bad)):
                self.m.cmd_install(Args(name="demo"))
            self.assertEqual(self.asked, [], "nothing was even downloaded")
            self.assertFalse(os.path.exists(os.path.join(self.root, "demo")), "no folder was made for it")

    def test_a_version_given_on_the_command_line_is_checked_too(self):
        with self.assertRaises(RuntimeError):
            self.m.cmd_install(Args(name="demo", version="../../x"))
        self.assertEqual(self.asked, [])

    def test_a_plain_version_is_accepted(self):
        for ok in ("1.0.0", "2026.239.6882", "0.85.1-rc1", "1.2.3+build5", "1.2~beta"):
            self.assertEqual(self.m.check_version(ok), ok)

    def test_stage_checks_the_version_itself(self):
        r = self.m.load_addons()["demo"]
        with self.assertRaises(RuntimeError):
            self.m.stage(r, "../../escape")
        self.assertEqual(self.asked, [])

    def test_update_check_reports_a_bad_version_and_goes_on(self):
        self.m.cmd_install(Args(name="demo"))
        self.latest = "../../etc"
        rc, out = capture(self.m.cmd_update, Args(check=True))
        self.assertEqual(rc, 1)
        self.assertIn("could not check", out)
        self.assertEqual(self.m.read_state("demo")["version"], "1.0.0")

    def test_a_name_that_is_not_a_addon_name_is_never_a_path(self):
        for bad in ("../x", "..", "a/b", "A", ".stage-x", "x" * 40, ""):
            with self.assertRaises(ValueError, msg=repr(bad)):
                self.m.pdir(bad)
            self.assertIsNone(self.m.read_state(bad))

    def test_remove_of_a_path_name_says_not_installed_and_removes_nothing(self):
        victim = os.path.join(self.tmp, "victim")
        os.makedirs(victim)
        with open(os.path.join(victim, "state.json"), "w") as fh:
            fh.write("{}")
        os.makedirs(self.root, exist_ok=True)
        rc, out = capture(self.m.cmd_remove, Args(name="../victim"))
        self.assertEqual(rc, 1)
        self.assertTrue(os.path.exists(os.path.join(victim, "state.json")))

    def test_the_list_of_installed_ignores_the_folders_that_are_not_addons(self):
        self.m.cmd_install(Args(name="demo"))
        os.makedirs(os.path.join(self.root, ".stage-abc"))
        self.assertEqual(self.m.installed_names(), ["demo"])


class OwnFilesTests(unittest.TestCase):
    """an add-on carries its own scripts, drop-ins and extra units: nothing of it lives in the image"""

    ADDON = (
        'name = "own"\n[source]\ntype = "fake"\n[files]\n"own" = "bin/own"\n[links]\nown = "bin/own"\n'
        '[unit]\nname = "own.service"\ntext = "[Service]\\nExecStart={current}/bin/own\\n"\n'
        "[unit.dropins]\nquarkos-wants = \"[Unit]\\nWants=own-helper.service\\n\"\n"
        "[unit.extra]\n\"own-helper.service\" = \"[Service]\\nExecStart={current}/support/helper\\n\"\n"
        "[support.helper]\nexec = true\ntext = \"#!/bin/sh\\necho {current}\\n\"\n"
        "[support.\"data/list\"]\ntext = \"one\\n\"\n"
    )

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.dir = os.path.join(self.tmp, "addons")
        os.makedirs(self.dir)
        self.put(self.ADDON)
        self.m = load(os.path.join(self.tmp, "state"), self.dir)
        self.calls = []
        self.m.sysctl = lambda *a, check=False: self.calls.append(a) or 0
        self.m.SOURCES["fake"] = (lambda src: "1.0.0", lambda src, v: (zip_of({"own": b"#!/bin/sh\n"}), "zip", "a test source", "checksum"))

    def put(self, text):
        with open(os.path.join(self.dir, "own.toml"), "w") as fh:
            fh.write(text)

    def path(self, *parts):
        return os.path.join(self.m.pdir("own"), *parts)

    def install(self):
        capture(self.m.cmd_install, Args(name="own"))

    def test_remove_clears_a_failed_state_that_the_stop_left(self):
        self.install()
        del self.calls[:]
        capture(self.m.cmd_remove, Args(name="own"))
        after = self.calls[self.calls.index(("daemon-reload",)):]
        self.assertIn(("reset-failed", "own.service"), after)
        self.assertIn(("reset-failed", "own-helper.service"), after)

    def test_install_writes_them_where_the_generator_and_the_version_folder_expect(self):
        self.install()
        helper = self.path("current", "support", "helper")
        with open(helper) as fh:
            self.assertEqual(fh.read(), f"#!/bin/sh\necho {self.path('current')}\n")
        self.assertTrue(os.access(helper, os.X_OK))
        self.assertFalse(os.access(self.path("current", "support", "data", "list"), os.X_OK))
        with open(self.path("unit", "own.service.d", "quarkos-wants.conf")) as fh:
            self.assertEqual(fh.read(), "[Unit]\nWants=own-helper.service\n")
        with open(self.path("units", "own-helper.service")) as fh:
            self.assertIn(f"ExecStart={self.path('current')}/support/helper", fh.read())
        self.assertEqual(self.m.cmd_verify(Args()), 0, "they are in the hashes of the version")
        with open(helper, "a") as fh:
            fh.write("# changed\n")
        self.assertEqual(self.m.cmd_verify(Args()), 1)

    def test_the_generator_copies_the_extra_unit_and_wants_only_the_main_one(self):
        self.install()
        out = os.path.join(self.tmp, "generated")
        os.makedirs(out)
        generator = os.path.join(REPO, "system_files", "usr", "lib", "systemd", "system-generators", "quarkos-addons-generator")
        subprocess.run(["sh", generator, out], env=dict(os.environ, QUARKOS_ADDONS_ROOT=self.m.ROOT), check=True)
        self.assertEqual(sorted(os.listdir(out)), ["multi-user.target.wants", "own-helper.service", "own.service", "own.service.d"])
        self.assertEqual(os.listdir(os.path.join(out, "multi-user.target.wants")), ["own.service"])
        self.assertIn("quarkos-wants.conf", os.listdir(os.path.join(out, "own.service.d")))

    def test_a_addon_that_gains_them_in_an_image_update_gets_them_at_the_next_sync(self):
        self.put(self.ADDON.split("[unit.dropins]")[0])
        self.install()
        self.assertFalse(os.path.exists(self.path("current", "support")))
        self.put(self.ADDON)
        self.assertEqual(self.m.cmd_sync(Args()), 0)
        self.assertTrue(os.access(self.path("current", "support", "helper"), os.X_OK))
        self.assertTrue(os.path.exists(self.path("units", "own-helper.service")))
        self.assertEqual(self.m.cmd_verify(Args()), 0)
        stamp = os.stat(self.path("current", "support", "helper")).st_mtime_ns
        self.assertFalse(self.m.refresh_own(self.m.load_addons()["own"]), "nothing to do the second time")
        self.assertEqual(os.stat(self.path("current", "support", "helper")).st_mtime_ns, stamp)

    def test_update_reloads_systemd_once_when_it_brought_them(self):
        self.put(self.ADDON.split("[unit.dropins]")[0])
        self.install()
        self.put(self.ADDON)
        del self.calls[:]
        self.m.cmd_update(Args())
        self.assertEqual(self.calls.count(("daemon-reload",)), 1)

    def test_paths_that_leave_the_folder_are_refused_before_anything_is_installed(self):
        for bad in ('[support."../evil"]\ntext = "x"\n', '[support."/etc/evil"]\ntext = "x"\n', '[support."a/../../b"]\ntext = "x"\n',
                    '[support."a b"]\ntext = "x"\n', '[support.x]\nexec = true\n',
                    '[unit.extra."../x.service"]\ntext = "x"\n', '[unit.extra."own.service"]\n',
                    '[unit.dropins."10-quarkos-addons"]\n'):
            with self.subTest(bad=bad):
                self.put(self.ADDON.split("[unit.dropins]")[0] + bad)
                with self.assertRaises(RuntimeError):
                    self.m.check_own_files(self.m.load_addons()["own"])
        self.put(self.ADDON.split("[unit.dropins]")[0] + '[unit.dropins]\n"../x" = "x"\n')
        with self.assertRaises(RuntimeError):
            capture(self.m.cmd_install, Args(name="own"))
        self.assertIsNone(self.m.read_state("own"))
        self.assertFalse(os.path.exists(os.path.join(self.m.ROOT, "x.conf")))

    def test_a_unit_of_the_session_is_written_and_generated_for_the_session_target(self):
        self.put(self.ADDON + '[user_units]\n"own-notify.service" = "[Service]\\nExecStart={current}/bin/own\\n"\n')
        self.install()
        with open(self.path("user-units", "own-notify.service")) as fh:
            self.assertEqual(fh.read(), f"[Service]\nExecStart={self.path('current')}/bin/own\n")
        generator = os.path.join(REPO, "system_files", "usr", "lib", "systemd", "user-generators", "quarkos-addons-user-generator")
        # also for a service that does not start at boot: it may be connected later
        for enabled in (True, False):
            out = os.path.join(self.tmp, f"user-{enabled}")
            os.makedirs(out)
            st = self.m.read_state("own")
            st["enabled"] = enabled
            self.m.write_state("own", st)
            subprocess.run(["sh", generator, out], env=dict(os.environ, QUARKOS_ADDONS_ROOT=self.m.ROOT), check=True)
            self.assertEqual(sorted(os.listdir(out)), ["own-notify.service", "sway-session.target.wants"])
            self.assertEqual(os.listdir(os.path.join(out, "sway-session.target.wants")), ["own-notify.service"])
        self.put(self.ADDON)
        self.m.cmd_sync(Args())
        self.assertFalse(os.path.exists(self.path("user-units")), "an add-on that drops it takes it away")
        with self.assertRaises(RuntimeError):
            self.put(self.ADDON + '[user_units]\n"../x.service" = "x"\n')
            self.m.check_own_files(self.m.load_addons()["own"])

    def test_removing_it_stops_the_helper_too(self):
        self.install()
        del self.calls[:]
        self.m.cmd_remove(Args(name="own"))
        self.assertIn(("stop", "own-helper.service"), self.calls)
        self.assertFalse(os.path.exists(self.path()))

    def test_a_new_addon_without_the_extra_unit_stops_and_forgets_it(self):
        self.install()
        old = self.m.load_addons()["own"]
        self.put(self.ADDON.split("[unit.extra]")[0])
        new = self.m.load_addons()["own"]
        del self.calls[:]
        self.m.apply_addon(old, new)
        self.assertEqual(self.calls, [("stop", "own-helper.service")])
        self.m.write_unit(new)
        self.assertFalse(os.path.exists(self.path("units")))


class BootTests(unittest.TestCase):
    """whether an installed VPN client starts with the computer"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        addons = os.path.join(self.tmp, "addons")
        os.makedirs(addons)
        with open(os.path.join(addons, "vpn.toml"), "w") as fh:
            fh.write('name = "vpn"\n[source]\ntype = "github"\nrepo = "a/b"\n[status]\ndriver = "systemd"\n'
                     '[commands]\nup = ["vpn", "up"]\n[unit]\nname = "vpn.service"\ntext = "[Service]"\n')
        self.m = load(os.path.join(self.tmp, "state"), addons)
        self.vdir = os.path.join(self.m.pdir("vpn"), "current")
        os.makedirs(os.path.join(self.m.pdir("vpn"), "unit"))
        os.makedirs(self.vdir)
        with open(os.path.join(self.m.pdir("vpn"), "unit", "vpn.service"), "w") as fh:
            fh.write("[Service]\n")
        self.m.write_state("vpn", {"name": "vpn", "version": "1", "enabled": True})
        self.calls = []
        # is-active: not running; is-failed: not failed
        self.m.sysctl = lambda *a, check=False: self.calls.append(a) or (1 if a[0].startswith("is-") else 0)

    def wanted_at_boot(self):
        out = os.path.join(self.tmp, "generated")
        shutil.rmtree(out, ignore_errors=True)
        os.makedirs(out)
        generator = os.path.join(REPO, "system_files", "usr", "lib", "systemd", "system-generators", "quarkos-addons-generator")
        subprocess.run(["sh", generator, out], env=dict(os.environ, QUARKOS_ADDONS_ROOT=self.m.ROOT), check=True)
        return os.path.lexists(os.path.join(out, "multi-user.target.wants", "vpn.service"))

    def test_boot_off_and_on_decide_what_the_generator_wants(self):
        self.assertTrue(self.wanted_at_boot())
        self.m.cmd_boot(Args(name="vpn", mode="off"))
        self.assertFalse(self.wanted_at_boot())
        self.m.cmd_boot(Args(name="vpn", mode="on"))
        self.assertTrue(self.wanted_at_boot())

    def test_off_by_choice_is_not_connected_and_connect_starts_the_service_first(self):
        self.assertEqual(self.m.gather()[0]["state"], "stopped")
        self.m.cmd_boot(Args(name="vpn", mode="off"))
        self.assertEqual(self.m.gather()[0]["state"], "disconnected")
        self.m.addon_command = lambda argv, path=None: self.calls.append(tuple(argv)) or 0
        del self.calls[:]
        self.m.cmd_connect(Args(name="vpn", direction="up"))
        self.assertEqual(self.calls, [("start", "vpn.service"), ("vpn", "up")])

    def test_connect_starts_the_service_that_disconnect_stopped_also_when_boot_is_on(self):
        self.assertTrue(self.m.read_state("vpn").get("enabled", True))
        self.m.addon_command = lambda argv, path=None: self.calls.append(tuple(argv)) or 0
        del self.calls[:]
        self.m.cmd_connect(Args(name="vpn", direction="up"))
        self.assertEqual(self.calls, [("start", "vpn.service"), ("vpn", "up")])

    def test_disconnect_can_stop_the_service_instead_of_running_a_command(self):
        path = os.path.join(self.tmp, "addons", "vpn.toml")
        with open(path) as fh:
            text = fh.read()
        with open(path, "w") as fh:
            fh.write(text.replace('up = ["vpn", "up"]', 'up = ["vpn", "up"]\ndown = "service"'))
        self.m.addon_command = lambda argv, path=None: self.fail(f"ran {argv}")
        self.assertEqual(self.m.cmd_connect(Args(name="vpn", direction="down")), 0)
        self.assertEqual(self.calls, [("stop", "vpn.service")])
        with open(os.path.join(SHIPPED, "twingate", "addon.toml")) as fh:
            self.assertIn('down = "service"', fh.read())

    def test_twingate_setup_answer_reaches_the_boot_setting(self):
        with open(os.path.join(SHIPPED, "twingate", "addon.toml")) as fh:
            self.assertIn('login_path = "{current}/support/login"', fh.read())
        text = shipped("twingate")["support"]["login/systemctl"]["text"]
        fake = os.path.join(self.tmp, "fake")
        with open(fake, "w") as fh:
            fh.write('#!/bin/sh\necho "$0 $*"\n')
        os.chmod(fake, 0o755)
        shim = os.path.join(self.tmp, "systemctl")
        with open(shim, "w") as fh:
            fh.write(text.replace("/usr/bin/quarkos", fake).replace("/usr/bin/systemctl", fake))
        for args, want in ((["enable", "twingate"], "addons boot twingate on"), (["disable", "twingate"], "addons boot twingate off"),
                           (["start", "twingate"], "start twingate")):
            out = subprocess.run(["sh", shim, *args], capture_output=True, text=True, check=True).stdout
            self.assertEqual(out.strip(), f"{fake} {want}")


class UnpackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.m = load(os.path.join(self.tmp, "state"), os.path.join(self.tmp, "r"))

    def tar_of(self, members):
        b = io.BytesIO()
        with tarfile.open(fileobj=b, mode="w") as tf:
            for name, kind, payload in members:
                ti = tarfile.TarInfo(name)
                if kind == "file":
                    ti.size = len(payload)
                    ti.mode = 0o4755
                    tf.addfile(ti, io.BytesIO(payload))
                elif kind == "link":
                    ti.type = tarfile.SYMTYPE
                    ti.linkname = payload
                    tf.addfile(ti)
        return b.getvalue()

    def unpack(self, members):
        dest = os.path.join(self.tmp, "w")
        os.makedirs(dest, exist_ok=True)
        return self.m.unpack(self.tar_of(members), "tar", dest)

    def test_a_link_to_a_file_of_the_system_is_left_out(self):
        out = self.unpack([("bin/netbird", "link", "/etc/shadow"), ("bin/ok", "file", b"x"), ("up", "link", "../../../etc/passwd")])
        self.assertTrue(os.path.isfile(os.path.join(out, "bin", "ok")))
        self.assertFalse(os.path.lexists(os.path.join(out, "bin", "netbird")), "the absolute link is not unpacked")
        self.assertFalse(os.path.lexists(os.path.join(out, "up")), "nor the one that climbs out")

    def test_a_member_outside_the_folder_stops_the_unpacking(self):
        with self.assertRaises(RuntimeError):
            self.unpack([("../escape", "file", b"x")])
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "escape")))

    def test_the_setuid_bit_is_not_kept(self):
        out = self.unpack([("bin/x", "file", b"x")])
        self.assertEqual(os.stat(os.path.join(out, "bin", "x")).st_mode & 0o7000, 0)

    def test_a_link_inside_the_folder_is_kept(self):
        out = self.unpack([("lib/a.so.1", "file", b"x"), ("lib/a.so", "link", "a.so.1")])
        self.assertTrue(os.path.islink(os.path.join(out, "lib", "a.so")))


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


if os.environ.get("QUARKOS_REQUIRE_GPG") and not shutil.which("gpg"):
    raise SystemExit("gpg is required here and is not installed: its tests would be skipped without a word")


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


class LinkCommandsTests(unittest.TestCase):
    def test_another_sync_can_be_at_the_same_link(self):
        with tempfile.TemporaryDirectory() as root:
            mod = load(root, root)
            r = {"name": "demo", "links": {"demo": "bin/demo"}}
            mod.link_commands(r)
            os.unlink(os.path.join(root, "bin", "demo"))  # the other one has just removed it
            with mock.patch.object(mod.os.path, "islink", return_value=True):
                mod.link_commands(r)
            mod.link_commands(r)
            self.assertEqual(os.listdir(os.path.join(root, "bin")), ["demo"])
            self.assertEqual(os.readlink(os.path.join(root, "bin", "demo")), "../demo/current/bin/demo")


class StatusCheckTests(unittest.TestCase):
    """the check an add-on brings (support/status) turns what its program says into the bar's state"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def check(self, name, program, says):
        """run the shipped check of an add-on next to a fake of its program"""
        for d in ("support", "bin"):
            os.makedirs(os.path.join(self.tmp, name, d), exist_ok=True)
        path = os.path.join(self.tmp, name, "support", "status")
        shutil.copy(os.path.join(SHIPPED, name, "support", "status"), path)
        fake = os.path.join(self.tmp, name, "bin", program)
        with open(fake, "w") as fh:
            fh.write("#!/bin/sh\ncat <<'EOF'\n%s\nEOF\n" % says)
        os.chmod(fake, 0o755)
        out = subprocess.run([sys.executable, "-I", path], capture_output=True, text=True, check=True).stdout
        return tuple(out.rstrip("\n").split("\t"))

    def test_tailscale(self):
        for says, state in (("Running", "connected"), ("Starting", "connecting"), ("Stopped", "disconnected"),
                            ("NeedsLogin", "attention"), ("NeedsMachineAuth", "attention")):
            self.assertEqual(self.check("tailscale", "tailscale", '{"BackendState":"%s"}' % says)[0], state)
        self.assertEqual(self.check("tailscale", "tailscale", "not json")[0], "stopped")

    def test_netbird(self):
        for says, state in (("Connected", "connected"), ("Idle", "disconnected"), ("NeedsLogin", "attention")):
            self.assertEqual(self.check("netbird", "netbird", '{"daemonStatus":"%s"}' % says)[0], state)
        self.assertEqual(self.check("netbird", "netbird", "[]")[0], "stopped")

    def test_twingate_without_its_daemon(self):
        if os.path.exists("/run/twingate/auth.sock"):
            self.skipTest("this machine runs Twingate")
        state, words = self.check("twingate", "twingate-classic", "online")
        self.assertEqual(state, "disconnected")
        self.assertIn("quarkos addons login twingate", words)

    def test_a_shipped_check_is_named_by_its_add_on(self):
        for name in ("netbird", "tailscale", "twingate"):
            r = shipped(name)
            self.assertEqual(r["status"]["check"], "status", name)
            self.assertTrue(r["support"]["status"]["exec"], name)
            self.assertIn("quarkos addons login " + name, r["support"]["status"]["text"])

    def test_what_a_check_prints_is_not_trusted_on_a_terminal_or_as_a_state(self):
        m = load(os.path.join(self.tmp, "state"), os.path.join(self.tmp, "none"))
        r = {"name": "demo", "status": {"check": "status"}}
        path = os.path.join(m.ROOT, "demo", "current", "support", "status")
        os.makedirs(os.path.dirname(path))
        for says, want in (("connected\\ton\\033[31m line\\nmore", ("connected", "on[31m line")), ("attention", ("attention", "attention")),
                           ("great\\tfine", ("stopped", "its status check did not answer")), ("", ("stopped", "its status check did not answer"))):
            with open(path, "w") as fh:
                fh.write("#!/bin/sh\nprintf '%s\\n' \"$(printf '" + says + "')\"\n")
            os.chmod(path, 0o755)
            self.assertEqual(m.probe(r, {}), want, says)
        r["status"]["check"] = "../../../usr/bin/id"
        self.assertEqual(m.probe(r, {})[0], "stopped")


class PinnedPackagesTests(unittest.TestCase):
    """extra-fonts: the packages are named in the add-on with their SHA-256, and each signature is checked"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.addons = os.path.join(self.tmp, "addons")
        os.makedirs(self.addons)
        self.blobs = {"a.rpm": zip_of({"one": b"1"}), "b.rpm": zip_of({"two": b"2"})}
        self.m = load(os.path.join(self.tmp, "state"), self.addons)
        sums = "".join(f'"{n}" = "{self.m.sha256(b)}"\n' for n, b in self.blobs.items())
        with open(os.path.join(self.addons, "type.toml"), "w") as fh:
            fh.write('name = "type"\ntitle = "Type"\nfonts = true\n[source]\ntype = "rpm-pinned"\nbase = "https://example/p"\nversion = "1.1"\n'
                     'gpg_key = "keys/k.asc"\ngpg_fingerprint = "' + "A" * 40 + '"\n[source.packages]\n' + sums +
                     '[files]\n"usr/share/fonts/one.ttf" = "fonts/one.ttf"\n"usr/share/fonts/two.ttf" = "fonts/two.ttf"\n')
        self.fetched, self.signed = [], []
        self.m.fetch = lambda url, binary=True: self.fetched.append(url) or self.blobs[url.rsplit("/", 1)[1]]
        self.m.VendorKey = lambda src, wd: type("Key", (), {"fpr": src["gpg_fingerprint"]})()
        self.m.rpm_checksig = lambda key, data, wd, what: self.signed.append(what)
        real = subprocess.run

        def run(cmd, *a, **kw):
            # no rpm needed here: each "package" turns into a tar with one font in it
            if cmd[0] != "rpm2archive":
                return real(cmd, *a, **kw)
            name = zipfile.ZipFile(io.BytesIO(kw["input"])).namelist()[0]
            b = io.BytesIO()
            with tarfile.open(fileobj=b, mode="w") as tf:
                ti = tarfile.TarInfo(f"./usr/share/fonts/{name}.ttf")
                ti.size = 4
                tf.addfile(ti, io.BytesIO(b"font"))
            return subprocess.CompletedProcess(cmd, 0, b.getvalue(), b"")

        patch = mock.patch.object(self.m.subprocess, "run", run)
        patch.start()
        self.addCleanup(patch.stop)

    def addon(self):
        return self.m.load_addons()["type"]

    def test_the_key_is_the_file_next_to_the_addon(self):
        self.assertEqual(self.addon()["source"]["gpg_key"], os.path.join(self.addons, "keys", "k.asc"))

    def test_every_package_is_hashed_and_its_signature_checked(self):
        data, kind, _, level = self.m.get_package(self.addon(), "1.1")
        self.assertEqual((len(data), kind, level), (2, "rpms", "signed"))
        self.assertEqual(self.fetched, ["https://example/p/a.rpm", "https://example/p/b.rpm"])
        self.assertEqual(self.signed, ["a.rpm", "b.rpm"])

    def test_one_package_that_differs_is_refused(self):
        self.blobs["b.rpm"] += b"tampered"
        with self.assertRaises(RuntimeError) as c:
            self.m.get_package(self.addon(), "1.1")
        self.assertIn("mismatch for b.rpm", str(c.exception))

    def test_a_bad_signature_is_refused(self):
        def bad(*a):
            raise RuntimeError("signature not OK")

        self.m.rpm_checksig = bad
        with self.assertRaises(RuntimeError):
            self.m.get_package(self.addon(), "1.1")

    def test_only_the_version_the_addon_names_can_be_had(self):
        with self.assertRaises(RuntimeError):
            self.m.get_package(self.addon(), "1.0")
        self.assertEqual(self.fetched, [])

    def test_fonts_are_installed_as_files_that_nobody_runs(self):
        rc, out = capture(self.m.cmd_install, Args(name="type"))
        self.assertIsNone(rc, out)
        self.assertIn("restart the ones that are open", " ".join(out.split()))
        for f in ("one.ttf", "two.ttf"):
            self.assertEqual(os.stat(os.path.join(self.m.ROOT, "type", "current", "fonts", f)).st_mode & 0o777, 0o644)
        self.assertEqual(self.m.cmd_verify(Args()), 0)
        rc, out = capture(self.m.cmd_status, Args())
        self.assertIn("installed, fonts", out)
        rc, out = capture(self.m.cmd_info, Args(name="type"))
        self.assertIn("Type, a set of fonts", out)
        self.m.cmd_remove(Args(name="type"))
        self.assertIsNone(self.m.read_state("type"))


class ShippedAddonsTests(unittest.TestCase):
    def test_the_extra_fonts_are_pinned_and_fontconfig_looks_where_they_go(self):
        import tomllib
        r = shipped("extra-fonts")
        s = r["source"]
        self.assertEqual(s["gpg_fingerprint"], "4F50A6114CD5C6976A7F1179655A4B02F577861E", "Fedora 45's package signing key")
        self.assertTrue(os.path.isfile(os.path.join(SHIPPED, "extra-fonts", s["gpg_key"])))
        for name, want in s["packages"].items():
            self.assertRegex(want, r"\A[0-9a-f]{64}\Z", name)
        for member, rel in r["files"].items():
            self.assertTrue(member.startswith("usr/share/fonts/") and rel == "fonts/" + os.path.basename(member), member)
        with open(os.path.join(REPO, "system_files", "etc", "fonts", "local.conf")) as fh:
            self.assertIn("<dir>/var/lib/quarkos/addons/.fonts</dir>", fh.read())

    def test_tailscale_forbids_its_own_updates(self):
        policy = shipped("tailscale")["etc"]["tailscale/syspolicy.json"]
        self.assertEqual(json.loads(policy)["InstallUpdates"], "never")


    def test_every_addon_that_names_a_key_pins_its_fingerprint(self):
        d = os.path.join(os.path.dirname(HERE), "system_files", "usr", "share", "quarkos", "addons")
        names = sorted(os.listdir(d))
        self.assertEqual(names, ["1password", "1password-cli", "bitwarden-cli", "extra-fonts", "netbird", "proton-pass-cli", "tailscale", "twingate"])
        for f in names:
            r = shipped(f)
            s = r["source"]
            if s.get("gpg_key"):
                self.assertEqual(len(s["gpg_fingerprint"].replace(" ", "")), 40, f)
            self.assertIn(s["type"], ("github", "rpm-repo", "github-digest", "manifest", "rpm-pinned"), f)
        for name in ("1password", "1password-cli"):
            op = shipped(name)["source"]
            self.assertEqual(op["gpg_fingerprint"], "3FEF9748469ADBE15DA7CA80AC2D62742012EA22", "the fingerprint 1Password publishes for its Linux packages")
        ts = shipped("tailscale")
        self.assertEqual(ts["source"]["gpg_fingerprint"], "2596A99EAAB33821893C0A79458CA832957F5868", "the fingerprint of Tailscale's package signing key")
        self.assertEqual(ts["status"]["check"], "status")
        self.assertEqual(ts["unit"]["from_package"], "lib/systemd/system/tailscaled.service")


    def test_the_paths_twingate_looks_at_lead_to_programs_the_addon_installs(self):
        import re
        files = shipped("twingate")["files"]
        with open(os.path.join(os.path.dirname(HERE), "build_files", "build.sh")) as fh:
            links = re.findall(r"ln -s /var/lib/quarkos/addons/twingate/current/(\S+) /usr/bin/(\S+)", fh.read())
        self.assertEqual([name for _, name in links], ["twingate-notifier", "twingated"])
        for target, _ in links:
            self.assertIn(target, files.values())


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

    def test_the_loader_lists_the_libraries_and_ldd_is_never_run(self):
        prog = os.path.join(self.tmp, "prog")
        with open(prog, "wb") as fh:
            fh.write(b"\x7fELF....")
        seen = []
        self.m.LOADER = "/bin/sh"  # any file that exists: the command is what is checked
        self.m.run_out = lambda cmd, timeout=3: (seen.append(cmd), (0, ""))[1]
        self.m.missing_libraries(prog)
        self.assertEqual(seen, [["/bin/sh", "--list", prog]])

    @unittest.skipUnless(os.path.exists("/lib64/ld-linux-x86-64.so.2") and os.path.exists("/bin/true"), "needs glibc's loader")
    def test_the_real_loader_finds_nothing_missing_for_a_system_program(self):
        self.assertEqual(self.m.missing_libraries("/bin/true"), [])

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

    def test_a_client_that_takes_every_name_opens_the_lock(self):
        home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, home, ignore_errors=True)
        theme = os.path.join(home, ".config", "quarkos", "theme")
        os.makedirs(theme)
        with open(os.path.join(theme, "colors.env"), "w") as fh:
            fh.write("WARNING='#CDC699'\n")
        own = dict(self.row("NetBird", "connected"), lookups="own")
        takes = dict(self.row("Tailscale", "connected"), lookups="all")
        with mock.patch.dict(os.environ, {"HOME": home}):
            quiet, loud = self.entry(own), self.entry(own, takes)
        lock = "\U000F0340"
        self.assertNotIn(lock, quiet["text"])
        self.assertNotIn("encrypted DNS", quiet["tooltip"])
        self.assertTrue(loud["text"].endswith(f" 2 <span color='#CDC699'>{lock}</span>"), loud["text"])
        self.assertIn("Tailscale  connected, <span color='#CDC699'>takes every name lookup</span>", loud["tooltip"])
        self.assertIn("Your encrypted DNS is not used while it is connected.", loud["tooltip"])

    def test_without_a_theme_the_lock_has_no_colour(self):
        with mock.patch.dict(os.environ, {"HOME": "/nonexistent"}):
            e = self.entry(dict(self.row("Tailscale", "connected"), lookups="all"))
        self.assertTrue(e["text"].endswith(" 1 \U000F0340"), e["text"])


class StatusLookupsTests(unittest.TestCase):
    def test_status_says_which_client_takes_every_name(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        m = load(os.path.join(tmp, "state"), os.path.join(tmp, "r"))
        row = {"name": "tailscale", "state": "connected", "detail": "connected", "version": "1.0.0", "boot": True,
               "update": None, "login": "", "up": True, "lookups": "all"}
        m.gather = lambda: [row]
        rc, out = capture(m.cmd_status, Args())
        self.assertEqual(rc, 0)
        self.assertIn("connected, takes every name lookup", out)
        row["lookups"] = "own"
        self.assertNotIn("every name", capture(m.cmd_status, Args())[1])


class LookupsTests(unittest.TestCase):
    """which names a client's network link takes, from `resolvectl domain LINK`"""
    def lookups(self, out, rc=0, link="tailscale0"):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        m = load(os.path.join(tmp, "state"), os.path.join(tmp, "r"))
        asked = []
        m.run_out = lambda cmd, timeout=3: (asked.append(cmd), (rc, out))[1]
        got = m.lookups({"status": {"link": link} if link else {}})
        self.assertEqual(asked, [["resolvectl", "domain", link]] if link else [])
        return got

    def test_the_routing_domain_takes_every_name(self):
        self.assertEqual(self.lookups("Link 5 (tailscale0): ~. tail.example.com\n"), "all")

    def test_its_own_names_only(self):
        self.assertEqual(self.lookups("Link 5 (tailscale0): tail.example.com ~example.com\n"), "own")
        self.assertEqual(self.lookups("Link 5 (tailscale0):\n"), "own")

    def test_no_link_or_no_answer_says_nothing(self):
        self.assertEqual(self.lookups("", rc=1), "")
        self.assertEqual(self.lookups("", link=None), "")


class ConnectTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        addons = os.path.join(self.tmp, "addons")
        os.makedirs(addons)
        with open(os.path.join(addons, "vpn.toml"), "w") as fh:
            fh.write('name = "vpn"\ntitle = "Vpn"\n[source]\ntype = "fake"\n[files]\n"demo" = "bin/vpn"\n[links]\nvpn = "bin/vpn"\n'
                     '[commands]\nup = ["vpn", "on"]\ndown = ["vpn", "off"]\n[status]\ndriver = "systemd"\n')
        self.m = load(os.path.join(self.tmp, "state"), addons)
        self.m.SOURCES["fake"] = (lambda src: "1.0.0", lambda src, v: (zip_of({"demo": b"#!/bin/sh\necho \"$@\" > " + os.path.join(self.tmp, "ran").encode() + b"\n"}), "zip", "a test source", "checksum"))

    def test_connect_and_disconnect_run_the_command_of_the_addon(self):
        self.m.cmd_install(Args(name="vpn"))
        self.assertEqual(self.m.cmd_connect(Args(name="vpn", direction="up")), 0)
        self.assertEqual(open(os.path.join(self.tmp, "ran")).read().strip(), "on")
        self.m.cmd_connect(Args(name="vpn", direction="down"))
        self.assertEqual(open(os.path.join(self.tmp, "ran")).read().strip(), "off")

    def test_a_client_that_is_not_installed_is_refused(self):
        with self.assertRaises(SystemExit):
            self.m.cmd_connect(Args(name="vpn", direction="up"))

    def test_the_shipped_vpn_addons_name_both_commands(self):
        d = os.path.join(os.path.dirname(HERE), "system_files", "usr", "share", "quarkos", "addons")
        for n in ("netbird", "tailscale", "twingate"):
            c = shipped(n)["commands"]
            self.assertTrue(c["up"] and c["down"] and c["login"], n)

    def test_the_shipped_vpn_addons_name_their_network_link(self):
        for n, link in (("netbird", "wt0"), ("tailscale", "tailscale0"), ("twingate", "sdwan0")):
            self.assertEqual(shipped(n)["status"]["link"], link, n)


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


class ExtensionAuditTests(unittest.TestCase):
    """quarkos check audit: an extension is the image's only when the image's own /etc has it"""
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def policy(self, folder, name):
        path = os.path.join(self.root, folder, "brave", "policies", "managed", name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write('{"ExtensionInstallForcelist": ["x"]}')

    def audit(self):
        share = os.path.join(REPO, "system_files", "usr", "share", "quarkos")
        run = subprocess.run(["bash", os.path.join(REPO, "system_files", "usr", "libexec", "quarkos", "cmd", "audit"), "--static", "--plain"],
                             env=dict(os.environ, QUARKOS_ROOT=self.root, QUARKOS_SHARE=share), capture_output=True, text=True, timeout=120, check=False)
        return [ln.strip() for ln in run.stdout.splitlines() if "xtension" in ln and "force-install" in ln]

    def test_an_extension_you_chose_does_not_fail_the_audit(self):
        os.makedirs(os.path.join(self.root, "usr", "etc"))
        self.policy("etc", "50-quarkos-extensions.json")
        lines = self.audit()
        self.assertFalse([ln for ln in lines if ln.startswith("FAIL")], lines)
        self.assertTrue([ln for ln in lines if "50-quarkos-extensions.json" in ln], lines)

    def test_an_extension_of_the_image_fails_it(self):
        self.policy("usr/etc", "10-image.json")
        self.assertTrue([ln for ln in self.audit() if ln.startswith("FAIL")])

    def test_in_the_image_build_etc_is_the_image(self):
        self.policy("etc", "10-image.json")
        self.assertTrue([ln for ln in self.audit() if ln.startswith("FAIL")])


class ExtensionTests(unittest.TestCase):
    """the official Brave extension of a password manager: one policy file that lists the ones the user chose"""
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addons = os.path.join(self.tmp, "addons")
        os.makedirs(self.addons)
        ids = {"pw": "a" * 32, "pw2": "b" * 32}
        for n, i in ids.items():
            with open(os.path.join(self.addons, n + ".toml"), "w") as fh:
                fh.write(f'name = "{n}"\ntitle = "{n}"\n[source]\ntype = "fake"\n[files]\n"demo" = "bin/{n}"\n[links]\n{n} = "bin/{n}"\n[extension]\nname = "{n}"\nid = "{i}"\n')
        with open(os.path.join(self.addons, "plain.toml"), "w") as fh:
            fh.write('name = "plain"\ntitle = "Plain"\n[source]\ntype = "fake"\n[files]\n"demo" = "bin/plain"\n[links]\nplain = "bin/plain"\n')
        self.m = load(os.path.join(self.tmp, "state"), self.addons)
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

    def test_an_app_and_its_cli_share_one_entry(self):
        same = self.ids["pw"]
        r = self.m.load_addons()
        r["pw2"]["extension"]["id"] = same
        self.m.load_addons = lambda: r
        self.m.cmd_extension(Args(name="pw", mode="on"))
        self.m.cmd_extension(Args(name="pw2", mode="on"))
        self.assertEqual(self.lst(), [f"{same};{self.m.WEBSTORE}"])

    def test_it_can_be_switched_off_and_on_later(self):
        self.m.cmd_install(Args(name="pw", extension=True))
        self.m.cmd_extension(Args(name="pw", mode="off"))
        self.assertFalse(os.path.exists(self.policy))
        self.m.cmd_extension(Args(name="pw", mode="on"))
        self.assertEqual(len(self.lst()), 1)

    def test_it_works_without_the_program(self):
        self.m.cmd_extension(Args(name="pw", mode="on"))
        self.assertEqual(self.lst(), [f"{self.ids['pw']};{self.m.WEBSTORE}"])
        self.assertEqual(self.m.installed_names(), [])
        row = next(d for d in self.m.list_data() if d["name"] == "pw")
        self.assertEqual(row["state"], "not installed")
        self.assertIn("Brave extension on", row["desc"])
        self.m.cmd_extension(Args(name="pw", mode="off"))
        self.assertFalse(os.path.exists(self.policy))

    def test_removing_the_program_keeps_its_extension(self):
        self.m.cmd_install(Args(name="pw", extension=True))
        self.m.cmd_remove(Args(name="pw"))
        self.assertEqual(self.lst(), [f"{self.ids['pw']};{self.m.WEBSTORE}"])
        self.m.cmd_extension(Args(name="pw", mode="off"))
        self.assertFalse(os.path.exists(self.policy))

    def test_installing_the_program_keeps_an_extension_chosen_before(self):
        self.m.cmd_extension(Args(name="pw", mode="on"))
        self.m.cmd_install(Args(name="pw", extension=False))
        self.m.cmd_install(Args(name="pw2", extension=True))
        self.assertEqual(self.lst(), sorted(f"{i};{self.m.WEBSTORE}" for i in self.ids.values()))

    def test_a_choice_kept_in_the_state_of_a_program_is_not_lost(self):
        """how an earlier image recorded it"""
        self.m.cmd_install(Args(name="pw"))
        self.m.write_state("pw", dict(self.m.read_state("pw"), extension=True))
        self.m.cmd_extension(Args(name="pw2", mode="on"))
        self.assertEqual(len(self.lst()), 2)
        self.assertNotIn("extension", self.m.read_state("pw"))
        self.m.cmd_remove(Args(name="pw"))
        self.assertEqual(len(self.lst()), 2)

    def test_removing_a_program_of_an_earlier_image_keeps_its_extension(self):
        self.m.cmd_install(Args(name="pw"))
        self.m.write_state("pw", dict(self.m.read_state("pw"), extension=True))
        self.m.cmd_remove(Args(name="pw"))
        self.assertEqual(self.lst(), [f"{self.ids['pw']};{self.m.WEBSTORE}"])

    def test_a_addon_without_an_extension_is_never_asked_and_cannot_have_one(self):
        self.m.cmd_install(Args(name="plain", extension=True))
        self.assertFalse(os.path.exists(self.policy))
        with self.assertRaises(SystemExit):
            self.m.cmd_extension(Args(name="plain", mode="on"))

    def test_a_bad_extension_id_is_ignored(self):
        with open(os.path.join(self.addons, "pw.toml"), "a") as fh:
            fh.write("")
        r = self.m.load_addons()["pw"]
        r["extension"]["id"] = "../../etc"
        self.assertIsNone(self.m.extension_of(r))

    def test_the_shipped_password_managers_have_the_ids_of_the_chrome_web_store(self):
        d = os.path.join(os.path.dirname(HERE), "system_files", "usr", "share", "quarkos", "addons")
        want = {"1password": "aeblfdkhhhdcdjpifhhbdiojplfjncoa", "1password-cli": "aeblfdkhhhdcdjpifhhbdiojplfjncoa", "bitwarden-cli": "nngceckbapebfimnlniiiahkandclblb", "proton-pass-cli": "ghmbeldphafepmbegfdlkpapadhbakde"}
        for n, i in want.items():
            self.assertEqual(shipped(n)["extension"]["id"], i, n)
        for n in ("netbird", "twingate", "tailscale"):
            self.assertNotIn("extension", shipped(n), n)


class OnePasswordAppTests(unittest.TestCase):
    """the app runs only with the SELinux domain that may create a user namespace (quarkos.te)"""
    def test_the_addon_asks_for_the_binary_it_installs(self):
        r = shipped("1password")
        self.assertEqual(r["sandbox"], r["links"]["1password"])
        self.assertIn(r["sandbox"], r["files"].values())
        self.assertNotIn("chrome-sandbox", " ".join(r["files"]), "setuid helper: the sandbox is the user namespace")

    def test_the_image_labels_no_addon_app_by_its_path(self):
        with open(os.path.join(SHARE, "selinux", "quarkos.fc")) as fh:
            self.assertNotIn("/app/", "".join(ln for ln in fh if not ln.startswith("#")))


class SandboxTests(unittest.TestCase):
    """`sandbox`: the one program of an add-on that may make a user namespace"""

    ADDON = 'title = "Demo"\nname = "demo"\n{}[source]\ntype = "fake"\n[files]\n"demo" = "app/demo"\n"helper" = "app/helper"\n'

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.dir = os.path.join(self.tmp, "addons")
        os.makedirs(self.dir)
        self.put('sandbox = "app/demo"\n')
        self.m = load(os.path.join(self.tmp, "state"), self.dir)
        self.calls, self.labels = [], []
        self.m.sysctl = lambda *a, check=False: self.calls.append(a) or 0
        self.m.chcon = lambda t, path: self.labels.append((t, path))
        self.m.SOURCES["fake"] = (lambda src: "1.0.0", lambda src, v: (zip_of({"demo": b"#!/bin/sh\n", "helper": b"#!/bin/sh\n"}),
                                                                       "zip", "a test source", "checksum"))

    def put(self, line):
        with open(os.path.join(self.dir, "demo.toml"), "w") as fh:
            fh.write(self.ADDON.format(line))

    def addon(self):
        return self.m.load_addons()["demo"]

    def program(self, rel="app/demo"):
        return os.path.join(os.path.realpath(os.path.join(self.m.pdir("demo"), "current")), rel)

    def install(self):
        return capture(self.m.cmd_install, Args(name="demo"))

    def test_an_install_asks_the_service_that_may_label(self):
        _, out = self.install()
        self.assertIn(("start", "quarkos-addons-label.service"), self.calls)
        self.assertIn("may make user namespaces", out)
        self.assertEqual(self.labels, [], "this process may not set the label itself")

    def test_the_service_labels_the_named_program_alone(self):
        self.install()
        capture(self.m.cmd_label, Args())
        self.assertEqual(self.labels, [("quarkos_addonapp_exec_t", self.program())])

    def test_in_the_domain_of_that_service_it_is_set_at_once(self):
        self.install()
        del self.calls[:]
        self.m.own_domain = lambda: "quarkos_addonlabel_t"
        self.m.label_sandbox(self.addon())
        self.assertEqual((self.calls, len(self.labels)), ([], 1))

    def test_boot_asks_for_the_label_again(self):
        self.install()
        del self.calls[:]
        capture(self.m.cmd_sync, Args(boot=True))
        self.assertIn(("start", "quarkos-addons-label.service"), self.calls)

    def test_without_the_key_nothing_is_labelled(self):
        self.put("")
        self.install()
        capture(self.m.cmd_label, Args())
        self.assertEqual(self.labels, [])
        self.assertNotIn(("start", "quarkos-addons-label.service"), self.calls)

    def test_1password_accepted_before_the_key_existed_keeps_its_label(self):
        r = {"name": "1password", "files": {"1password": "app/1password"}}
        app = os.path.join(self.m.pdir("1password"), "current", "app")
        os.makedirs(app)
        open(os.path.join(app, "1password"), "w").close()
        self.m.set_label(r)
        self.assertEqual([t for t, _ in self.labels], ["quarkos_onepassword_exec_t"])

    def test_anything_but_an_installed_file_is_refused(self):
        for value in ('"app"', '"app/other"', '"../demo"', '"/usr/bin/unshare"', "1", '["app/demo"]', '""'):
            self.put(f"sandbox = {value}\n")
            with self.assertRaisesRegex(RuntimeError, "sandbox", msg=value):
                self.m.check_own_files(self.addon())

    def test_a_link_in_its_place_is_not_labelled(self):
        self.install()
        os.remove(self.program())
        os.symlink(self.program("app/helper"), self.program())
        capture(self.m.cmd_label, Args())
        self.assertEqual(self.labels, [])

    def test_asking_for_it_is_a_change_that_waits_for_you(self):
        asks = self.addon()
        self.put("")
        self.assertNotEqual(self.m.root_parts(asks), self.m.root_parts(self.addon()))

    def test_no_to_the_question_installs_nothing(self):
        self.m.ui.ask = lambda question, default="n": False
        with mock.patch.object(self.m.sys.stdin, "isatty", return_value=True):
            rc, out = self.install()
        self.assertIn("was not installed", out)
        self.assertFalse(os.path.exists(self.m.pdir("demo")))

    def test_the_strict_apps_are_pointed_at_their_own_folder(self):
        tree = os.path.join(self.tmp, "tree")
        os.makedirs(os.path.join(tree, "app", "lib"))
        for f in ("app/demo", "app/lib/x.so", "app/plain"):
            open(os.path.join(tree, f), "w").close()
        rpaths = {"demo": "$ORIGIN:$ORIGIN/lib", "x.so": "${ORIGIN}/..", "plain": "/usr/lib64"}
        done = {}
        self.m.elf_rpath = lambda path: rpaths[os.path.basename(path)]
        self.m.patch_rpath = lambda path, rpath: done.__setitem__(os.path.relpath(path, tree), rpath)
        self.m.point_at_own_folder(self.addon(), tree, "/final")
        self.assertEqual(done, {"app/demo": "/final/app:/final/app/lib", "app/lib/x.so": "/final/app/lib/.."})
        done.clear()
        self.m.point_at_own_folder(dict(self.addon(), name="1password"), tree, "/final")
        self.assertEqual(done, {}, "1Password keeps the loader it always had")


class OutputTests(unittest.TestCase):
    """what the commands print: the grammar of ui.py (title, glyph lines, next block, errors) at 64 and at 100 columns"""
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.m = load(os.path.join(self.tmp, "state"), SHIPPED)
        self.m.SOURCES["github"] = (lambda src: "1.2.0", lambda src, v: (zip_of({"netbird": b"#!/bin/sh\necho \"$@\" > " + os.path.join(self.tmp, "ran").encode() + b"\n"}), "zip",
                                    "SHA-256 from the release's checksum file (same GitHub release; no signature published)", "checksum"))
        self.m.SOURCES["manifest"] = (lambda src: "2.8.2", lambda src, v: (b"#!/bin/sh\n", "raw", "SHA-256 from the vendor's own manifest", "checksum"))
        self.m.SOURCES["github-digest"] = (lambda src: "2.8.2", lambda src, v: (zip_of({"bw": b"#!/bin/sh\n"}), "zip", "SHA-256 recorded by GitHub", "checksum"))
        self.m.SOURCES["rpm-repo"] = (lambda src: "1.0", lambda src, v: (b"", "rpm", "never used", "signed"))

    def install(self, name, **kw):
        return capture(self.m.cmd_install, Args(name=name, **kw), **{k: v for k, v in kw.items() if k in ("columns", "color")})

    def test_list_is_two_lines_per_addon_at_64_columns_and_one_row_at_100(self):
        self.m.cmd_install(Args(name="netbird"))
        rc, out = capture(self.m.cmd_list, Args(), columns="64")
        self.assertEqual(rc, 0)
        lines = out.splitlines()
        self.assertTrue(lines[0].startswith("quarkos addons") and lines[0].endswith("1 of 8 installed"), lines[0])
        self.assertEqual(lines[1], "")
        self.assertTrue(all(len(x) <= 64 for x in lines), [x for x in lines if len(x) > 64])
        nb = next(i for i, x in enumerate(lines) if " netbird " in x)
        self.assertIn("installed", lines[nb])
        self.assertIn("1.2.0", lines[nb])
        self.assertIn("checksum", lines[nb], "how an installed add-on was checked")
        self.assertEqual(lines[nb + 1].strip(), "NetBird, VPN client", "the description is the muted second line")
        tw = next(i for i, x in enumerate(lines) if " twingate " in x)
        self.assertIn("not installed", lines[tw])
        self.assertIn("quarkos addons info NAME", out, "list points at info")
        rc, out = capture(self.m.cmd_list, Args(), columns="100")
        lines = out.splitlines()
        row = next(x for x in lines if " netbird " in x)
        self.assertIn("NetBird, VPN client", row, "from 100 columns up the description is on the row")
        self.assertTrue(all(len(x) <= 100 for x in lines))
        self.assertEqual(sum(1 for x in lines if x.startswith(" ") and not x.startswith("  ")), 8, "one row per add-on")

    def test_a_vpn_client_is_installed_without_starting_at_boot(self):
        self.install("netbird")
        self.assertIs(self.m.read_state("netbird")["enabled"], False)
        out = os.path.join(self.tmp, "generated")
        os.makedirs(out)
        generator = os.path.join(REPO, "system_files", "usr", "lib", "systemd", "system-generators", "quarkos-addons-generator")
        subprocess.run(["sh", generator, out], env=dict(os.environ, QUARKOS_ADDONS_ROOT=self.m.ROOT), check=True)
        self.assertFalse(os.path.lexists(os.path.join(out, "multi-user.target.wants", "netbird.service")))
        self.assertTrue(os.path.exists(os.path.join(out, "netbird.service")), "the unit is there to be started by hand")

    def test_install_prints_ok_lines_and_a_next_block_with_the_login_verb(self):
        rc, out = self.install("netbird", columns="64")
        self.assertIsNone(rc)
        lines = out.splitlines()
        self.assertTrue(lines[0].startswith("quarkos addons") and lines[0].endswith("install netbird"))
        for word in ("downloaded", "checked", "installed"):
            self.assertTrue(any(x.startswith("\u2713 " + word) for x in lines), word)
        self.assertIn("service netbird.service is set up, and does not start at boot", " ".join(out.split()), "no systemctl here: the installer's chroot")
        self.m.NO_SYSTEMCTL = False
        self.m.sysctl = lambda *args, check=False: 0
        self.m.cmd_remove(Args(name="netbird"))
        rc, out = self.install("netbird")
        self.assertIn("service netbird.service started", out)
        self.assertEqual(lines[lines.index("next") + 1].split("    ")[0].strip(), "quarkos addons login netbird")
        self.assertNotIn("run0", out)
        self.assertTrue(all(len(x) <= 64 for x in lines), [x for x in lines if len(x) > 64])

    def test_install_of_a_password_manager_keeps_the_vendor_login_in_the_next_block(self):
        rc, out = self.install("bitwarden-cli", extension=True)
        self.assertIn("Brave", out)
        self.assertEqual(out.splitlines()[out.splitlines().index("next") + 1].split()[:2], ["bw", "login"])
        self.assertNotIn("run0", out)

    def test_an_unknown_addon_is_an_error_with_the_fix_on_stderr(self):
        rc, out = capture(self.m.cmd_install, Args(name="nope"))
        self.assertEqual(rc, 1)
        self.assertIn("no add-on named 'nope'", out)
        self.assertIn("fix   quarkos addons list", out)

    def test_status_has_one_glyph_line_per_installed_addon_with_the_words_of_the_bar(self):
        self.m.cmd_install(Args(name="netbird"))
        self.m.cmd_install(Args(name="bitwarden-cli"))
        self.m.probe = lambda r, st: ("attention", "needs login")
        rc, out = capture(self.m.cmd_status, Args(), columns="64")
        lines = out.splitlines()
        self.assertTrue(lines[0].endswith("2 installed"))
        nb = next(x for x in lines if x.startswith("! netbird"))
        self.assertIn(self.m.STATE_WORDS["attention"], nb)
        self.assertTrue(any(x.startswith("\u2713 bitwarden-cli") for x in lines))
        self.assertIn("quarkos addons login netbird", out)
        self.assertTrue(all(len(x) <= 64 for x in lines))
        for state, glyph in (("connected", "\u2713"), ("stopped", "\u2717"), ("disconnected", "\u00b7"), ("attention", "!")):
            self.m.probe = lambda r, st, s=state: (s, s)
            rc, out = capture(self.m.cmd_status, Args(), columns="100")
            row = next(x for x in out.splitlines() if " netbird" in x)
            self.assertTrue(row.startswith(glyph + " netbird"), (state, row))
            self.assertIn(self.m.STATE_WORDS[state], row)

    def test_status_json_bar_and_waybar_are_machine_output_and_unchanged(self):
        self.m.cmd_install(Args(name="netbird"))
        self.m.probe = lambda r, st: ("attention", "needs login (quarkos addons login netbird)")
        rc, out = capture(self.m.cmd_status, Args(json=True))
        rows = json.loads(out)
        self.assertEqual(list(rows[0]), ["name", "title", "short", "state", "detail", "version", "auto", "update", "update_error", "bar", "checked", "level", "extension", "up", "login", "boot", "lookups"])
        self.assertEqual(rows[0]["login"], "netbird up", "the TUI shows this vendor command")
        rc, out = capture(self.m.cmd_status, Args(bar=True))
        bar = json.loads(out)
        self.assertEqual(bar["class"], ["attention"])
        self.assertEqual(bar["tooltip"], "NetBird  needs a login")
        rc, out = capture(self.m.cmd_status, Args(waybar=1))
        self.assertEqual(json.loads(out)["text"], "NB")
        self.assertIn("quarkos addons login netbird", json.loads(out)["tooltip"])
        self.assertNotIn("run0", json.dumps(rows) + out)

    def test_probe_texts_name_the_login_verb_not_run0(self):
        with open(SCRIPT) as fh:
            self.assertNotIn("run0 ", "".join(l for l in fh if "probe" not in l and "ui.need_root" not in l and not l.lstrip().startswith("#") and "--background" not in l).replace("run0 opens", ""))

    def test_info_says_what_it_is_where_it_comes_from_how_it_is_checked_and_the_next_step(self):
        rc, out = capture(self.m.cmd_info, Args(name="tailscale"), columns="64")
        for label in ("what", "source", "checked", "state", "files", "add-on"):
            self.assertTrue(any(x.startswith(" " + label + " ") for x in out.splitlines()), label)
        self.assertIn("signed", out)
        self.assertIn("2596A99EAAB33821893C0A79458CA832957F5868"[-16:], out)
        self.assertIn("not installed", out)
        self.assertIn("quarkos addons install tailscale", out)
        # the path of the add-on cannot wrap, and in the repository it is longer than on a machine
        self.assertTrue(all(len(x) <= 64 for x in out.splitlines() if not x.startswith(" add-on ")))
        self.m.cmd_install(Args(name="bitwarden-cli"))
        rc, out = capture(self.m.cmd_info, Args(name="bitwarden-cli"))
        self.assertIn("installed, version 2.8.2", out)
        self.assertIn("Bitwarden extension available, off", out)
        self.assertIn("bw login", out)
        rc, out = capture(self.m.cmd_info, Args(name="nope"))
        self.assertEqual(rc, 1)

    def test_help_is_short_and_lists_every_verb(self):
        argv = sys.argv
        try:
            for flag in ("--help", "-h", "help"):
                sys.argv = ["addons", flag]
                rc, out = capture(self.m.main, columns="64")
                self.assertEqual(rc, 0)
                lines = out.splitlines()
                self.assertTrue(lines[0].startswith("quarkos addons"))
                self.assertIn("usage  quarkos addons VERB", out)
                for verb in ("list", "info", "install", "login", "status", "verify", "update", "auto", "extension", "remove", "connect", "disconnect", "sync"):
                    self.assertTrue(any(x.startswith("  " + verb) for x in lines), verb)
                self.assertIn("examples", out)
                self.assertLess(len(lines), 40)
                self.assertTrue(all(len(x) <= 64 for x in lines))
            sys.argv = ["addons", "frobnicate"]
            rc, out = capture(self.m.main)
            self.assertEqual(rc, 2)
            self.assertIn("quarkos addons --help", out)
        finally:
            sys.argv = argv

    def test_colour_is_there_when_forced_and_not_otherwise(self):
        rc, out = capture(self.m.cmd_list, Args(), color="1")
        self.assertIn("\033[", out)
        rc, out = capture(self.m.cmd_list, Args())
        self.assertNotIn("\033[", out)

    def test_the_shipped_addons_point_at_the_login_verb_or_the_vendor_command_of_the_user(self):
        import tomllib
        want = {"netbird": "quarkos addons login netbird", "tailscale": "quarkos addons login tailscale", "twingate": "quarkos addons login twingate",
                "1password": "1password ", "1password-cli": "op account add", "bitwarden-cli": "bw login", "proton-pass-cli": "pass-cli login"}
        for n, cmd in want.items():
            r = shipped(n)
            self.assertTrue(r["after_install"].startswith(cmd), n)
            self.assertNotIn("run0", r["after_install"])


class LoginTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        addons = os.path.join(self.tmp, "addons")
        os.makedirs(addons)
        for n, extra in (("vpn", '[commands]\nup = ["vpn", "on"]\ndown = ["vpn", "off"]\nlogin = "vpn up --login"\n'), ("pw", "")):
            with open(os.path.join(addons, n + ".toml"), "w") as fh:
                fh.write(f'name = "{n}"\ntitle = "{n.upper()}"\nafter_install = "{n} login"\n[source]\ntype = "fake"\n[files]\n"demo" = "bin/{n}"\n[links]\n{n} = "bin/{n}"\n{extra}')
        self.m = load(os.path.join(self.tmp, "state"), addons)
        script = b"#!/bin/sh\necho \"$@\" > " + os.path.join(self.tmp, "ran").encode() + b"\nexit ${FAIL:-0}\n"
        self.m.SOURCES["fake"] = (lambda src: "1.0.0", lambda src, v: (zip_of({"demo": script}), "zip", "a test source", "checksum"))

    def test_login_runs_the_login_command_of_the_addon_with_its_program(self):
        self.m.cmd_install(Args(name="vpn"))
        rc, out = capture(self.m.cmd_login, Args(name="vpn"))
        self.assertEqual(rc, 0)
        self.assertEqual(open(os.path.join(self.tmp, "ran")).read().strip(), "up --login")
        self.assertIn("login", out.splitlines()[0])
        self.assertIn("\u2713 login", out)
        self.assertIn("quarkos addons status", out)

    def test_login_starts_the_session_service_of_the_addon_first(self):
        path = os.path.join(self.tmp, "addons", "vpn.toml")
        with open(path) as fh:
            text = fh.read()
        with open(path, "w") as fh:
            fh.write('session_unit = "vpn-notify.service"\n' + text)
        self.m.cmd_install(Args(name="vpn"))
        calls = []
        self.m.sysctl = lambda *args, check=False: calls.append(args) or 1
        with mock.patch.object(self.m.os, "geteuid", return_value=1000):
            rc, out = capture(self.m.cmd_login, Args(name="vpn"))
        self.assertEqual(rc, 0, "a service that does not start does not stop the login")
        # its unit comes from the add-on, so the session loads it before it starts it
        self.assertEqual(calls, [("--user", "daemon-reload"), ("--user", "start", "vpn-notify.service")])
        self.assertIn("vpn-notify.service did not start", out)

    def test_a_failing_login_is_a_failure_and_keeps_the_exit_status(self):
        self.m.cmd_install(Args(name="vpn"))
        os.environ["FAIL"] = "3"
        self.addCleanup(os.environ.pop, "FAIL", None)
        rc, out = capture(self.m.cmd_login, Args(name="vpn"))
        self.assertEqual(rc, 3)
        self.assertIn("\u2717 login", out)

    def test_login_of_a_addon_that_is_not_installed_or_has_no_login_is_refused(self):
        rc, out = capture(self.m.cmd_login, Args(name="vpn"))
        self.assertEqual(rc, 1)
        self.assertIn("fix   quarkos addons install vpn", out)
        self.m.cmd_install(Args(name="pw"))
        rc, out = capture(self.m.cmd_login, Args(name="pw"))
        self.assertEqual(rc, 1)
        self.assertIn("fix   pw login", out, "a password manager logs in as you: the vendor command is the fix")
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "ran")))

    def test_the_shipped_vpn_logins_are_the_vendor_commands_the_tui_also_shows(self):
        import tomllib
        for n, cmd in (("netbird", "netbird up"), ("tailscale", "tailscale up"), ("twingate", "twingate setup")):
            self.assertEqual(shipped(n)["commands"]["login"], cmd, n)


class ElevationTests(unittest.TestCase):
    """a verb that changes the system starts itself again as root, after the arguments were checked; reading verbs never do"""
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.m = load(os.path.join(self.tmp, "state"), SHIPPED)
        self.m.TESTING = False  # as in a real run
        self.calls = []

        class Elevated(Exception):
            pass

        def fake_exec(file, argv):
            self.calls.append((file, argv))
            raise Elevated()

        self.Elevated = Elevated
        patches = (mock.patch("os.execvp", fake_exec), mock.patch("os.geteuid", lambda: 1000))
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.argv = sys.argv
        sys.argv = ["/usr/libexec/quarkos/cmd/addons", "install", "netbird"]
        self.addCleanup(setattr, sys, "argv", self.argv)

    def test_install_execs_run0_with_the_unit_name_and_the_same_arguments(self):
        with self.assertRaises(self.Elevated):
            capture(self.m.cmd_install, Args(name="netbird"))
        file, argv = self.calls[0]
        self.assertEqual(file, "run0")
        self.assertEqual(argv[0], "run0")
        self.assertRegex(argv[1], r"^--unit=quarkos-run-addons-[0-9a-f]{8}$")
        self.assertEqual(argv[2], "--background=")
        self.assertEqual(argv[3:], [os.path.realpath("/usr/libexec/quarkos/cmd/addons"), "install", "netbird"])

    def test_it_says_why_in_one_line(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(self.Elevated):
            self.m.cmd_install(Args(name="netbird"))
        self.assertEqual(out.getvalue().strip(), "this changes the system: it asks for the administrator password")

    def test_a_typo_does_not_cost_a_password(self):
        rc, out = capture(self.m.cmd_install, Args(name="netbrid"))
        self.assertEqual(rc, 1)
        self.assertEqual(self.calls, [])
        for fn, a in ((self.m.cmd_remove, Args(name="netbird")), (self.m.cmd_auto, Args(name="netbird")), (self.m.cmd_login, Args(name="netbird")),
                      (self.m.cmd_connect, Args(name="netbird", direction="up"))):
            capture(fn, a)
        self.assertEqual(self.calls, [], "nothing installed: every one of these refused before it asked")

    def test_the_verbs_that_change_things_all_elevate(self):
        for n in ("netbird",):
            with open(os.path.join(self.tmp, "x"), "w"):
                pass
        os.makedirs(self.m.ROOT, exist_ok=True)
        self.m.installed_names = lambda: ["netbird"]
        self.m.read_state = lambda name: {"version": "1", "versions": []}
        for fn, a in ((self.m.cmd_sync, Args()), (self.m.cmd_update, Args()), (self.m.cmd_auto, Args(name="netbird")), (self.m.cmd_remove, Args(name="netbird")),
                      (self.m.cmd_extension, Args(name="1password-cli")),
                      (self.m.cmd_connect, Args(name="netbird", direction="up")), (self.m.cmd_connect, Args(name="netbird", direction="down")),
                      (self.m.cmd_login, Args(name="netbird"))):
            self.calls.clear()
            with self.assertRaises(self.Elevated, msg=fn.__name__), contextlib.redirect_stdout(io.StringIO()):
                fn(a)
            self.assertRegex(self.calls[0][1][1], r"^--unit=quarkos-run-addons-[0-9a-f]{8}$", fn.__name__)

    def test_the_reading_verbs_never_ask(self):
        self.m.installed_names = lambda: []
        for fn, a in ((self.m.cmd_list, Args()), (self.m.cmd_status, Args()), (self.m.cmd_status, Args(json=True)), (self.m.cmd_verify, Args()),
                      (self.m.cmd_info, Args(name="netbird")), (self.m.cmd_update, Args(check=True))):
            capture(fn, a)
        self.assertEqual(self.calls, [])

    def test_root_does_not_start_itself_again(self):
        with mock.patch("os.geteuid", lambda: 0):
            self.m.need_root()
        self.assertEqual(self.calls, [])


class GithubTokenTests(unittest.TestCase):
    """GITHUB_TOKEN lifts the rate limit of the GitHub API, and goes nowhere else"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.m = load(os.path.join(self.tmp, "state"), self.tmp)

    def request_for(self, url, token):
        seen = []

        def urlopen(req, timeout=0):
            seen.append(req)
            return mock.MagicMock(__enter__=lambda s: mock.MagicMock(read=lambda *a: b"{}"), __exit__=lambda *a: False)

        env = {"GITHUB_TOKEN": token} if token else {}
        with mock.patch.dict(os.environ, env), mock.patch("urllib.request.urlopen", urlopen):
            if not token:
                os.environ.pop("GITHUB_TOKEN", None)
            self.m.fetch(url)
        return seen[0]

    def test_the_api_gets_the_token_and_a_redirect_does_not_carry_it(self):
        req = self.request_for("https://api.github.com/repos/o/r/releases", "tok")
        self.assertEqual(req.unredirected_hdrs.get("Authorization"), "Bearer tok")
        self.assertNotIn("Authorization", req.headers)

    def test_another_host_never_gets_it(self):
        for url in ("https://github.com/o/r/releases/download/v1/x.zip", "https://api.github.com.evil.test/x",
                    "https://example.org/https://api.github.com/"):
            req = self.request_for(url, "tok")
            self.assertEqual((req.unredirected_hdrs, req.headers.get("Authorization")), ({}, None), url)

    def test_without_a_token_nothing_is_sent(self):
        req = self.request_for("https://api.github.com/repos/o/r/releases", "")
        self.assertEqual(req.unredirected_hdrs, {})


class DownloadTests(unittest.TestCase):
    """what fetch does with a redirect to http, a huge answer, a missing page and a busy server"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.m = load(os.path.join(self.tmp, "state"), self.tmp)
        self.calls = []

    def urlopen_raising(self, exc):
        def urlopen(req, timeout=0):
            self.calls.append(req.full_url)
            raise exc
        return urlopen

    def http_error(self, code):
        import urllib.error
        return urllib.error.HTTPError("https://x.test/f", code, "x", {}, None)

    def test_a_page_that_is_not_there_is_asked_once(self):
        with mock.patch("urllib.request.urlopen", self.urlopen_raising(self.http_error(404))), mock.patch("time.sleep") as sleep:
            with self.assertRaises(RuntimeError):
                self.m.fetch("https://x.test/f")
        self.assertEqual(len(self.calls), 1)
        sleep.assert_not_called()

    def test_a_server_that_is_broken_or_busy_is_asked_again(self):
        for code in (500, 503, 429):
            self.calls.clear()
            with mock.patch("urllib.request.urlopen", self.urlopen_raising(self.http_error(code))), mock.patch("time.sleep"):
                with self.assertRaises(RuntimeError):
                    self.m.fetch("https://x.test/f")
            self.assertEqual(len(self.calls), 3, code)

    def test_a_network_error_is_asked_again(self):
        with mock.patch("urllib.request.urlopen", self.urlopen_raising(OSError("reset"))), mock.patch("time.sleep"):
            with self.assertRaises(RuntimeError):
                self.m.fetch("https://x.test/f")
        self.assertEqual(len(self.calls), 3)

    def test_an_address_that_is_not_https_is_refused_before_anything_is_sent(self):
        with mock.patch("urllib.request.urlopen", self.urlopen_raising(OSError("never"))):
            for url in ("http://x.test/f", "file:///etc/passwd", "ftp://x.test/f"):
                with self.assertRaises(RuntimeError):
                    self.m.fetch(url)
        self.assertEqual(self.calls, [])

    def test_a_redirect_to_http_is_refused_and_not_asked_again(self):
        handler = self.m.HttpsOnlyRedirects()
        req = urllib.request.Request("https://x.test/f")
        with self.assertRaises(self.m.Refused):
            handler.redirect_request(req, None, 302, "Found", {}, "http://x.test/g")
        self.assertIsNotNone(handler.redirect_request(req, mock.MagicMock(), 302, "Found", {}, "https://y.test/g"))
        with mock.patch("urllib.request.urlopen", self.urlopen_raising(self.m.Refused("to http"))), mock.patch("time.sleep") as sleep:
            with self.assertRaises(RuntimeError) as ctx:
                self.m.fetch("https://x.test/f")
        self.assertIn("refused", str(ctx.exception))
        self.assertEqual(len(self.calls), 1)
        sleep.assert_not_called()

    def test_an_answer_over_the_cap_is_refused_and_only_the_cap_is_read(self):
        asked = []

        def urlopen(req, timeout=0):
            def read(n=-1):
                asked.append(n)
                return b"x" * (min(n, 16) if n >= 0 else 16)
            return mock.MagicMock(__enter__=lambda s: mock.MagicMock(read=read), __exit__=lambda *a: False)

        self.m.MAX_BYTES = 8
        with mock.patch("urllib.request.urlopen", urlopen):
            with self.assertRaises(RuntimeError) as ctx:
                self.m.fetch("https://x.test/f")
        self.assertIn("bigger than", str(ctx.exception))
        self.assertEqual(asked, [9])


if __name__ == "__main__":
    unittest.main(verbosity=1, buffer=True)
