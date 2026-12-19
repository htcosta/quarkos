#!/usr/bin/env python3
"""The page security/image-findings.md and ci/policy/grype.yaml name the same accepted findings:
the docs stage runs this, so a finding cannot be accepted (or stop being accepted) without the page
changing. The kernel's findings are left out: the page sums them up, the file lists each with its
reason.
Run: python3 tests/test_known_findings.py"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POLICY = os.path.join(ROOT, "ci", "policy", "grype.yaml")
PAGE = os.path.join(ROOT, "docs", "src", "content", "docs", "security", "image-findings.md")
ID = re.compile(r"\b(CVE-\d{4}-\d+|GHSA-[0-9a-z]{4}-[0-9a-z]{4}-[0-9a-z]{4}|GO-\d{4}-\d+)\b")


def accepted():
    """the vulnerability ids of the rules of the policy, without the kernel's"""
    lines = [ln for ln in open(POLICY, encoding="utf-8") if not ln.lstrip().startswith("#")]
    ids = set()
    for rule in re.split(r"(?m)^  - ", "".join(lines))[1:]:
        found = re.match(r"vulnerability: (\S+)", rule)
        if found and "type: linux-kernel" not in rule:
            ids.add(found.group(1))
    return ids


def on_page():
    """the ids that the page lists as accepted: its section between 'Accepted' and 'Not accepted'"""
    text = open(PAGE, encoding="utf-8").read()
    section = re.search(r"(?ms)^## Accepted\s*$(.*?)^## Not accepted\s*$", text)
    if not section:
        sys.exit(f"{os.path.relpath(PAGE, ROOT)}: no section 'Accepted' followed by 'Not accepted'")
    return set(ID.findall(section.group(1)))


def problems():
    rules, page = accepted(), on_page()
    out = [f"{i}: accepted in ci/policy/grype.yaml, not on the page" for i in sorted(rules - page)]
    out += [f"{i}: on the page as accepted, not in ci/policy/grype.yaml" for i in sorted(page - rules)]
    return out


if __name__ == "__main__":
    found = problems()
    for line in found:
        print(line)
    print(f"{len(found)} difference(s)" if found else "the page and the policy name the same findings")
    sys.exit(1 if found else 0)
