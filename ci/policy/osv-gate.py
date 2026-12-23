"""The rule of the deps stage on what osv-scanner found in the dependencies (go.mod, the lock file
of the docs site).

    osv-gate.py OSV.JSON

A finding rated 7 or more (High, Critical) FAILS when a fixed version exists: the libraries are ours
to update, so the fix is a pull request that raises the version, and it is the one that has to be
made. A finding rated 7 or more that has no fixed version yet cannot be acted on: it is listed and
does not fail, as in the image scan, which stops on what has a fix. A report that cannot be read
fails, because nothing was checked."""
import json
import sys

LIMIT = 7.0


def severity(group):
    try:
        return float(group.get("max_severity") or 0)
    except ValueError:
        return 0.0


def has_fix(package, group):
    """does any advisory of the group name a fixed version of this very package"""
    ids = set(group.get("ids", []))
    for vuln in package.get("vulnerabilities", []):
        if vuln.get("id") not in ids:
            continue
        for affected in vuln.get("affected", []):
            if affected.get("package", {}).get("name") != package["package"]["name"]:
                continue
            for rng in affected.get("ranges", []):
                if any("fixed" in event for event in rng.get("events", [])):
                    return True
    return False


def judge(report):
    """(with a fix, without a fix): each a list of 'package version: ids, rated N'"""
    fixable, unfixable = [], []
    for result in report.get("results") or []:
        for package in result.get("packages", []):
            for group in package.get("groups", []):
                if severity(group) < LIMIT:
                    continue
                p = package["package"]
                line = f"{p['name']} {p['version']}: {', '.join(group.get('ids', []))}, rated {group.get('max_severity')}"
                (fixable if has_fix(package, group) else unfixable).append(line)
    return fixable, unfixable


def main(argv):
    try:
        # the path is the report that the deps stage has just written, given by that stage
        with open(argv[1], encoding="utf-8") as fh:  # nosemgrep: python-path-traversal
            report = json.load(fh)
    except (OSError, ValueError, IndexError) as e:
        print(f"the osv-scanner report could not be read, so nothing was checked: {e}")
        return 1
    fixable, unfixable = judge(report)
    for line in unfixable:
        print(f"no fixed version yet (listed, does not fail): {line}")
    for line in fixable:
        print(f"HAS A FIXED VERSION, raise it: {line}")
    if fixable:
        print(f"{len(fixable)} vulnerability group(s) rated {LIMIT:g} or more with a fix in the dependencies")
        return 1
    print("no vulnerability rated %g or more with a fixed version in the dependencies" % LIMIT)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
