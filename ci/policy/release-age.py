#!/usr/bin/env python3
"""How old a release must be (ci/policy/release-age.toml), and the checks that it is kept.

    release-age.py days [CONSUMER]   the number of days for CONSUMER (the default when it is omitted)
    release-age.py dependabot        .github/dependabot.yml must use the number of days of dependabot
    release-age.py tools             every tool pinned in mise.lock must be at least that old
                                     (needs network: mise asks each project for its release dates)
"""
import datetime
import json
import os
import re
import subprocess
import sys
import tomllib

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
POLICY = os.path.join(ROOT, "ci", "policy", "release-age.toml")
CONSUMERS = ("image-tools", "pipeline-tools", "dependabot")


def policy():
    with open(POLICY, "rb") as fh:
        p = tomllib.load(fh)
    days = [p.get("default_days"), *p.get("overrides", {}).values()]
    if not all(isinstance(d, int) and not isinstance(d, bool) and d >= 0 for d in days):
        sys.exit("release-age: default_days and every override must be a whole number of days")
    unknown = set(p.get("overrides", {})) - set(CONSUMERS)
    if unknown:
        sys.exit("release-age: unknown consumer in [overrides]: " + ", ".join(sorted(unknown)))
    return p


def days(consumer=None):
    p = policy()
    return p.get("overrides", {}).get(consumer, p["default_days"])


def dependabot(path=None):
    """the cooldown of every update block of dependabot.yml, as a list of error lines"""
    path = path or os.path.join(ROOT, ".github", "dependabot.yml")
    with open(path) as fh:
        found = re.findall(r"^\s*default-days:\s*(\d+)\b", fh.read(), re.M)
    want = days("dependabot")
    errors = [f"dependabot.yml: cooldown default-days is {n}, release-age.toml says {want}"
              for n in found if int(n) != want]
    if not found:
        errors.append("dependabot.yml: no cooldown found")
    return errors


def parse_date(text):
    text = re.sub(r"\.\d+Z$", "Z", text)
    return datetime.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)


def release_dates(name):
    """{version: created_at} of a tool, as mise reads it from the project"""
    r = subprocess.run(["mise", "ls-remote", "--json", name], capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or f"mise ls-remote {name} failed")
    return {v["version"]: v.get("created_at") for v in json.loads(r.stdout)}


def tools(lock=None, now=None, dates=release_dates):
    """(errors, notes): a pinned version younger than the minimum is an error unless excepted"""
    with open(lock or os.path.join(ROOT, "mise.lock"), "rb") as fh:
        pinned = tomllib.load(fh).get("tools", {})
    p = policy()
    want = days("pipeline-tools")
    now = now or datetime.datetime.now(datetime.timezone.utc)
    errors, notes = [], []
    for name in sorted(pinned):
        for entry in pinned[name]:
            version = entry["version"]
            key = f"{name}@{version}"
            try:
                created = dates(name).get(version)
            except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as e:
                errors.append(f"{key}: the release date could not be read: {e}")
                continue
            if not created:
                notes.append(f"{key}: the project gives no release date (not checked)")
                continue
            age = (now - parse_date(created)).total_seconds() / 86400
            if age >= want:
                continue
            if key in p.get("exceptions", {}):
                notes.append(f"{key}: {age:.1f} days old, allowed: {p['exceptions'][key]}")
            else:
                errors.append(f"{key}: released {age:.1f} days ago, the minimum is {want}")
    return errors, notes


def main(argv):
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "days" and len(argv) in (2, 3):
        if len(argv) == 3 and argv[2] not in CONSUMERS:
            sys.exit("release-age: consumer must be one of " + ", ".join(CONSUMERS))
        print(days(argv[2] if len(argv) == 3 else None))
        return 0
    if cmd == "dependabot" and len(argv) == 2:
        errors = dependabot()
        print("\n".join(errors) if errors else f"dependabot: every cooldown is {days('dependabot')} days")
        return 1 if errors else 0
    if cmd == "tools" and len(argv) == 2:
        errors, notes = tools()
        print("\n".join(notes + errors))
        if errors:
            print(f"{len(errors)} pinned tool(s) younger than {days('pipeline-tools')} days: wait, or add the "
                  "NAME@VERSION with a reason to [exceptions] in ci/policy/release-age.toml")
        else:
            print(f"every pinned tool is at least {days('pipeline-tools')} days old")
        return 1 if errors else 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
