#!/usr/bin/env python3
"""The terminal pictures on the landing page of the documentation: the status box (quarkos status),
the audit (quarkos check audit) and the dashboard of quarkos-control, each in the dark and the light
theme.

Both are the programs' own output, not drawings. The status box is the real program run against a
made-up state file; the dashboard is the real screen drawn by TestRenderDemoDashboard in
control/internal/ui/demo_test.go with made-up numbers. The colour codes become HTML with the terminal
colours of the iris theme (design/palette.py), in the font of the terminal (JetBrainsMono Nerd Font Mono), and a headless
Chrome takes the screenshot (2x).

    CHROME=/path/to/chrome-headless-shell FONT_DIR=/dir/with/the/two/ttf [AUDIT_ANSI=FILE] \\
        python3 design/gen-cli-shots.py [motd] [audit] [control]

The names say which pictures to make (all of them without). The audit is the real output of
`quarkos check audit --all --static` in the image (colour forced, 96 columns, a few of its sections), saved
to the file AUDIT_ANSI, for example with
`podman run --rm -e QUARKOS_UI_COLOR=1 -e COLUMNS=96 IMAGE quarkos check audit --all --static`; the
dark and the light picture draw the same text with the colours of their theme. The accent of the status box is colour 16 of the
256 table, as in the terminal, so it is drawn with the accent of the theme.

FONT_DIR holds JetBrainsMonoNerdFontMono-Regular.ttf and -Bold.ttf. The pictures go to
docs/public/shots/{motd,audit,control}-{dark,light}.png. Without CHROME only the HTML is written, to $OUT
(default: the temp directory). Needs go on the PATH for the dashboard.
"""
import html
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import palette as iris  # noqa: E402

MOTD = os.path.join(ROOT, "system_files/usr/libexec/quarkos/cmd/status")
OUT_DIR = os.path.join(ROOT, "docs/public/shots")
AUDIT_COLS, AUDIT_LINES = 96, 2  # the width of the audit picture, the lines kept of each section
AUDIT_SECTIONS = ["Kernel arguments", "Blocked kernel modules", "Firewall", "DNS over TLS", "SELinux",
                  "Privilege"]
MOTD_COLS = 64  # the width the status box is drawn for
FONT_SIZE, CELL_W, LINE_H = 40 / 3, 8, 18  # 13.33px: a cell is 8px wide, as in the terminal
STATE = """timestamp={ts}
mise_checked={ts}
grype_available=true
grype_high=0
grype_critical=0
secrets_available=true
secrets_findings=0
"""
# what the box reads when it is drawn: stand-ins for df and mise, and the files of the other checks
FAKE_DF = 'echo Filesystem Size Used Avail Use% Mounted; echo "/dev/vda 232G 27G 205G 12% /var"'
FAKE_MISE = """[ "$1" = ls ] && echo '{"a":[{"installed":true},{"installed":true},{"installed":true},
{"installed":true},{"installed":true}]}'"""
PAGE = """<!doctype html><meta charset="utf-8"><style>
@font-face {{ font-family: JB; src: url("file://{fonts}/JetBrainsMonoNerdFontMono-Regular.ttf"); font-weight: 400; }}
@font-face {{ font-family: JB; src: url("file://{fonts}/JetBrainsMonoNerdFontMono-Bold.ttf"); font-weight: 700; }}
html, body {{ margin: 0; background: {bg}; }}
.win {{ box-sizing: border-box; width: {w}px; height: {h}px; padding: {pad_y}px {pad_x}px; background: {bg};
  color: {fg}; font: {size}px/{lh}px JB, monospace; white-space: pre; overflow: hidden; }}
.cur {{ background: {cursor}; }}
</style><div class="win">{body}</div>
"""
ANSI = {30: "ansi-black", 31: "ansi-red", 32: "ansi-green", 33: "ansi-yellow", 34: "ansi-blue",
        35: "ansi-magenta", 36: "ansi-cyan", 37: "ansi-white", 90: "ansi-bright-black"}


def run_motd(mode):
    """the output of quarkos status in the given theme, with colour codes"""
    with tempfile.TemporaryDirectory() as d:
        state = os.path.join(d, "state")
        ts = subprocess.run(["date", "-u", "-d", "3 minutes ago", "+%Y-%m-%dT%H:%M:%SZ"], capture_output=True, text=True, check=True).stdout.strip()
        open(state, "w").write(STATE.format(ts=ts))
        release, status = os.path.join(d, "os-release"), os.path.join(d, "os-status")
        open(release, "w").write("PRETTY_NAME=quarkos\nIMAGE_VERSION=45.20261218.0\n")
        open(status, "w").write(f"checked={ts}\nupdate=none\n")
        drift, rpm, recipes, tools = (os.path.join(d, n) for n in ("etc-drift", "rpm-count", "recipes", "bin"))
        open(drift, "w").write("changed=0\nwatched=0\n")
        open(rpm, "w").write("772\n")
        os.makedirs(os.path.join(recipes, "a"))
        open(os.path.join(recipes, "a", "state.json"), "w").write('{"version": "1.0"}\n')
        os.makedirs(tools)
        for name, body in (("df", FAKE_DF), ("mise", FAKE_MISE)):
            open(os.path.join(tools, name), "w").write(f"#!/bin/sh\n{body}\n")
            os.chmod(os.path.join(tools, name), 0o755)
        env = dict(os.environ, COLUMNS=str(MOTD_COLS), TERM="xterm", LC_ALL="C.UTF-8", QUARKOS_UI_COLOR="1", HOME=d,
                   QUARKOS_SHARE=os.path.join(ROOT, "system_files/usr/share/quarkos"), QUARKOS_MOTD_STATE=state,
                   QUARKOS_TRASH_STAT=os.path.join(d, "none"),
                   QUARKOS_OS_RELEASE=release, QUARKOS_OS_STATUS=status, QUARKOS_PROC_STAT=os.path.join(d, "none"),
                   QUARKOS_ETC_DRIFT=drift, QUARKOS_RPM_COUNT=rpm, QUARKOS_RECIPES_ROOT=recipes,
                   PATH=tools + os.pathsep + os.environ["PATH"])
        env.pop("NO_COLOR", None)
        return subprocess.run(["bash", MOTD], capture_output=True, text=True, check=True, env=env).stdout


def run_audit():
    """a prompt, the command and some sections of the saved output of quarkos check audit: the
    first lines of the sections of AUDIT_SECTIONS, a line of dots for the rest, and the summary"""
    path = os.environ.get("AUDIT_ANSI")
    if not path:
        sys.exit("AUDIT_ANSI is not set (see the top of this file)")
    plain = lambda t: re.sub(r"\x1b\[[0-9;]*m", "", t)  # noqa: E731
    blocks = [b.splitlines() for b in open(path).read().split("\n\n") if b.strip()]
    keep = [blocks[0]]
    for want in AUDIT_SECTIONS:
        sect = [b for b in blocks if plain(b[0]).startswith(want)]
        if not sect:
            sys.exit(f"no section {want!r} in {path}")
        keep.append(sect[0][:AUDIT_LINES + 1])
    keep.append(["\x1b[90m...\x1b[0m"])
    keep.append(blocks[-1])
    prompt = "\x1b[35mquarkos\x1b[0m \x1b[34m~\x1b[0m\n: quarkos check audit --all\n\n"
    return prompt + "\n\n".join("\n".join(b) for b in keep) + "\n"


def run_control(mode, cols, rows):
    """the dashboard of quarkos-control as the terminal sees it, with colour codes"""
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "screen.ansi")
        env = dict(os.environ, QUARKOS_DEMO_OUT=out, QUARKOS_DEMO_MODE=mode, QUARKOS_DEMO_SIZE=f"{cols}x{rows}")
        subprocess.run(["go", "test", "-count=1", "-run", "TestRenderDemoDashboard", "./internal/ui"],
                       cwd=os.path.join(ROOT, "control"), check=True, capture_output=True, env=env)
        return open(out).read()


def to_html(text, theme):
    """SGR colour codes to spans: the 16 terminal colours, 39 and 0 (default), 1 (bold), 38;2 (truecolor),
    38;5;16 to 18 (the accent, the second accent and the strong line of the theme)"""
    out, color, bold = [], None, False
    for part in re.split(r"(\x1b\[[0-9;]*m)", text):
        m = re.fullmatch(r"\x1b\[([0-9;]*)m", part)
        if not m:
            if part:
                style = (f"color:{color};" if color else "") + ("font-weight:700;" if bold else "")
                out.append(f'<span style="{style}">{html.escape(part)}</span>' if style else html.escape(part))
            continue
        codes = [int(c) for c in m[1].split(";") if c] or [0]
        i = 0
        while i < len(codes):
            c = codes[i]
            if c == 0:
                color, bold = None, False
            elif c == 1:
                bold = True
            elif c == 22:
                bold = False
            elif c == 39:
                color = None
            elif c in ANSI:
                color = iris.val(theme, ANSI[c])[:7]
            elif c == 38 and codes[i + 1:i + 2] == [5] and codes[i + 2:i + 3] in ([16], [17], [18]):
                color = iris.val(theme, {16: "accent", 17: "accent-2", 18: "line-strong"}[codes[i + 2]])[:7]
                i += 2
            elif c == 38 and codes[i + 1:i + 2] == [2]:
                color = "#%02X%02X%02X" % tuple(codes[i + 2:i + 5])
                i += 4
            else:
                sys.exit(f"unhandled colour code {c} in the output")
            i += 1
    return "".join(out)


def window(theme, body_ansi, cols, extra=""):
    """(HTML, width, height) of a terminal window of this many columns around the text"""
    tok = lambda k: iris.val(theme, k)[:7]  # noqa: E731
    body = to_html(body_ansi, theme).rstrip("\n") + extra
    pad_x, pad_y = 24, 22
    w, h = cols * CELL_W + 2 * pad_x, (body.count("\n") + 1) * LINE_H + 2 * pad_y
    doc = PAGE.format(fonts=os.environ["FONT_DIR"], bg=tok("canvas"), fg=tok("text"), cursor=tok("accent-solid"), w=w, h=h,
                      pad_x=pad_x, pad_y=pad_y, size=FONT_SIZE, lh=LINE_H, body=body)
    return doc, w, h


def pictures(theme):
    tok = lambda k: iris.val(theme, k)[:7]  # noqa: E731
    prompt = (f'\n\n<span style="color:{tok("ansi-magenta")}">quarkos</span> <span style="color:{tok("ansi-blue")}">~</span>\n'
              ': <span class="cur"> </span>')
    if "motd" in WANT:
        yield "motd", window(theme, run_motd(theme), MOTD_COLS + 8, prompt)
    if "audit" in WANT:
        yield "audit", window(theme, run_audit(), AUDIT_COLS + 8)
    if "control" in WANT:
        yield "control", window(theme, run_control(theme, 154, 41), 154)


WANT = sys.argv[1:] or ["motd", "audit", "control"]


def main():
    chrome = os.environ.get("CHROME")
    if "FONT_DIR" not in os.environ:
        sys.exit("FONT_DIR is not set (see the top of this file)")
    os.makedirs(OUT_DIR, exist_ok=True)
    tmp = os.environ.get("OUT", tempfile.gettempdir())
    for theme in ("dark", "light"):
        for name, (doc, w, h) in pictures(theme):
            path = os.path.join(tmp, f"{name}-{theme}.html")
            open(path, "w").write(doc)
            if not chrome:
                print("wrote", path)
                continue
            png = os.path.join(OUT_DIR, f"{name}-{theme}.png")
            subprocess.run([chrome, "--no-sandbox", "--hide-scrollbars", "--force-device-scale-factor=2",
                            "--allow-file-access-from-files", f"--window-size={w},{h}", f"--screenshot={png}", f"file://{path}"],
                           check=True, capture_output=True)
            print("wrote", png, w, h)


if __name__ == "__main__":
    main()
