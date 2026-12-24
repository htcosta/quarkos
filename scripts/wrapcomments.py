"""Wraps the whole-line comments of a generated file to 100 characters (see AGENTS.md).

The generators write comments into the files they make (a header that says what the file is, a note
on a colour). Those comments are written as long lines in the generator; this wraps them on the way
out, so the generated files follow the same width as everything else and the generator stays easy to
edit. Only comments change: `#` comments, and `/* ... */` comments (of one line or of several) when
css=True.
"""
import re
import textwrap

WIDTH = 100
_LIST = re.compile(r"\d+[.)]\s")


def _plain(text):
    return bool(text) and text[0] not in " -*+|=$[<>\\/!{}" and "  " not in text and not _LIST.match(text)


def _hash(lines):
    out, i = [], 0
    while i < len(lines):
        m = re.match(r"^(\s*)# (.*)$", lines[i])
        if not m or len(lines[i]) <= WIDTH or not _plain(m.group(2)):
            out.append(lines[i])
            i += 1
            continue
        ind, run = m.group(1), [m.group(2)]
        j = i + 1
        while j < len(lines) and not run[-1].rstrip().endswith((".", ":", "?", "!", ";")):
            n = re.match(r"^(\s*)# (.*)$", lines[j])
            if not n or n.group(1) != ind or not _plain(n.group(2)):
                break
            run.append(n.group(2))
            j += 1
        out += textwrap.wrap(" ".join(run), width=WIDTH, initial_indent=ind + "# ",
                             subsequent_indent=ind + "# ", break_long_words=False, break_on_hyphens=False)
        i = j
    return out


def _css(lines):
    out, i = [], 0
    while i < len(lines):
        line = lines[i]
        m = re.match(r"^(\s*)/\* ?(.*?)( \*/)?$", line)
        if not m or "/*" in line[m.end(1) + 2:]:
            out.append(line)
            i += 1
            continue
        # a comment of one line or of several: its lines up to the one that closes it
        j = i
        while "*/" not in lines[j] and j + 1 < len(lines):
            j += 1
        block = lines[i:j + 1]
        if "*/" not in block[-1] or all(len(x) <= WIDTH for x in block):
            out += block
            i = j + 1
            continue
        ind = m.group(1)
        text = " ".join(re.sub(r"^\s*(/\*|\*)? ?", "", x).replace("*/", "").strip() for x in block).strip()
        if "  " in text:  # a table or a drawing: left as it is
            out += block
            i = j + 1
            continue
        wrapped = textwrap.wrap(text, width=WIDTH - len(ind) - 3, break_long_words=False,
                                break_on_hyphens=False)
        out.append(f"{ind}/* {wrapped[0]}")
        out += [f"{ind}   {w}" for w in wrapped[1:]]
        out[-1] += " */"
        i = j + 1
    return out


def wrap_comments(text, css=False):
    lines = text.split("\n")
    return "\n".join(_css(lines) if css else _hash(lines))
