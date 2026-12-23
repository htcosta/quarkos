"""The look of every quarkos command, for Python: the same things as ui.sh, printed the same way.

    import sys; sys.path.insert(0, os.environ.get("QUARKOS_SHARE", "/usr/share/quarkos")); import ui

    ui.title("Recipes", "1 of 6 installed")      ui.ok("downloaded", "netbird 0.85.2")
    ui.head("quarkos", "status", "needs attention", "warn")   the top of a box: a title and a state
    ui.rule()                                                 a rule to close the box
    ui.warn(...) ui.fail(...) ui.note(...)        ui.kv("disk", "8.0G of 99G")
    ui.next("quarkos recipes login netbird", "opens the login link")
    ui.error("netbird is not installed", "quarkos recipes install netbird")
    ui.ask("Install it?") -> bool                 ui.need_root("recipes")
    ui.run_root("recipes", "cmd", "arg")          one step as root, the rest as you; returns the status
    ui.muted("a remark", 2)                       a muted line, indented
    ui.usage / ui.section / ui.row / ui.example   the layout of --help

Colours are the terminal's own 16 and the accent (colour 16 of the 256 table, set by Alacritty from
the theme), so the theme and its variant change them, also for text already on the screen. Nothing
is coloured when NO_COLOR is set or the output is not a terminal; QUARKOS_UI_COLOR=1 forces colour
(the tests). Every state has a glyph as well, and on the Linux console the glyphs are letters.
"""
import os
import secrets
import shutil
import sys


def _color(stream):
    if os.environ.get("QUARKOS_UI_COLOR") == "1":
        return True
    return stream.isatty() and "NO_COLOR" not in os.environ and os.environ.get("TERM", "dumb") != "dumb"


def _unicode():
    if os.environ.get("TERM") == "linux":
        return False
    loc = os.environ.get("LC_ALL") or os.environ.get("LC_CTYPE") or os.environ.get("LANG") or ""
    return any(x in loc for x in ("UTF-8", "utf8", "UTF8"))


GLYPHS = ({"ok": "✓", "warn": "!", "bad": "✗", "note": "·", "rule": "─"} if _unicode()
          else {"ok": "ok", "warn": "!", "bad": "x", "note": "-", "rule": "-"})
LABEL_W = 13
_next_open = False


def _c(stream):
    if _color(stream):
        return {"reset": "\033[0m", "good": "\033[32m", "warn": "\033[33m", "bad": "\033[31m", "mute": "\033[90m",
                "acc": "\033[1;38;5;16m", "bold": "\033[1m",
                "rule": "\033[90m" if os.environ.get("TERM") == "linux" else "\033[38;5;18m"}
    return dict.fromkeys(("reset", "good", "warn", "bad", "mute", "acc", "bold", "rule"), "")


def cols():
    return shutil.get_terminal_size((80, 24)).columns if sys.stdout.isatty() else int(os.environ.get("COLUMNS") or 80)


def title(text, right=""):
    c = _c(sys.stdout)
    if right:
        pad = max(2, cols() - len(text) - len(right) - 2)
        print(f"{c['acc']}{text}{c['reset']}{' ' * pad}{c['mute']}{right}{c['reset']}\n")
    else:
        print(f"{c['acc']}{text}{c['reset']}\n")


def rule(width=44):
    """a rule across the box (44 cells, or the terminal when it is narrower)"""
    c = _c(sys.stdout)
    print(f"{c['rule']}{GLYPHS['rule'] * min(width, cols())}{c['reset']}")


def head(name, sub, right, kind="", width=44):
    """the top of a box that shows a state: a rule, the title with a muted word after the name and the
    state at the right (kind is good, warn or bad), a rule"""
    c = _c(sys.stdout)
    width = min(width, cols())
    pad = max(2, width - len(name) - len(sub) - len(right) - 4)
    rule(width)
    print(f" {c['acc']}{name}{c['reset']}  {c['mute']}{sub}{c['reset']}{' ' * pad}"
          f"{c.get({'good': 'good', 'warn': 'warn', 'bad': 'bad'}.get(kind, ''), c['mute'])}{right}{c['reset']} ")
    rule(width)


def _line(color, glyph, label, detail=""):
    c = _c(sys.stdout)
    if detail:
        print(f"{c[color]}{glyph}{c['reset']} {label:<{LABEL_W}} {c['mute']}{detail}{c['reset']}")
    else:
        print(f"{c[color]}{glyph}{c['reset']} {label}")


def ok(label, detail=""): _line("good", GLYPHS["ok"], label, detail)
def warn(label, detail=""): _line("warn", GLYPHS["warn"], label, detail)
def fail(label, detail=""): _line("bad", GLYPHS["bad"], label, detail)
def note(label, detail=""): _line("mute", GLYPHS["note"], label, detail)


def muted(text, indent=0):
    """a muted line of its own: the continuation of a long detail (indent it under the detail), or a remark"""
    c = _c(sys.stdout)
    print(f"{' ' * indent}{c['mute']}{text}{c['reset']}")


def record_fits(records):
    """True when every record, as (name, fields, note) with the fields padded, fits one line: a list
    is then drawn as rows, else every record gets two lines, so that a list does not mix both"""
    gw = len(GLYPHS["ok"])
    return all(1 + gw + 1 + len(n) + 2 + len("  ".join(f).rstrip()) + 2 + len(note) <= cols() for n, f, note in records)


def record(kind, name, fields, note="", wide=None):
    """one record of a list: a glyph (kind is ok, warn, bad or note), the name in bold and the fields,
    which the caller pads so that they line up between records. The note is muted: after them when
    wide (None: when this record fits the terminal), else on a line of its own under the name."""
    c = _c(sys.stdout)
    color = {"ok": "good", "warn": "warn", "bad": "bad", "note": "mute"}[kind]
    glyph = GLYPHS[kind].ljust(len(GLYPHS["ok"]))
    body = "  ".join(fields).rstrip()
    shade = c["mute"] if kind == "note" else ""
    first = f" {c[color]}{glyph}{c['reset']} {c['bold']}{name}{c['reset']}  {shade}{body}{c['reset']}"
    if wide is None:
        wide = len(f" {glyph} {name}  {body}  {note}") <= cols()
    if not note:
        print(first.rstrip())
    elif wide:
        print(f"{first}  {c['mute']}{note}{c['reset']}")
    else:
        print(first.rstrip())
        print(f"{' ' * (len(glyph) + 2)}{c['mute']}{note}{c['reset']}")


def kv(label, value):
    c = _c(sys.stdout)
    print(f" {c['mute']}{label:<{LABEL_W}}{c['reset']} {value}")


def next(cmd, why=""):  # noqa: A001 (the name is the word the output uses)
    global _next_open
    c = _c(sys.stdout)
    if not _next_open:
        print(f"\n{c['acc']}next{c['reset']}")
        _next_open = True
    if why:
        print(f"  {c['bold']}{cmd}{c['reset']}    {c['mute']}{why}{c['reset']}")
    else:
        print(f"  {c['bold']}{cmd}{c['reset']}")


def error(message, fix=""):
    c = _c(sys.stderr)
    print(f"{c['bad']}{GLYPHS['bad']}{c['reset']} {message}", file=sys.stderr)
    if fix:
        print(f"  {c['mute']}fix{c['reset']}   {c['bold']}{fix}{c['reset']}", file=sys.stderr)


def ask(question, default="n"):
    c = _c(sys.stdout)
    answer = ""
    if sys.stdin.isatty():
        try:
            answer = input(f"{c['acc']}?{c['reset']} {question} {'[Y/n]' if default == 'y' else '[y/N]'} ").strip().lower()
        except EOFError:
            answer = ""
    return (answer or default) in ("y", "yes")


def unit(name):
    """the name of the unit run0 starts for NAME: quarkos-run-NAME-1a2b3c4d. The number is new each
    time, so two elevations of the same program at once do not meet "unit already exists"."""
    return f"quarkos-run-{name}-{secrets.token_hex(4)}"


def need_root(name):
    """when this is not root: say so in one line and start the same command again as root"""
    if os.geteuid() == 0:
        return
    c = _c(sys.stdout)
    print(f"{c['mute']}this changes the system: it asks for the administrator password{c['reset']}", flush=True)
    os.execvp("run0", ["run0", f"--unit={unit(name)}", "--background=", os.path.realpath(sys.argv[0])] + sys.argv[1:])


def run_root(name, *cmd):
    """run one command as root, for a step and not for the whole program: the same one line and the
    same unit name as need_root. As root already it just runs the command. Returns its exit status."""
    import subprocess
    if os.geteuid() != 0:
        c = _c(sys.stdout)
        print(f"{c['mute']}this changes the system: it asks for the administrator password{c['reset']}", flush=True)
        cmd = ("run0", f"--unit={unit(name)}", "--background=") + cmd
    return subprocess.call(list(cmd))


def usage(text):
    c = _c(sys.stdout)
    print(f"{c['mute']}usage{c['reset']}  {text}\n")


def section(text):
    c = _c(sys.stdout)
    print(f"{c['acc']}{text}{c['reset']}")


def row(left, right, width=22):
    c = _c(sys.stdout)
    print(f"  {c['bold']}{left:<{width}}{c['reset']} {c['mute']}{right}{c['reset']}")


def example(text):
    c = _c(sys.stdout)
    print(f"  {c['bold']}{text}{c['reset']}")
