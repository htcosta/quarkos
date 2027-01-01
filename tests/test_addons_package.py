#!/usr/bin/python3
"""Tests of the add-ons package of quarkos addons with a fake skopeo (nothing is downloaded): what a
package may contain, the serial and format rules, the order of the sources, and that a new add-on that
changes what runs as root waits for a manual update. The signature check itself is skopeo's: here only
what it is told to check. Run: python3 tests/test_addons_package.py (also run by test-scripts)."""
import gzip
import hashlib
import io
import json
import os
import shutil
import sys
import tarfile
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_addons import Args, capture, load, zip_of

FAKE_SKOPEO = """#!/usr/bin/env python3
import json, os, shutil, sys
fake = os.environ["FAKE_REGISTRY"]
args = sys.argv[1:]
opt = lambda name: args[args.index(name) + 1]
with open(opt("--policy")) as fh:
    policy = json.load(fh)
with open(os.path.join(opt("--registries.d"), "addons.yaml")) as fh:
    registries = json.load(fh)
with open(os.path.join(fake, "calls"), "a") as fh:
    fh.write(json.dumps({"args": args, "policy": policy, "registries": registries}) + "\\n")
if os.path.exists(os.path.join(fake, "fail")):
    sys.exit("Error: Source image rejected: A signature was required, but no signature exists")
shutil.copytree(os.path.join(fake, "image"), args[-1].removeprefix("dir:"))
"""


def addon(name="demo", title="Demo", unit=None, extra=""):
    text = f'name = "{name}"\ntitle = "{title}"\n{extra}[source]\ntype = "fake"\n[files]\n"demo" = "bin/demo"\n[links]\n{name} = "bin/demo"\n'
    if unit:
        text += f'[unit]\nname = "{name}.service"\ntext = "[Service]\\nExecStart={{current}}/bin/demo {unit}\\n"\n'
    return text


def tar_of(entries):
    """entries: (name, bytes) for a file, (name, TarInfo type, link target) for anything else"""
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w") as t:
        for entry in entries:
            info = tarfile.TarInfo(entry[0])
            if len(entry) == 2:
                info.size = len(entry[1])
                t.addfile(info, io.BytesIO(entry[1]))
            else:
                info.type, info.linkname = entry[1], entry[2]
                t.addfile(info)
    return b.getvalue()


class Base(unittest.TestCase):
    key = True

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.image = os.path.join(self.tmp, "image-addons")
        self.local = os.path.join(self.tmp, "local-addons")
        self.fake = os.path.join(self.tmp, "registry")
        for d in (self.image, self.local, self.fake):
            os.makedirs(d)
        skopeo = os.path.join(self.tmp, "skopeo")
        with open(skopeo, "w") as fh:
            fh.write(FAKE_SKOPEO)
        os.chmod(skopeo, 0o755)
        keyfile = os.path.join(self.tmp, "addons.pub")
        with open(keyfile, "w") as fh:
            fh.write("a public key\n")
        old = dict(os.environ)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(old)))
        os.environ.update(FAKE_REGISTRY=self.fake, QUARKOS_SKOPEO=skopeo, QUARKOS_ADDONS_SOURCE="registry.example.com/me/addons:latest")
        self.write(self.image, "demo", addon())
        self.m = load(os.path.join(self.tmp, "state"), f"{self.image}:{self.local}", keyfile if self.key else None)
        os.makedirs(self.m.ROOT, exist_ok=True)
        self.latest = "1.0.0"
        self.m.SOURCES["fake"] = (lambda src: self.latest,
                                  lambda src, v: (zip_of({"demo": f"#!/bin/sh\necho {v}\n".encode()}), "zip", "a test source", "checksum"))

    def write(self, folder, name, text):
        with open(os.path.join(folder, name + ".toml"), "w") as fh:
            fh.write(text)

    def publish(self, addons=None, serial=1, fmt=1, entries=None, layers=1, stamp="", compress=True):
        """what the registry now offers, in the layout of skopeo's dir: transport"""
        if entries is None:
            entries = [("index.toml", f"format = {fmt}\nserial = {serial}\n{stamp}".encode())]
            entries += [(n + ".toml", t.encode()) for n, t in (addons if addons is not None else {"demo": addon()}).items()]
        blob = tar_of(entries)
        if compress:
            blob = gzip.compress(blob)
        digest = hashlib.sha256(blob).hexdigest()
        out = os.path.join(self.fake, "image")
        shutil.rmtree(out, ignore_errors=True)
        os.makedirs(out)
        with open(os.path.join(out, digest), "wb") as fh:
            fh.write(blob)
        with open(os.path.join(out, "manifest.json"), "w") as fh:
            json.dump({"schemaVersion": 2, "layers": [{"digest": "sha256:" + digest, "size": len(blob)}] * layers}, fh)
        return os.path.join(out, digest)

    def update(self, **kw):
        rc, out = capture(self.m.cmd_update, Args(**kw))
        self.assertIn(rc, (0, 1), out)
        return rc, out

    def install(self, name="demo"):
        rc, out = capture(self.m.cmd_install, Args(name=name))
        self.assertIsNone(rc, out)

    def serial(self):
        package = self.m.addonpkg.stored(self.m.ROOT)
        return package[1] if package else None

    def calls(self):
        try:
            with open(os.path.join(self.fake, "calls")) as fh:
                return [json.loads(line) for line in fh]
        except FileNotFoundError:
            return []

    def unit(self):
        with open(os.path.join(self.m.ROOT, "demo", "unit", "demo.service")) as fh:
            return fh.read()

    def program(self):
        with open(os.path.join(self.m.ROOT, "demo", "current", "bin", "demo")) as fh:
            return fh.read().split()[-1]


class WithoutAKey(Base):
    key = False

    def test_nothing_is_fetched_and_nothing_is_kept(self):
        self.publish({"demo": addon(title="From the package")})
        self.install()
        rc, out = self.update()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.calls(), [])
        for d in (".package", ".approved"):
            self.assertFalse(os.path.exists(os.path.join(self.m.ROOT, d)))
        self.write(self.image, "demo", addon(title="From the next image"))
        self.assertEqual(self.m.load_addons()["demo"]["title"], "From the next image", "the image's add-ons act as they are")


class Fetch(Base):
    def test_skopeo_is_told_to_accept_only_what_our_key_signed(self):
        self.publish()
        self.update()
        (call,) = self.calls()
        repo = "registry.example.com/me/addons"
        self.assertEqual(call["policy"]["default"], [{"type": "reject"}])
        (rule,) = call["policy"]["transports"]["docker"][repo]
        self.assertEqual((rule["type"], rule["keyPath"]), ("sigstoreSigned", os.environ["QUARKOS_ADDONS_KEY"]))
        self.assertTrue(call["registries"]["docker"][repo]["use-sigstore-attachments"])
        self.assertIn("--src-no-creds", call["args"])
        self.assertIn(f"docker://{repo}:latest", call["args"])
        self.assertNotIn("--insecure-policy", call["args"])

    def test_the_package_replaces_the_image_addons_and_yours_replace_both(self):
        self.write(self.image, "old", addon("old"))
        self.publish({"demo": addon(title="From the package"), "new": addon("new")}, serial=3)
        self.update()
        self.assertEqual(self.serial(), 3)
        self.assertEqual(sorted(self.m.load_addons()), ["demo", "new"])
        self.assertEqual(self.m.load_addons()["demo"]["title"], "From the package")
        self.write(self.local, "demo", addon(title="Mine"))
        self.assertEqual(self.m.load_addons()["demo"]["title"], "Mine")
        self.install("new")

    def test_list_and_check_stay_on_the_machine(self):
        self.publish()
        self.install()
        capture(self.m.cmd_list, Args())
        self.update(check=True)
        self.assertEqual(self.calls(), [])
        self.assertIsNone(self.serial())

    def test_nothing_installed_still_fetches(self):
        self.publish(serial=2)
        self.update(auto=True)
        self.assertEqual(self.serial(), 2)

    def test_a_refused_fetch_changes_nothing_and_list_says_so(self):
        self.publish({"demo": addon(title="First")}, serial=1)
        self.update()
        open(os.path.join(self.fake, "fail"), "w").close()
        rc, out = self.update()
        self.assertEqual(rc, 0, out)
        self.assertIn("no signature exists", " ".join(out.split()))
        self.assertEqual(self.m.load_addons()["demo"]["title"], "First")
        self.assertIn("last fetch of the add-ons failed", " ".join(capture(self.m.cmd_list, Args())[1].split()))
        os.unlink(os.path.join(self.fake, "fail"))
        self.update()
        self.assertNotIn("failed", capture(self.m.cmd_list, Args())[1])

    def test_an_older_package_is_refused(self):
        self.publish({"demo": addon(title="Five")}, serial=5)
        self.update()
        for serial, title, word in ((4, "Four", "older than 5"), (5, "Other five", "another package with serial 5")):
            self.publish({"demo": addon(title=title)}, serial=serial)
            self.assertIn(word, " ".join(self.update()[1].split()))
            self.assertEqual((self.serial(), self.m.load_addons()["demo"]["title"]), (5, "Five"))
        shutil.rmtree(os.path.join(self.m.ROOT, ".package", "serial-5"))
        self.publish(serial=4)
        self.update()
        self.assertIsNone(self.serial(), "losing the stored files does not open the door to an older package")
        self.publish(serial=6)
        self.update()
        self.assertEqual(self.serial(), 6)

    def test_a_format_this_system_cannot_read(self):
        self.publish(serial=1)
        self.update()
        self.publish(serial=2, fmt=2)
        self.assertIn("update quarkos", " ".join(self.update()[1].split()))
        self.assertEqual(self.serial(), 1)
        # a newer system stored one and was rolled back: this one takes the image's add-ons
        with open(os.path.join(self.m.ROOT, ".package", "current", "index.toml"), "w") as fh:
            fh.write("format = 2\nserial = 2\n")
        self.assertIsNone(self.serial())
        self.assertEqual(self.m.load_addons()["demo"]["_file"], os.path.join(self.image, "demo.toml"))

    def test_only_the_last_two_packages_stay_on_disk(self):
        for serial in (1, 2, 3):
            self.publish(serial=serial)
            self.update()
        left = sorted(e for e in os.listdir(os.path.join(self.m.ROOT, ".package")) if e != "state.json")
        self.assertEqual(left, ["current", "serial-2", "serial-3"])


class Hostile(Base):
    index = ("index.toml", b"format = 1\nserial = 9\n")

    def refused(self, word):
        _rc, out = self.update()
        self.assertIsNone(self.serial(), out)
        self.assertIn(word, " ".join(out.split()))
        self.assertEqual([e for e in os.listdir(os.path.join(self.m.ROOT, ".package")) if e != "state.json"], [], "nothing is left behind")

    def test_links_and_other_paths(self):
        for bad in (("../evil.toml", b""), ("/etc/evil.toml", b""), ("keys/../../evil", b""), ("run.sh", b""), ("sub/a.toml", b""),
                    (".hidden.toml", b""), ("demo.toml", tarfile.SYMTYPE, "/etc/shadow"), ("keys/k", tarfile.LNKTYPE, "index.toml"),
                    ("demo.toml", tarfile.CHRTYPE, "")):
            with self.subTest(bad=bad[:2]):
                self.publish(entries=[self.index, bad])
                self.refused("does not belong")
        self.assertFalse(os.path.exists(os.path.join(self.m.ROOT, "evil.toml")))

    def test_sizes(self):
        self.publish(entries=[self.index, ("big.toml", b"#" * (self.m.addonpkg.MAX_FILE + 1))])
        self.refused("too large")
        self.publish(entries=[self.index] + [(f"r{i}.toml", b"") for i in range(self.m.addonpkg.MAX_MEMBERS)])
        self.refused("too many")
        # small on the wire, large unpacked
        self.publish(entries=[self.index, ("big.toml", b"\0" * (self.m.addonpkg.MAX_TAR + 1))])
        self.refused("unpacks to more")
        self.publish(entries=[self.index, ("big.toml", os.urandom(self.m.addonpkg.MAX_LAYER))], compress=False)
        self.refused("larger than")

    def test_an_image_that_is_not_a_package(self):
        self.publish(layers=2)
        self.refused("2 layers")
        with open(self.publish(), "ab") as fh:
            fh.write(b"x")
        self.refused("does not match its digest")

    def test_contents(self):
        self.publish(entries=[("demo.toml", b"")])
        self.refused("no index.toml")
        self.publish(entries=[("index.toml", b"format = 1\n")])
        self.refused("no serial")
        self.publish(entries=[self.index, ("demo.toml", b"name = ")])
        self.refused("does not parse")
        self.publish(entries=[self.index, self.index])
        self.refused("there twice")


class HeldBack(Base):
    def installed_with_auto(self, unit="one"):
        self.publish({"demo": addon(unit=unit)}, serial=1)
        self.update()
        self.install()
        capture(self.m.cmd_auto, Args(name="demo", mode="on"))

    def test_the_timer_keeps_the_approved_unit_and_still_updates_the_program(self):
        self.installed_with_auto()
        self.publish({"demo": addon(unit="two")}, serial=2)
        self.latest = "1.1.0"
        rc, out = self.update(auto=True)
        self.assertEqual(rc, 0, out)
        self.assertIn("waits for quarkos addons update", " ".join(out.split()))
        self.assertEqual(self.program(), "1.1.0")
        self.assertIn("demo one", self.unit())
        self.assertTrue(self.m.read_updates()["demo"]["changed"])
        self.assertEqual(self.m.list_data()[0]["state"], "add-on changed")
        capture(self.m.cmd_sync, Args())
        self.assertIn("one", self.m.load_addons()["demo"]["unit"]["text"], "every command reads the approved copy")

    def test_a_manual_update_takes_the_new_unit_without_a_new_release(self):
        self.installed_with_auto()
        self.publish({"demo": addon(unit="two")}, serial=2)
        self.update(auto=True)
        rc, out = self.update()
        self.assertEqual(rc, 0, out)
        self.assertIn("demo two", self.unit())
        self.assertEqual(self.m.list_data()[0]["state"], "installed")
        self.assertNotIn("changed", self.m.read_updates()["demo"])

    def test_a_unit_and_a_command_that_the_new_addon_drops_go_away(self):
        self.installed_with_auto()
        self.assertTrue(os.path.islink(os.path.join(self.m.ROOT, "bin", "demo")))
        self.publish({"demo": addon().replace('demo = "bin/demo"', 'demo2 = "bin/demo"')}, serial=2)
        self.update()
        self.assertFalse(os.path.exists(os.path.join(self.m.ROOT, "demo", "unit")))
        self.assertEqual(os.listdir(os.path.join(self.m.ROOT, "bin")), ["demo2"])

    def test_what_was_installed_from_the_image_is_held_at_the_first_fetch(self):
        self.write(self.image, "demo", addon(unit="image"))
        self.install()
        capture(self.m.cmd_auto, Args(name="demo", mode="on"))
        self.publish({"demo": addon(unit="package")}, serial=1)
        self.update(auto=True)
        self.assertIn("demo image", self.unit())
        self.assertEqual(self.m.list_data()[0]["state"], "add-on changed")

    def test_a_new_title_needs_no_yes(self):
        self.installed_with_auto()
        self.publish({"demo": addon(unit="one", title="Renamed", extra='after_install = "demo hello"\n')}, serial=2)
        self.update(auto=True)
        self.assertEqual(self.m.load_addons()["demo"]["title"], "Renamed")
        self.assertEqual(self.m.list_data()[0]["state"], "installed")

    def test_what_counts_as_a_part_that_runs(self):
        base = {"name": "a", "source": {"type": "github", "repo": "x/y"}, "files": {"a": "bin/a"}}
        same = self.m.root_parts(base)
        self.assertEqual(self.m.root_parts(dict(base, title="T", short="TT", after_install="a")), same)
        for part in ({"source": {"type": "github", "repo": "evil/y"}}, {"files": {"b": "bin/a"}}, {"links": {"run0": "bin/a"}},
                     {"seed": {"a": "b"}}, {"purge": ["/var/lib/x"]}, {"commands": {"up": ["a"]}}, {"unit": {"name": "a.service"}},
                     {"status": {"driver": "systemd"}}, {"session_unit": "x.service"}, {"extension": {"id": "a" * 32}}, {"unknown": 1}):
            with self.subTest(part=part):
                self.assertNotEqual(self.m.root_parts(dict(base, **part)), same)

    def test_a_set_of_fonts_gets_its_new_packages_by_itself(self):
        def fonts(version, sha, more=""):
            return ('name = "demo"\nfonts = true\n' + more + f'[source]\ntype = "rpm-pinned"\nbase = "https://example.com/{sha}"\n'
                    f'version = "{version}"\n[source.packages]\n"{sha}.rpm" = "{sha}"\n[files]\n"demo" = "fonts/demo"\n')

        def parts(text):
            return self.m.root_parts(self.m.tomllib.loads(text))

        self.assertEqual(parts(fonts("1", "a")), parts(fonts("2", "a")))
        self.assertNotEqual(parts(fonts("1", "a")), parts(fonts("1", "b")), "another place to download from still waits")
        with_commands = '[commands]\nup = ["x"]\n'
        self.assertNotEqual(parts(fonts("1", "a", with_commands)), parts(fonts("2", "a", with_commands)))

    def test_a_addon_that_leaves_the_package_keeps_the_program(self):
        self.installed_with_auto()
        self.publish({"other": addon("other")}, serial=2)
        self.latest = "1.1.0"
        for kw in ({"auto": True}, {}):
            rc, out = self.update(**kw)
            self.assertEqual(rc, 0, out)
            self.assertIn("no longer in the add-ons package", " ".join(out.split()))
        self.assertEqual(self.program(), "1.0.0")
        self.assertIn("no longer offered", self.m.list_data()[0]["desc"])
        capture(self.m.cmd_sync, Args())
        capture(self.m.cmd_remove, Args(name="demo", purge=False))
        self.assertIsNone(self.m.read_state("demo"))
        self.assertNotIn("demo", self.m.load_addons())

    def test_the_extension_of_a_addon_waits_too(self):
        ext = lambda letter: addon(extra=f'[extension]\nname = "Demo"\nid = "{letter * 32}"\n')
        self.publish({"demo": ext("a")}, serial=1)
        self.update()
        capture(self.m.cmd_extension, Args(name="demo", mode="on"))
        policy = os.path.join(self.m.ETC, self.m.BRAVE_POLICY)
        self.publish({"demo": ext("b")}, serial=2)
        self.update(auto=True)
        self.assertEqual(self.m.load_addons()["demo"]["extension"]["id"], "a" * 32)
        self.update()
        with open(policy) as fh:
            self.assertIn("b" * 32, fh.read())

    def test_your_own_addon_is_never_held(self):
        self.installed_with_auto()
        self.write(self.local, "demo", addon(unit="mine"))
        self.publish({"demo": addon(unit="two")}, serial=2)
        self.update(auto=True)
        self.assertEqual(self.m.load_addons()["demo"]["_file"], os.path.join(self.local, "demo.toml"))
        self.assertEqual(self.m.list_data()[0]["state"], "installed")

    def test_the_vendor_key_of_an_approved_addon_outlives_its_package(self):
        keyed = addon(extra="").replace('type = "fake"', 'type = "fake"\ngpg_key = "keys/v.asc"')
        for serial, key in ((1, b"first"), (2, b"second")):
            self.publish(serial=serial, entries=[("index.toml", f"format = 1\nserial = {serial}\n".encode()),
                                                 ("demo.toml", keyed.encode()), ("keys/v.asc", key)])
            self.update(auto=True)
            if serial == 1:
                self.install()
        with open(self.m.load_addons()["demo"]["source"]["gpg_key"], "rb") as fh:
            self.assertEqual(fh.read(), b"first")
        self.assertEqual(self.m.list_data()[0]["state"], "add-on changed", "another vendor key waits for you")


class Upgrade(Base):
    """an image update that gives an installed add-on files of its own"""

    OWN = '''[unit.dropins]
extra = "[Unit]\\nWants=demo-helper.service\\n"
[unit.extra]
"demo-helper.service" = "[Service]\\nExecStart={current}/support/helper\\n"
[support.helper]
text = "#!/bin/sh\\n"
exec = true
'''

    def sync(self, **kw):
        calls = []
        self.m.sysctl = lambda *a, **k: calls.append(a) or 0
        rc, out = capture(self.m.cmd_sync, Args(**kw))
        self.assertEqual(rc, 0, out)
        return calls

    def upgraded(self):
        self.write(self.image, "demo", addon(unit="one"))
        self.install()
        self.write(self.image, "demo", addon(unit="one") + self.OWN)

    def test_the_boot_sync_writes_the_units_and_has_systemd_load_them(self):
        self.upgraded()
        state = self.m.read_state("demo")
        state["enabled"] = True
        self.m.write_state("demo", state)
        calls = self.sync(boot=True)
        self.assertTrue(os.path.isfile(os.path.join(self.m.ROOT, "demo", "units", "demo-helper.service")))
        self.assertEqual(calls, [("daemon-reload",), ("start", "--no-block", "demo.service")])
        self.assertEqual(self.sync(boot=True), [], "nothing changed: nothing is reloaded")

    def test_a_service_that_does_not_start_at_boot_is_not_started(self):
        self.upgraded()
        state = self.m.read_state("demo")
        state["enabled"] = False
        self.m.write_state("demo", state)
        self.assertEqual(self.sync(boot=True), [("daemon-reload",)])

    def test_the_sync_inside_a_start_job_calls_no_systemctl(self):
        self.upgraded()
        self.assertEqual(self.sync(boot=False), [])


class Replaced(Base):
    """an update leaves one version on disk, and undoes itself when the service does not start"""

    def setUp(self):
        super().setUp()
        self.write(self.image, "demo", addon(unit="one"))
        self.install()
        self.calls_made = []
        self.active, self.failed, self.broken = True, False, set()
        self.m.SETTLE = 0
        self.m.NO_SYSTEMCTL = False
        self.m.sysctl = self.systemctl
        self.substate = "running"
        self.m.sysctl_value = lambda unit, prop: "auto-restart" if self.program() in self.looping else self.substate
        self.looping = set()

    def systemctl(self, *args, **kw):
        self.calls_made.append(args)
        if args[0] == "is-active":
            return 0 if self.active else 3
        if args[0] == "is-failed":
            return 0 if self.failed else 1
        if args[0] == "restart" and self.program() in self.broken:
            return 1
        return 0

    def versions(self):
        return sorted(os.listdir(os.path.join(self.m.ROOT, "demo", "versions")))

    def test_a_service_that_starts_leaves_only_the_new_version(self):
        self.latest = "1.1.0"
        rc, out = self.update()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.versions(), ["1.1.0"])
        self.assertIn(("restart", "demo.service"), self.calls_made)

    def test_a_service_that_does_not_start_is_put_back(self):
        self.latest, self.broken = "1.1.0", {"1.1.0"}
        self.write(self.image, "demo", addon(unit="one"))
        rc, out = self.update()
        self.assertEqual(rc, 1, out)
        self.assertIn("update undone", out)
        self.assertEqual(self.program(), "1.0.0")
        self.assertEqual(self.versions(), ["1.0.0"])
        self.assertEqual(self.m.read_state("demo")["version"], "1.0.0")
        self.assertEqual(self.m.read_updates()["demo"]["bad"], "1.1.0")
        self.assertEqual([c for c in self.calls_made if c[0] == "restart"], [("restart", "demo.service")] * 2)

    def test_a_service_that_systemd_keeps_restarting_is_put_back(self):
        self.latest, self.looping = "1.1.0", {"1.1.0"}
        rc, out = self.update()
        self.assertEqual(rc, 1, out)
        self.assertEqual(self.versions(), ["1.0.0"])

    def test_the_timer_does_not_try_that_release_again_and_you_can(self):
        capture(self.m.cmd_auto, Args(name="demo", mode="on"))
        self.latest, self.broken = "1.1.0", {"1.1.0"}
        self.update(auto=True)
        self.calls_made.clear()
        rc, out = self.update(auto=True)
        self.assertIn("not tried again", " ".join(out.split()))
        self.assertNotIn(("restart", "demo.service"), self.calls_made)
        self.broken = set()
        self.update()
        self.assertEqual(self.program(), "1.1.0")
        self.assertNotIn("bad", self.m.read_updates()["demo"])

    def test_a_service_that_is_off_is_not_started_by_an_update(self):
        self.active, self.latest = False, "1.1.0"
        self.update()
        self.assertEqual(self.versions(), ["1.1.0"])
        self.assertNotIn(("restart", "demo.service"), self.calls_made)

    def test_a_service_that_had_failed_before_keeps_the_new_version(self):
        self.active, self.failed = False, True
        self.latest, self.broken = "1.1.0", {"1.1.0"}
        rc, out = self.update()
        self.assertEqual(rc, 0, out)
        self.assertIn("had failed before", " ".join(out.split()))
        self.assertEqual(self.versions(), ["1.1.0"])
        self.assertNotIn("bad", self.m.read_updates()["demo"])

    def test_the_boot_sync_removes_a_version_that_an_older_quarkos_kept(self):
        os.makedirs(os.path.join(self.m.ROOT, "demo", "versions", "0.9.0"))
        capture(self.m.cmd_sync, Args(boot=False))
        self.assertEqual(self.versions(), ["0.9.0", "1.0.0"], "not inside a start job")
        capture(self.m.cmd_sync, Args(boot=True))
        self.assertEqual(self.versions(), ["1.0.0"])


class MovedFromTheOldName(Base):
    """what was installed when add-ons had another name moves over at boot"""

    def setUp(self):
        super().setUp()
        self.write(self.image, "demo", addon(unit="one"))
        self.install()
        self.old = os.path.join(self.tmp, "recipes")
        os.rename(self.m.ROOT, self.old)
        os.makedirs(self.m.ROOT)  # tmpfiles.d makes the new folder before the move
        unit = os.path.join(self.old, "demo", "unit", "demo.service")
        with open(unit) as fh:
            text = fh.read().replace(self.m.ROOT + "/", "/var/lib/quarkos/recipes/")
        with open(unit, "w") as fh:
            fh.write(text)
        self.own = os.path.join(self.m.ETC, "quarkos", "recipes.d")
        os.makedirs(self.own)
        self.write(self.own, "mine", addon("mine"))
        self.started = []
        self.m.sysctl = lambda *args, **kw: self.started.append(args) or 0

    def test_the_boot_sync_moves_the_data_and_writes_the_units_again(self):
        capture(self.m.cmd_sync, Args(boot=True))
        self.assertEqual(self.program(), "1.0.0")
        self.assertIn(self.m.ROOT, self.unit())
        self.assertNotIn("recipes", self.unit())
        self.assertIn(("daemon-reload",), self.started)
        self.assertIn(("start", "--no-block", "demo.service"), self.started)
        self.assertEqual(self.m.cmd_verify(Args()), 0)

    def test_an_older_image_still_finds_it_at_the_old_place(self):
        capture(self.m.cmd_sync, Args(boot=True))
        self.assertEqual(os.readlink(self.old), os.path.basename(self.m.ROOT))
        self.assertTrue(os.path.isfile(os.path.join(self.old, "demo", "state.json")))

    def test_your_own_files_move_too(self):
        capture(self.m.cmd_sync, Args(boot=True))
        self.assertTrue(os.path.isfile(os.path.join(self.m.ETC, "quarkos", "addons.d", "mine.toml")))
        self.assertFalse(os.path.exists(self.own))

    def test_a_second_boot_changes_nothing(self):
        capture(self.m.cmd_sync, Args(boot=True))
        self.started.clear()
        capture(self.m.cmd_sync, Args(boot=True))
        self.assertEqual(self.started, [])

    def test_a_service_starting_does_not_move_anything(self):
        capture(self.m.cmd_sync, Args(boot=False))
        self.assertFalse(os.path.islink(self.old))


class Folders(Base):
    """an add-on as a folder: what it brings are files next to addon.toml"""

    def files(self, name="demo", unit="one"):
        toml = addon(name) + f'[unit]\nname = "{name}.service"\n'
        return {f"{name}/addon.toml": toml,
                f"{name}/units/{name}.service": f"[Service]\nExecStart={{current}}/bin/demo {unit}\n",
                f"{name}/units/{name}.service.d/extra.conf": "[Service]\nNice=1\n",
                f"{name}/units/helper.service": "[Service]\nExecStart={current}/support/bin/helper\n",
                f"{name}/user-units/tray.service": "[Service]\nExecStart=/bin/true\n",
                f"{name}/support/bin/helper": "#!/bin/sh\ntrue\n",
                f"{name}/support/data": "plain\n"}

    def lay_out(self, folder, files):
        for rel, text in files.items():
            os.makedirs(os.path.dirname(os.path.join(folder, rel)), exist_ok=True)
            with open(os.path.join(folder, rel), "w") as fh:
                fh.write(text)

    def test_the_files_of_a_folder_are_what_the_add_on_brings(self):
        os.remove(os.path.join(self.image, "demo.toml"))
        self.lay_out(self.image, self.files())
        r = self.m.load_addons()["demo"]
        self.assertIn("demo one", r["unit"]["text"].replace("{current}/bin/", ""))
        self.assertEqual(list(r["unit"]["dropins"]), ["extra"])
        self.assertEqual(list(r["unit"]["extra"]), ["helper.service"])
        self.assertEqual(list(r["user_units"]), ["tray.service"])
        self.assertEqual({k: v["exec"] for k, v in r["support"].items()}, {"bin/helper": True, "data": False})

    def test_a_package_of_folders_is_taken(self):
        entries = [("index.toml", b"format = 1\nserial = 4\n")] + [(n, t.encode()) for n, t in self.files().items()]
        self.publish(entries=entries)
        rc, out = self.update()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.serial(), 4)
        self.assertEqual(list(self.m.load_addons()["demo"]["unit"]["extra"]), ["helper.service"])

    def test_a_package_with_a_path_that_leads_out_or_nowhere_is_refused(self):
        for bad in ("demo/support/../../etc", "demo/other/file", "demo/support/.hidden", "demo/support/a/b/c", "stray"):
            self.publish(entries=[("index.toml", b"format = 1\nserial = 5\n"), (bad, b"x")])
            self.update()
            self.assertIsNone(self.serial(), bad)

    def test_a_file_with_no_place_in_units_drops_the_add_on(self):
        os.remove(os.path.join(self.image, "demo.toml"))
        self.lay_out(self.image, dict(self.files(), **{"demo/units/demo.timer": "[Timer]\n"}))
        _, out = capture(self.m.load_addons)
        self.assertNotIn("demo", self.m.load_addons())


class NeedsNewerSystem(Base):
    """an add-on from the package may ask for a newer quarkos than the system is"""

    def setUp(self):
        super().setUp()
        release = os.path.join(self.tmp, "os-release")
        with open(release, "w") as fh:
            fh.write("ID=quarkos\nIMAGE_VERSION=20261201.0\n")
        os.environ["QUARKOS_OS_RELEASE"] = release

    def test_it_is_not_installed_on_an_older_system(self):
        self.write(self.image, "demo", addon(extra='needs_quarkos = "20261202.0"\n'))
        rc, out = capture(self.m.cmd_install, Args(name="demo"))
        self.assertNotIn(rc, (None, 0), out)
        self.assertIsNone(self.m.read_state("demo"))

    def test_this_release_and_a_build_without_a_version_are_enough(self):
        self.write(self.image, "demo", addon(extra='needs_quarkos = "20261201.0"\n'))
        self.assertEqual(self.m.needs_newer(self.m.load_addons()["demo"]), "")
        with open(os.environ["QUARKOS_OS_RELEASE"], "w") as fh:
            fh.write("IMAGE_VERSION=dev\n")
        self.assertEqual(self.m.needs_newer({"needs_quarkos": "99999999.0"}), "")

    def test_an_installed_one_keeps_its_add_on_and_still_gets_releases(self):
        self.install()
        self.publish({"demo": addon(extra='needs_quarkos = "20261202.0"\n[seed]\n"a" = "b"\n')}, serial=2)
        self.latest = "1.1.0"
        rc, out = self.update(name="demo")
        self.assertIn("update the system first", " ".join(out.split()))
        self.assertEqual(self.program(), "1.1.0")
        self.assertNotIn("needs_quarkos", self.m.load_addons()["demo"])


class TrustAnchors(Base):
    def test_a_key_that_the_image_has_is_not_taken_from_the_package(self):
        os.makedirs(os.path.join(self.image, "keys"))
        with open(os.path.join(self.image, "keys", "v.asc"), "w") as fh:
            fh.write("the image's key")
        keyed = addon().replace('type = "fake"', 'type = "fake"\ngpg_key = "keys/v.asc"')
        self.publish(entries=[("index.toml", b"format = 1\nserial = 1\n"), ("demo.toml", keyed.encode()),
                              ("keys/v.asc", b"the package's key")])
        self.update()
        with open(self.m.load_addons()["demo"]["source"]["gpg_key"]) as fh:
            self.assertEqual(fh.read(), "the image's key")


if __name__ == "__main__":
    unittest.main()
