"""Fails when a comment is wider than 100 characters or is a separator banner (the rules are in
AGENTS.md).

usage: comment-style.py   (run from the repository root; reads the files git tracks)

A banner is a comment line of dashes, equal signs or the like (`# -----`, `// =====`), or one that
starts with such a run (`# --- disk ---`): a comment says something in words, and a part of a long
file is named by an ordinary comment line.

What counts: a comment on a line of its own, and a comment after code, in shell, Python, Go, TOML,
YAML, Containerfile and the configuration files that use `#`. What does not: code and strings (this
is about comments), a comment that is one word or a URL that cannot be broken, the machine headers
of the stage scripts (`# tools:`, `# apk:`), lint directives (`# nosemgrep`, `# shellcheck`) that
must stay on their line, the documentation pages (docs/), and data files.
"""
import io
import os
import re
import subprocess
import sys
import tokenize

WIDTH = 100
HASH_EXT = {".sh", ".py", ".toml", ".conf", ".service", ".timer", ".target", ".socket", ".repo",
            ".rules", ".nft", ".zsh", ".te", ".fc", ".yml", ".yaml"}
HASH_FILES = {
    "system_files/etc/quarkos/zshrc", "system_files/usr/share/quarkos/sway/config",
    "system_files/usr/share/quarkos/hardening/masked-units",
    "system_files/usr/share/quarkos/motd/secrets-exclude.txt",
    "system_files/usr/share/plymouth/themes/quarkos/quarkos.script",
    "system_files/etc/dconf/db/local.d/00-defaults",
}
BANNER = re.compile(r"^(-{3,}|={3,}|[#*~_]{4,})(\s|$)")
KEEP = re.compile(r"^(tools:|apk:|nosemgrep|nogrep|shellcheck|hadolint|noqa|nolint|type:|pylint|mypy|"
                  r"ruff|yamllint|go:|gitleaks|betterleaks|xgrep|trivy|pragma)", re.I)


def kind(path, first):
    base, ext = os.path.basename(path), os.path.splitext(path)[1]
    if ext == ".go":
        return "go"
    if base.startswith("Containerfile") or ext in HASH_EXT or path in HASH_FILES:
        return "hash"
    if ext == "" and re.match(r"#!.*(sh|python)", first):
        return "hash"
    return None


def trailing_start(line, marker):
    q, i = None, 0
    while i < len(line):
        c = line[i]
        if q:
            if c == "\\" and q != "'":
                i += 2
                continue
            if c == q:
                q = None
        elif marker == "//" and line.startswith("//", i):
            return i
        elif marker == "#" and c == "#" and i > 0 and line[i - 1] in " \t":
            return i
        elif c in "\"'" or (marker == "//" and c == "`"):
            q = c
        i += 1
    return None


def python_trailing(text):
    cols = {}
    try:
        for t in tokenize.generate_tokens(io.StringIO(text).readline):
            if t.type == tokenize.COMMENT:
                cols[t.start[0]] = t.start[1]
    except (tokenize.TokenError, IndentationError, SyntaxError):
        pass
    return cols


def main():
    files = subprocess.check_output(["git", "ls-files"], text=True).split("\n")
    generated_ok = True
    bad = 0
    for f in files:
        if not f or f.startswith("docs/") or not os.path.isfile(f):
            continue
        try:
            text = open(f, encoding="utf-8").read()
        except (OSError, UnicodeDecodeError):
            continue
        lines = text.split("\n")
        k = kind(f, lines[0] if lines else "")
        if k is None:
            continue
        marker = "//" if k == "go" else "#"
        pycols = python_trailing(text) if f.endswith(".py") or (lines and "python" in lines[0]) else None
        for n, line in enumerate(lines, 1):
            s = line.lstrip()
            if (s == marker or s.startswith(marker + " ")) and BANNER.match(s[len(marker):].strip()):
                print(f"{f}:{n}: a separator banner (write one ordinary comment line instead)")
                bad += 1
                continue
            if len(line) <= WIDTH:
                continue
            if (s == marker or s.startswith(marker + " ")) and not s.startswith("#!"):
                body = s[len(marker):].strip()
            else:
                col = pycols.get(n) if pycols is not None else trailing_start(line, marker)
                if col is None or not line[:col].strip():
                    continue
                body = line[col + len(marker):].strip()
            if " " not in body or KEEP.match(body) or (body and len(set(body)) == 1):
                continue
            if body.startswith("#") and not s.startswith(marker):
                continue
            print(f"{f}:{n}: comment is {len(line)} characters wide (limit {WIDTH})")
            bad += 1
    print(f"{bad} comment(s) to fix" if bad else f"all comments are at most {WIDTH} characters wide, none is a banner")
    return 1 if bad else 0


sys.exit(main())
