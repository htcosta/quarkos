"""What grype found in the software that the recipes install, one row for each recipe (a report).

    recipes-summary.py GRYPE.JSON SCAN-ROOT RECIPE...

SCAN-ROOT is the folder grype scanned: the state folder of `quarkos recipes`, where each recipe has
a folder of its own. A finding belongs to the recipe whose folder holds the file it was found in.
The table counts every finding by severity and lists the Critical and High ones that have a fix,
because those are the ones where a newer release of the vendor's software (which `quarkos recipes
update` installs) or a patched library would help."""
import collections
import json
import sys

SEVERITIES = ("Critical", "High", "Medium", "Low")
LISTED = 8


def recipe_of(match, root, names):
    """the recipe whose folder holds the file of this finding"""
    for loc in match["artifact"].get("locations", []):
        path = loc.get("path", "")
        if path.startswith(root):
            path = path[len(root):]
        first = path.lstrip("/").split("/", 1)[0]
        if first in names:
            return first
    return "(not in a recipe)"


def fix_of(match):
    fix = match["vulnerability"].get("fix", {})
    return ", ".join(fix.get("versions", [])) if fix.get("state") == "fixed" else ""


def summarize(report, root, names):
    """markdown, and the number of Critical or High findings that have a fix"""
    by = collections.defaultdict(list)
    for m in report.get("matches", []):
        by[recipe_of(m, root.rstrip("/"), set(names))].append(m)
    rows = ["| recipe | Critical | High | Medium | Low | Critical or High with a fix |", "|---|---|---|---|---|---|"]
    detail, actionable = [], 0
    for name in list(names) + [k for k in by if k not in names]:
        ms = by.get(name, [])
        count = collections.Counter(m["vulnerability"]["severity"] for m in ms)
        urgent = [m for m in ms if m["vulnerability"]["severity"] in ("Critical", "High") and fix_of(m)]
        actionable += len(urgent)
        rows.append(f"| {name} | " + " | ".join(str(count.get(s, 0)) for s in SEVERITIES) + f" | {len(urgent)} |")
        for m in sorted(urgent, key=lambda m: (m["vulnerability"]["severity"] != "Critical", m["vulnerability"]["id"]))[:LISTED]:
            a, v = m["artifact"], m["vulnerability"]
            detail.append(f"- {name}: {v['severity']} {v['id']} in {a['name']} {a['version']}, fixed in {fix_of(m)}")
    text = "\n".join(rows)
    if detail:
        text += "\n\nCritical or High with a fix (at most %d for each recipe):\n\n" % LISTED + "\n".join(detail)
    return text + "\n", actionable


def main(argv):
    # the path is the report that the recipes stage just wrote, given by the stage script itself
    with open(argv[1], encoding="utf-8") as fh:  # nosemgrep: python-path-traversal
        report = json.load(fh)
    text, actionable = summarize(report, argv[2], argv[3:])
    print(text, end="")
    print(f"{actionable} Critical or High finding(s) with a fix in the software of the recipes (a report, nothing fails)",
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
