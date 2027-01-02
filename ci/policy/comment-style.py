"""Fails when a comment is wider than 100 characters or is a separator banner (the rules are in
AGENTS.md).

usage: comment-style.py   (run from the repository root; reads the files git tracks)

A banner is a comment line of dashes, equal signs or the like (`# -----`, `// =====`), or one that
starts with such a run (`# --- disk ---`): a comment says something in words, and a part of a long
file is named by an ordinary comment line.

What counts: a comment on a line of its own, and a comment after code, in shell, Python, Go, TOML,
YAML, Containerfile and the configuration files that use `#`, in SELinux policy (`;`), JSONC and
JavaScript (`//`, `/* */`), CSS (`/* */`) and XML (`<!-- -->`), in the documentation site's code
too. What does not: code and strings (this is about comments), a comment that is one word or a URL
that cannot be broken, the machine headers of the stage scripts (`# tools:`, `# apk:`), lint
directives (`# nosemgrep`, `# shellcheck`) that must stay on their line, the documentation pages
(Markdown), and data files.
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
    "system_files/etc/quarkos/zshrc",
    "system_files/usr/share/quarkos/hardening/masked-units",
    "system_files/usr/share/quarkos/motd/secrets-exclude.txt",
    "system_files/usr/share/plymouth/themes/quarkos/quarkos.script",
    "system_files/etc/dconf/db/local.d/00-defaults",
}
BANNER = re.compile(r"^(-{3,}|={3,}|[#*~_]{4,})(\s|$)")
# directives of other tools: they must stay on their line, so their width is not the author's
KEEP = re.compile(r"^(tools:|apk:|nosemgrep\b|nogrep\b|shellcheck\s+(disable|source|shell)|"
                  r"hadolint\s+(ignore|global|shell)|noqa\b|nolint\b|type:\s*ignore|pylint:|mypy:|ruff:|"
                  r"yamllint\s+(disable|enable)|go:(build|generate|embed)|gitleaks:|betterleaks:|"
                  r"trivy:|pragma:|pragma\s+no\s+cover)", re.I)
# a comment syntax of a file: ("line", marker) or ("block", opening, closing)
SYNTAX_EXT = {
    ".cil": [("line", ";")],
    ".jsonc": [("line", "//"), ("block", "/*", "*/")],
    ".kdl": [("line", "//"), ("block", "/*", "*/")],
    ".mjs": [("line", "//"), ("block", "/*", "*/")],
    ".astro": [("line", "//"), ("block", "/*", "*/")],
    ".css": [("block", "/*", "*/")],
    ".ui": [("block", "<!--", "-->")],
}
SYNTAX_NAMES = {"local.conf": [("block", "<!--", "-->")]}
HASH_SUFFIX = (".pmod", ".list", ".dirs", ".defaults")
HASH_BASE = {"disabled-units", "masked-units"}


def kind(path, first):
    base, ext = os.path.basename(path), os.path.splitext(path)[1]
    if ext == ".go":
        return "go"
    if (base.startswith("Containerfile") or ext in HASH_EXT or path in HASH_FILES or ext in HASH_SUFFIX
            or base in HASH_BASE):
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


def other_syntaxes(path, lines):
    """the comments of the files that do not use # (; // /* */ <!-- -->): how many are too wide"""
    syntaxes = SYNTAX_NAMES.get(os.path.basename(path)) or SYNTAX_EXT.get(os.path.splitext(path)[1])
    if not syntaxes:
        return 0
    bad, open_block = 0, None
    for n, line in enumerate(lines, 1):
        s = line.strip()
        text = None
        if open_block:
            text = s
            if open_block in line:
                open_block = None
        else:
            for syn in syntaxes:
                if syn[0] == "line" and s.startswith(syn[1]):
                    text = s[len(syn[1]):].strip()
                elif syn[0] == "line" and (" " + syn[1] + " ") in line and syn[1] != ";":
                    text = line[line.index(" " + syn[1] + " ") + 1 + len(syn[1]):].strip()
                elif syn[0] == "block" and syn[1] in line:
                    i = line.index(syn[1])
                    if i == 0 or not line[:i].strip() or line[i - 1] == " ":
                        text = line[i + len(syn[1]):].strip()
                        if syn[2] not in line[i:]:
                            open_block = syn[2]
                if text is not None:
                    break
        if text is None:
            continue
        body = text.replace("*/", "").replace("-->", "").strip(" *")
        if not body or " " not in body or KEEP.match(body) or len(set(body)) == 1 or not (len(line) > WIDTH):
            continue
        if BANNER.match(body) and len(body) > 3:
            print(f"{path}:{n}: a separator banner (write one ordinary comment line instead)")
            bad += 1
            continue
        print(f"{path}:{n}: comment is {len(line)} characters wide (limit {WIDTH})")
        bad += 1
    return bad


def main():
    files = subprocess.check_output(["git", "ls-files"], text=True).split("\n")
    bad = 0
    for f in files:
        if not f or not os.path.isfile(f):
            continue
        try:
            text = open(f, encoding="utf-8").read()
        except (OSError, UnicodeDecodeError):
            continue
        lines = text.split("\n")
        bad += other_syntaxes(f, lines)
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
