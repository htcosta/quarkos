#!/usr/bin/python3
"""Tests of ci/policy/tool-pins.py: the pins of the tools that mise.lock holds no checksum for, against
fake installs (an npm tree, a Python virtual environment, a Go module) and fake mise and go
programs, and the check of mise.lock itself. Run: python3 tests/test_tool_pins.py (also run by the
test-scripts stage)."""
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PROGRAM = os.path.join(ROOT, "ci", "policy", "tool-pins.py")

FAKE_MISE = """#!/bin/sh
# mise where TOOL@VERSION: the folder named in $FAKE_WHERE_DIR/<tool with / and : as _>
[ "$1" = where ] || exit 2
name=$(printf '%s' "${2%@*}" | tr '/:' '__')
[ -e "$FAKE_WHERE_DIR/$name" ] || { echo "not installed" >&2; exit 1; }
cat "$FAKE_WHERE_DIR/$name"
"""
FAKE_GO = """#!/bin/sh
case "$1 $2" in
  "mod init") printf 'module pin\\n' > go.mod ;;
  "get "*) cp "$FAKE_GO_SUM" go.sum ;;
  *) exit 2 ;;
esac
"""
NPM_LOCK = """lockfileVersion: '9.0'

packages:

  '@org/tool@1.0.0':
    resolution: {integrity: sha512-AAAA}
    hasBin: true

  '@org/tool_linux_amd64@1.0.0':
    resolution: {integrity: sha512-BBBB}
    os: [linux]

  plain@2.0.0:
    resolution: {integrity: sha512-CCCC}
"""


def read_toml(path):
    with open(path, "rb") as fh:
        return tomllib.load(fh)


def write(path, text, mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)
    if mode:
        os.chmod(path, mode)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.bin = os.path.join(self.tmp, "bin")
        self.where = os.path.join(self.tmp, "where")
        write(os.path.join(self.bin, "mise"), FAKE_MISE, 0o755)
        write(os.path.join(self.bin, "go"), FAKE_GO, 0o755)
        os.makedirs(self.where)
        self.pins = os.path.join(self.tmp, "pins.toml")

    def installed(self, tool, path):
        write(os.path.join(self.where, tool.replace("/", "_").replace(":", "_")), path)

    def run_tool(self, *args, pins=None, **env):
        e = dict(os.environ, PATH=self.bin + ":" + os.environ["PATH"], FAKE_WHERE_DIR=self.where,
                 QUARKOS_TOOL_PINS=pins or self.pins, MISE=os.path.join(self.bin, "mise"), GO=os.path.join(self.bin, "go"),
                 FAKE_GO_SUM=os.path.join(self.tmp, "go.sum"))
        for k in ("GOSUMDB", "GONOSUMDB", "GONOSUMCHECK", "GOINSECURE", "GOPRIVATE", "GONOPROXY", "GOFLAGS"):
            e.pop(k, None)
        e.update(env)
        return subprocess.run([sys.executable, "-I", PROGRAM, *args], capture_output=True, text=True, env=e)

    def pin_from_install(self, tool):
        """what `compute` prints for the install, written as the pins file"""
        r = self.run_tool("compute", tool)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        return r.stdout


class Npm(Base):
    def setUp(self):
        super().setUp()
        self.dir = os.path.join(self.tmp, "xgrep")
        write(os.path.join(self.dir, "aube-lock.yaml"), NPM_LOCK)
        self.installed("npm:@org/tool", self.dir)
        write(self.pins, '[tool."npm:@org/tool"]\nversion = "1.0.0"\nkind = "npm"\n')
        write(self.pins, self.pin_from_install("npm:@org/tool"))

    def test_the_install_matches_its_own_pin(self):
        r = self.run_tool("check", "npm:@org/tool")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("3 digests as pinned", r.stdout)

    def test_the_computed_pin_has_every_package_of_the_lock(self):
        pin = read_toml(self.pins)["tool"]["npm:@org/tool"]
        self.assertEqual(set(pin["digests"]), {"@org/tool@1.0.0", "@org/tool_linux_amd64@1.0.0", "plain@2.0.0"})

    def test_a_changed_integrity_fails_and_names_the_package(self):
        write(os.path.join(self.dir, "aube-lock.yaml"), NPM_LOCK.replace("sha512-BBBB", "sha512-EVIL"))
        r = self.run_tool("check", "npm:@org/tool")
        self.assertEqual(r.returncode, 1)
        self.assertIn("@org/tool_linux_amd64@1.0.0", r.stdout)
        self.assertIn("sha512-EVIL", r.stdout)

    def test_a_new_dependency_fails(self):
        write(os.path.join(self.dir, "aube-lock.yaml"), NPM_LOCK + "\n  extra@3.0.0:\n    resolution: {integrity: sha512-DDDD}\n")
        r = self.run_tool("check", "npm:@org/tool")
        self.assertEqual(r.returncode, 1)
        self.assertIn("extra@3.0.0 is installed and the pin does not know it", r.stdout)

    def test_a_missing_package_fails(self):
        write(os.path.join(self.dir, "aube-lock.yaml"), NPM_LOCK.replace("  plain@2.0.0:\n    resolution: {integrity: sha512-CCCC}\n", ""))
        r = self.run_tool("check", "npm:@org/tool")
        self.assertEqual(r.returncode, 1)
        self.assertIn("plain@2.0.0 is in the pin and is not installed", r.stdout)

    def test_a_tool_that_is_not_installed_fails(self):
        os.remove(os.path.join(self.where, "npm_@org_tool"))
        r = self.run_tool("check", "npm:@org/tool")
        self.assertEqual(r.returncode, 1)
        self.assertIn("is not installed", r.stdout)

    def test_a_tool_without_a_pin_fails(self):
        r = self.run_tool("check", "npm:@org/other")
        self.assertEqual(r.returncode, 1)
        self.assertIn("no pin", r.stdout)

    def test_a_lock_file_that_lists_nothing_fails(self):
        write(os.path.join(self.dir, "aube-lock.yaml"), "lockfileVersion: '9.0'\n")
        self.assertEqual(self.run_tool("check", "npm:@org/tool").returncode, 1)


RECORD = """foo/__init__.py,sha256=AAA,10
foo/core.py,sha256=BBB,20
foo-1.0.dist-info/METADATA,sha256=CCC,30
foo-1.0.dist-info/RECORD,,
foo/__pycache__/core.cpython-314.pyc,,
../../../bin/foo,sha256=PATHDEPENDENT,40
foo-1.0.dist-info/INSTALLER,sha256=PIP,4
foo-1.0.dist-info/REQUESTED,sha256=E3B0,0
"""


class Pip(Base):
    def setUp(self):
        super().setUp()
        self.dir = os.path.join(self.tmp, "yamllint")
        self.record = os.path.join(self.dir, "venvs", "yamllint", "lib", "python3.14", "site-packages", "foo-1.0.dist-info", "RECORD")
        write(self.record, RECORD)
        self.installed("yamllint", self.dir)
        write(self.pins, '[tool.yamllint]\nversion = "1.0.0"\nkind = "pip"\n')
        write(self.pins, self.pin_from_install("yamllint"))

    def test_the_install_matches_its_own_pin(self):
        r = self.run_tool("check", "yamllint")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_a_changed_file_hash_fails(self):
        write(self.record, RECORD.replace("sha256=BBB", "sha256=EVIL"))
        r = self.run_tool("check", "yamllint")
        self.assertEqual(r.returncode, 1)
        self.assertIn("foo-1.0", r.stdout)

    def test_the_path_of_the_environment_the_bytecode_and_the_installer_do_not_count(self):
        write(self.record, RECORD.replace("PATHDEPENDENT", "OTHER").replace("core.cpython-314.pyc", "core.cpython-315.pyc").replace("sha256=PIP", "sha256=UV"))
        self.assertEqual(self.run_tool("check", "yamllint").returncode, 0)

    def test_a_new_distribution_fails(self):
        other = os.path.join(os.path.dirname(os.path.dirname(self.record)), "evil-9.0.dist-info", "RECORD")
        write(other, "evil/__init__.py,sha256=ZZZ,1\n")
        r = self.run_tool("check", "yamllint")
        self.assertEqual(r.returncode, 1)
        self.assertIn("evil-9.0 is installed and the pin does not know it", r.stdout)

    def test_an_environment_with_nothing_in_it_fails(self):
        os.remove(self.record)
        self.assertEqual(self.run_tool("check", "yamllint").returncode, 1)


GO_SUM = """golang.org/x/mod v0.44.0 h1:aaa=
golang.org/x/mod v0.44.0/go.mod h1:bbb=
golang.org/x/vuln v1.11.0 h1:ccc=
golang.org/x/vuln v1.11.0/go.mod h1:ddd=
"""


class GoSum(Base):
    TOOL = "go:golang.org/x/vuln/cmd/govulncheck"

    def setUp(self):
        super().setUp()
        write(os.path.join(self.tmp, "go.sum"), GO_SUM)
        write(self.pins, f'[tool."{self.TOOL}"]\nversion = "1.11.0"\nkind = "gosum"\n')
        write(self.pins, self.pin_from_install(self.TOOL))

    def test_the_tree_matches_its_own_pin(self):
        r = self.run_tool("check", self.TOOL)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        pin = read_toml(self.pins)["tool"][self.TOOL]
        self.assertEqual(pin["digests"]["modules"], "2")

    def test_a_changed_hash_fails(self):
        write(os.path.join(self.tmp, "go.sum"), GO_SUM.replace("h1:ccc=", "h1:evil="))
        self.assertEqual(self.run_tool("check", self.TOOL).returncode, 1)

    def test_a_module_more_in_the_tree_fails(self):
        write(os.path.join(self.tmp, "go.sum"), GO_SUM + "evil.example/x v1.0.0 h1:eee=\n")
        r = self.run_tool("check", self.TOOL)
        self.assertEqual(r.returncode, 1)
        self.assertIn("modules", r.stdout)

    def test_the_order_of_the_lines_does_not_matter(self):
        write(os.path.join(self.tmp, "go.sum"), "".join(reversed(GO_SUM.splitlines(True))))
        self.assertEqual(self.run_tool("check", self.TOOL).returncode, 0)

    def test_a_bypassed_checksum_database_is_refused(self):
        for var in ("GOSUMDB", "GONOSUMDB", "GOINSECURE", "GOFLAGS", "GOPRIVATE"):
            r = self.run_tool("check", self.TOOL, **{var: "off" if var == "GOSUMDB" else "-insecure"})
            self.assertEqual(r.returncode, 1, var)
            self.assertIn("must not be bypassed", r.stdout, var)


class Lock(Base):
    MISE_TOML = '[tools]\nplain = "1.0.0"\n"npm:@org/tool" = "2.0.0"\n"github:o/r" = "3.0.0"\n'

    def lock_text(self, plain_sum=True, pin_version="2.0.0"):
        return (
            '[[tools.plain]]\nversion = "1.0.0"\nbackend = "aqua:o/plain"\n\n'
            + ('[tools.plain."platforms.linux-x64"]\nchecksum = "sha256:' + "a" * 64 + '"\nurl = "x"\n\n' if plain_sum else "")
            + '[[tools."npm:@org/tool"]]\nversion = "2.0.0"\nbackend = "npm:@org/tool"\n\n'
            + '[[tools."github:o/r"]]\nversion = "3.0.0"\nbackend = "github:o/r"\n\n'
            + '[tools."github:o/r"."platforms.linux-x64"]\nchecksum = "sha256:' + "b" * 64 + '"\nurl = "x"\n'
        )

    def run_lock(self, lock_text, pins_text, mise_toml=None):
        write(os.path.join(self.tmp, "mise.toml"), mise_toml or self.MISE_TOML)
        write(os.path.join(self.tmp, "mise.lock"), lock_text)
        write(self.pins, pins_text)
        return self.run_tool("lock", QUARKOS_MISE_TOML=os.path.join(self.tmp, "mise.toml"), QUARKOS_MISE_LOCK=os.path.join(self.tmp, "mise.lock"))

    PIN = '[tool."npm:@org/tool"]\nversion = "2.0.0"\nkind = "npm"\n'

    def test_checksums_and_one_pin_pass(self):
        r = self.run_lock(self.lock_text(), self.PIN)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("held to its npm pin", r.stdout)

    def test_a_tool_with_no_checksum_and_no_pin_fails_and_is_named(self):
        r = self.run_lock(self.lock_text(plain_sum=False), self.PIN)
        self.assertEqual(r.returncode, 1)
        self.assertIn("plain 1.0.0", r.stdout)

    def test_a_pin_of_another_version_fails(self):
        r = self.run_lock(self.lock_text(), self.PIN.replace("2.0.0", "1.9.0"))
        self.assertEqual(r.returncode, 1)
        self.assertIn("its pin says 1.9.0", r.stdout)

    def test_a_pin_for_a_tool_that_is_gone_fails(self):
        r = self.run_lock(self.lock_text(), self.PIN + '[tool.gone]\nversion = "1"\nkind = "pip"\n')
        self.assertEqual(r.returncode, 1)
        self.assertIn("gone: a pin for a tool that mise.toml does not have", r.stdout)

    def test_a_tool_that_is_not_in_the_lock_fails(self):
        r = self.run_lock(self.lock_text().replace('version = "3.0.0"', 'version = "3.0.1"'), self.PIN)
        self.assertEqual(r.returncode, 1)
        self.assertIn("not in mise.lock", r.stdout)

    def test_the_other_layout_of_the_platform_table_counts_too(self):
        # a lock that nests the platform under platforms: the checksum is found there as well
        nested = self.lock_text(plain_sum=False).replace('[[tools.plain]]\nversion = "1.0.0"\nbackend = "aqua:o/plain"\n', '[[tools.plain]]\nversion = "1.0.0"\nbackend = "aqua:o/plain"\n[tools.plain.platforms.linux-x64]\nchecksum = "sha256:' + "c" * 64 + '"\n')
        self.assertIn("platforms.linux-x64", nested)
        self.assertEqual(self.run_lock(nested, self.PIN).returncode, 0)


class RealFiles(unittest.TestCase):
    """the repository's own mise.toml, mise.lock and pins"""

    def test_every_tool_has_a_checksum_or_a_pin(self):
        r = subprocess.run([sys.executable, "-I", PROGRAM, "lock"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_the_three_pins_are_the_three_tools_without_a_checksum(self):
        pins = read_toml(os.path.join(ROOT, "ci", "policy", "tool-pins.toml"))["tool"]
        self.assertEqual(set(pins), {"npm:@mondoohq/xgrep", "yamllint", "go:golang.org/x/vuln/cmd/govulncheck"})
        for name, pin in pins.items():
            self.assertTrue(pin["digests"], name)


if __name__ == "__main__":
    unittest.main()
