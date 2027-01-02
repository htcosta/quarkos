#!/usr/bin/python3
"""No domain but systemd's may switch into a permissive one: there no rule of the policy is enforced,
so a program that gets in has left every block of quarkos behind. Fedora marks some domains
permissive while their rules are new, and the list changes with the policy, so the image build
writes the module from the policy it ships.

    permissive-deny.py STORE               print the CIL module
    permissive-deny.py STORE --check CIL   fail when CIL misses a permissive domain of the store
"""
import bz2
import glob
import os
import re
import sys

# systemd starts the services and generators that run in these domains
MAY_ENTER = "init_t"
RULE = "(deny quarkos_not_init {} (process (transition dyntransition)))"


def permissive(store):
    """the permissive domains that the modules of a policy store declare"""
    files = glob.glob(os.path.join(store, "modules", "*", "*", "cil"))
    if not files:
        raise SystemExit(f"permissive-deny: no policy modules in {store}")
    found = set()
    for path in files:
        with open(path, "rb") as fh:
            data = fh.read()
        if data.startswith(b"BZh"):
            data = bz2.decompress(data)
        found.update(re.findall(r"\(typepermissive\s+([A-Za-z0-9_]+)\)", data.decode("utf-8", "replace")))
    return sorted(found)


def module(names):
    lines = ["; Written by permissive-deny.py at the image build: the permissive domains of this policy",
             "(typeattribute quarkos_not_init)",
             f"(typeattributeset quarkos_not_init (and (domain) (not ({MAY_ENTER}))))"]
    return "\n".join(lines + [RULE.format(n) for n in names]) + "\n"


def main(argv):
    if len(argv) == 1:
        sys.stdout.write(module(permissive(argv[0])))
        return 0
    if len(argv) == 3 and argv[1] == "--check":
        with open(argv[2]) as fh:
            have = set(fh.read().splitlines())
        missing = [n for n in permissive(argv[0]) if RULE.format(n) not in have]
        if missing:
            print(f"permissive domains that programs can still enter: {', '.join(missing)}", file=sys.stderr)
        return 1 if missing else 0
    raise SystemExit(__doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
