#!/usr/bin/env python3
"""Every internal link of the documentation points at a page that exists, and every anchor at a
heading of that page: the docs stage runs this next to the site build, which does not check links.
Run: python3 tests/test_docs_links.py"""
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, "docs", "src", "content", "docs")


def slug(heading):
    """the anchor Starlight (github-slugger) makes of a heading"""
    text = re.sub(r"[`*_]", "", heading).lower()
    text = re.sub(r"[^\w\s-]", "", text).strip()
    return text.replace(" ", "-")


def pages():
    found = {}
    for path in glob.glob(DOCS + "/**/*.md*", recursive=True):
        name = re.sub(r"\.mdx?$", "", os.path.relpath(path, DOCS))
        text = open(path, encoding="utf-8").read()
        heads = {slug(h) for h in re.findall(r"^#{1,6}\s+(.+?)\s*$", text, re.M)}
        found["/" + name + "/"] = (path, heads, text)
    return found


def problems():
    known = pages()
    out = []
    sources = [(p, t) for p, _, t in known.values()]
    landing = os.path.join(ROOT, "docs", "src", "pages", "index.astro")
    sources.append((landing, open(landing, encoding="utf-8").read()))
    for path, text in sources:
        links = re.findall(r"\]\((/[^)\s]*)\)", text) + re.findall(r'href="(/[^"]*)"', text)
        for link in links:
            target, _, anchor = link.partition("#")
            if target in ("/", "") or re.search(r"\.(svg|png|ico|css|xml)$", target):
                continue
            if target not in known:
                out.append(f"{os.path.relpath(path, ROOT)}: {link}: no such page")
            elif anchor and anchor not in known[target][1]:
                out.append(f"{os.path.relpath(path, ROOT)}: {link}: no such heading")
    return out


if __name__ == "__main__":
    found = problems()
    for line in found:
        print(line)
    print(f"{len(found)} broken link(s)" if found else "all links of the documentation resolve")
    sys.exit(1 if found else 0)
