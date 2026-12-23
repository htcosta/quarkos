#!/usr/bin/env python3
"""The pipeline's tools that mise.lock has no checksum for, held to a pin of their own.

mise.lock records a SHA-256 of the file of every tool that is a release binary. Three tools are
not: xgrep (an npm package), yamllint (a Python package) and govulncheck (a Go module built on
the spot). Their versions are exact in mise.toml, but what a package manager fetches for that
version, with its dependencies, was left to the registry of the day. ci/policy/tool-pins.toml
holds what each of them must be, and this program compares the installed tool with it:

  npm    the integrity (SHA-512 of the tarball, as the registry signs it) of every package of the
         install, read from the lock file mise writes beside the packages
  pip    a digest of the RECORD of every distribution of the virtual environment (RECORD holds the
         hash of each installed file, taken from the wheel)
  gosum  a digest of the go.sum that `go get` writes for the tool: the hash of every module of its
         dependency tree, checked against the Go checksum database

  tool-pins.py check [TOOL...]   compare the installed tools (all pins when none is named)
  tool-pins.py compute TOOL      print the pin of what is installed now, to commit after an update
  tool-pins.py lock              every tool of mise.toml has a SHA-256 in mise.lock or a pin here

The pin of a tool is changed on purpose, in the commit that changes its version in mise.toml.
"""
import glob
import hashlib
import os
import re
import subprocess
import sys
import tempfile
import tomllib

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PINS = os.environ.get("QUARKOS_TOOL_PINS", os.path.join(ROOT, "ci", "policy", "tool-pins.toml"))
MISE_TOML = os.environ.get("QUARKOS_MISE_TOML", os.path.join(ROOT, "mise.toml"))
MISE_LOCK = os.environ.get("QUARKOS_MISE_LOCK", os.path.join(ROOT, "mise.lock"))
MISE = os.environ.get("MISE", "mise")
GO = os.environ.get("GO", "go")
# the Go checksum database makes a module's hash trustworthy: none of these may switch it off
GO_UNSAFE = ("GOSUMDB", "GONOSUMDB", "GONOSUMCHECK", "GOINSECURE", "GOPRIVATE", "GONOPROXY", "GOFLAGS")


def die(msg):
    print(f"tool-pins: {msg}", file=sys.stderr)
    sys.exit(1)


def load_pins():
    with open(PINS, "rb") as fh:
        return tomllib.load(fh).get("tool", {})


def mise_where(tool, version):
    r = subprocess.run([MISE, "where", f"{tool}@{version}"], capture_output=True, text=True)
    path = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else ""
    # the folder is what mise prints for a tool that the pins file names: the pipeline's own program
    if r.returncode != 0 or not os.path.isdir(path):  # nosemgrep: python-path-traversal
        raise RuntimeError(f"{tool} {version} is not installed (mise where: {r.stderr.strip()[-200:] or 'no folder'})")
    return path


def digest_of_lines(lines):
    return "sha256:" + hashlib.sha256(("\n".join(sorted(lines)) + "\n").encode()).hexdigest()


# npm: the packages of the install and their integrity, from the lock file beside them
NPM_ENTRY = re.compile(r"^  '?(@?[^'\s@]+(?:/[^'\s@]+)?)@([^':\s]+)'?:\s*\n\s+resolution: \{integrity: (sha512-[^,}\s]+)", re.M)


def installed_npm(path):
    for name in ("aube-lock.yaml", "pnpm-lock.yaml"):
        f = os.path.join(path, name)
        # (the same folder, and a file name of this program's own)
        if os.path.exists(f):  # nosemgrep: python-path-traversal
            with open(f) as fh:  # nosemgrep: python-path-traversal
                found = {f"{n}@{v}": i for n, v, i in NPM_ENTRY.findall(fh.read())}
            if not found:
                raise RuntimeError(f"{f} lists no package with an integrity")
            return found
    raise RuntimeError(f"no lock file of the npm install in {path}")


# pip: the RECORD of every distribution of the virtual environment
def installed_pip(path):
    out = {}
    # pipx keeps the environment in venvs/NAME, uv in NAME; the shared pip of pipx is not the tool's
    for rec in glob.glob(os.path.join(path, "**", "site-packages", "*.dist-info", "RECORD"), recursive=True):
        if "/shared/" in rec:
            continue
        dist = os.path.basename(os.path.dirname(rec))[: -len(".dist-info")]
        lines = []
        with open(rec) as fh:  # nosemgrep: python-path-traversal
            for line in fh:
                parts = line.rstrip("\n").rsplit(",", 2)
                # a file with a hash. Left out: the scripts of bin/ (they hold the path of the
                # environment), the byte-code (made on the machine) and INSTALLER, REQUESTED and
                # direct_url.json (they say who installed it, pip or uv): none of them is the wheel
                if len(parts) == 3 and parts[1].startswith("sha256=") and not parts[0].startswith("../") and "__pycache__" not in parts[0] \
                        and os.path.basename(parts[0]) not in ("INSTALLER", "REQUESTED", "direct_url.json"):
                    lines.append(f"{parts[0]},{parts[1]}")
        if not lines:
            raise RuntimeError(f"{rec} lists no file with a hash")
        out[dist] = digest_of_lines(lines)
    if not out:
        raise RuntimeError(f"no virtual environment with distributions in {path}")
    return out


# gosum: the dependency tree of a Go program, as `go get` records it
def installed_gosum(module_path):
    bad = [k for k in GO_UNSAFE if os.environ.get(k)]
    if bad:
        raise RuntimeError(f"{', '.join(bad)} is set: the checksum database must not be bypassed")
    version = None
    with tempfile.TemporaryDirectory(prefix="tool-pins-") as d:
        env = dict(os.environ, GOFLAGS="", GOTOOLCHAIN=os.environ.get("GOTOOLCHAIN", "local"))
        for cmd in ([GO, "mod", "init", "pin"], [GO, "get", module_path]):
            r = subprocess.run(cmd, cwd=d, capture_output=True, text=True, env=env)
            if r.returncode != 0:
                raise RuntimeError(f"{' '.join(cmd)}: {r.stderr.strip()[-300:]}")
        with open(os.path.join(d, "go.sum")) as fh:
            lines = [l.strip() for l in fh if l.strip()]
    return {"go.sum": digest_of_lines(lines), "modules": str(len({l.split()[0] for l in lines}))}


def installed(tool, pin):
    kind = pin["kind"]
    if kind == "gosum":
        return installed_gosum(f"{tool.split(':', 1)[1]}@v{pin['version']}")
    where = mise_where(tool, pin["version"])
    if kind == "npm":
        return installed_npm(where)
    if kind == "pip":
        return installed_pip(where)
    raise RuntimeError(f"the pin of {tool} has an unknown kind '{kind}'")


def compare(tool, pin, found):
    """the lines that say what differs; none when the tool is what the pin says"""
    want = pin.get("digests", {})
    problems = []
    for key in sorted(set(want) | set(found)):
        if key not in want:
            problems.append(f"{key} is installed and the pin does not know it: {found[key]}")
        elif key not in found:
            problems.append(f"{key} is in the pin and is not installed")
        elif want[key] != found[key]:
            problems.append(f"{key}: the pin says {want[key]}, the installed one is {found[key]}")
    return problems


def cmd_check(names):
    pins = load_pins()
    names = names or sorted(pins)
    failed = 0
    for tool in names:
        pin = pins.get(tool)
        if pin is None:
            print(f"FAIL {tool}: no pin in {os.path.relpath(PINS, ROOT)}")
            failed += 1
            continue
        try:
            found = installed(tool, pin)
        except RuntimeError as e:
            print(f"FAIL {tool}: {e}")
            failed += 1
            continue
        problems = compare(tool, pin, found)
        if problems:
            failed += 1
            print(f"FAIL {tool} {pin['version']} is not what the pin says:")
            for p in problems:
                print(f"  {p}")
            print(f"  after a deliberate update: python3 ci/policy/tool-pins.py compute '{tool}'")
        else:
            print(f"ok   {tool} {pin['version']}: {len(pin.get('digests', {}))} digests as pinned ({pin['kind']})")
    return 1 if failed else 0


def cmd_compute(tool):
    pin = load_pins().get(tool)
    if pin is None:
        die(f"no pin for {tool}: write its [tool.\"{tool}\"] with version and kind first")
    found = installed(tool, pin)
    print(f'[tool."{tool}"]')
    print(f'version = "{pin["version"]}"')
    print(f'kind = "{pin["kind"]}"')
    print(f'[tool."{tool}".digests]')
    for k in sorted(found):
        print(f'"{k}" = "{found[k]}"')
    return 0


def cmd_lock():
    pins = load_pins()
    with open(MISE_TOML, "rb") as fh:
        wanted = tomllib.load(fh).get("tools", {})
    with open(MISE_LOCK, "rb") as fh:
        locked = tomllib.load(fh).get("tools", {})
    failed = 0
    for tool, spec in sorted(wanted.items()):
        version = spec if isinstance(spec, str) else spec.get("version", "")
        entries = locked.get(tool, [])
        entries = entries if isinstance(entries, list) else [entries]
        entry = next((e for e in entries if e.get("version") == version), None)
        if entry is None:
            print(f"FAIL {tool} {version}: not in mise.lock (run mise lock)")
            failed += 1
            continue
        plat = entry.get("platforms.linux-x64") or entry.get("platforms", {}).get("linux-x64") or {}
        if str(plat.get("checksum", "")).startswith("sha256:"):
            continue
        pin = pins.get(tool)
        if pin is None:
            print(f"FAIL {tool} {version}: no SHA-256 for linux-x64 in mise.lock and no pin in tool-pins.toml")
            failed += 1
        elif pin.get("version") != version:
            print(f"FAIL {tool}: mise.toml says {version}, its pin says {pin.get('version')}: update the pin with compute")
            failed += 1
        else:
            print(f"ok   {tool} {version}: no checksum in mise.lock, held to its {pin['kind']} pin")
    for tool in sorted(pins):
        if tool not in wanted:
            print(f"FAIL {tool}: a pin for a tool that mise.toml does not have")
            failed += 1
    if not failed:
        print(f"ok   {len(wanted)} tools of mise.toml: a SHA-256 in mise.lock or a pin")
    return 1 if failed else 0


def main(argv):
    if len(argv) < 2 or argv[1] not in ("check", "compute", "lock"):
        print(__doc__)
        return 2
    if argv[1] == "check":
        return cmd_check(argv[2:])
    if argv[1] == "compute":
        if len(argv) != 3:
            die("compute needs one tool")
        return cmd_compute(argv[2])
    return cmd_lock()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
