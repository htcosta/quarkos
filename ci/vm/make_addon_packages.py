#!/usr/bin/env python3
"""The add-ons packages of the virtual machine test (ci/stages/vmaddons.sh): the add-ons of this
commit with small changes, each under its own serial, as OCI layouts in OUT/<tag>.

  s10   all add-ons, and vmtest-tool, which the image does not have
  u11   the same under a newer serial (pushed without a signature)
  w12   the same under a newer serial (signed with a key the machine does not hold)
  o9    the same under an older serial
  s13   netbird's unit changed (runs as root) and tailscale's title (only shown)
  s14   without vmtest-tool, with vmtest-future, which needs a newer quarkos

    make_addon_packages.py --addons DIR --out OUT
"""
import argparse
import importlib.util
import os
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("addons_package", os.path.join(os.path.dirname(HERE), "addons-package.py"))
addons_package = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(addons_package)

SERIALS = {"s10": 10, "u11": 11, "w12": 12, "o9": 9, "s13": 13, "s14": 14}


def edit(path, old, new):
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if old not in text:
        raise SystemExit(f"{path}: {old!r} is not in it")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text.replace(old, new, 1))


def extra(addons, name, top=""):
    """an add-on that the image does not have: Proton Pass CLI under another name"""
    shutil.copytree(os.path.join(addons, "proton-pass-cli"), os.path.join(addons, name))
    path = os.path.join(addons, name, "addon.toml")
    with open(path, encoding="utf-8") as fh:
        text = fh.read().split("[extension]")[0]
    text = re.sub(r'(?m)^name = .*$', f'name = "{name}"{top}', text, count=1)
    text = re.sub(r'(?m)^title = .*$', f'title = "{name}"', text, count=1)
    text = re.sub(r'(?m)^pass-cli = ', f"{name} = ", text, count=1)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def variant(source, work, tag):
    addons = os.path.join(work, tag)
    shutil.copytree(source, addons, ignore=shutil.ignore_patterns("__pycache__"))
    if tag == "s14":
        extra(addons, "vmtest-future", '\nneeds_quarkos = "99999999.0"')
    else:
        extra(addons, "vmtest-tool")
    if tag in ("s13", "s14"):
        edit(os.path.join(addons, "netbird", "addon.toml"), "Environment=SYSTEMD_UNIT=netbird\n",
             "Environment=SYSTEMD_UNIT=netbird\nEnvironment=VMTEST_MARK=13\n")
        edit(os.path.join(addons, "tailscale", "addon.toml"), 'title = "Tailscale"', 'title = "Tailscale (vmtest)"')
    return addons


def build(source, out):
    with tempfile.TemporaryDirectory() as work:
        for tag, serial in SERIALS.items():
            addons_package.build(variant(source, work, tag), serial, os.path.join(out, tag))


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--addons", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    build(a.addons, a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
