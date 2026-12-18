# quarkos Iris palette: the design tokens every generator reads (the same names as earth.py had).
#
# The grounds, the foregrounds and the primary accent are the colours of the Monnad Design System
# (MDS), kept exactly: background, surface and secondary (the canvas, window and raised grounds),
# foreground and muted foreground, border and border-strong, and iris, the primary accent, with its
# text colour and its foreground. Every other colour is tuned for a terminal and a desktop on those
# warm grounds: iris is the one vivid colour, the second accent is a pale tint of it, and the
# terminal colours are dusty (low chroma) tones, each fitted to 4.5:1 on the grounds it sits on by
# the same OKLCH routine (earth.fit) the earlier palette used. Derived, because MDS has no token for
# them: the selection colour, the rule, the accent hover and the terminal black and white.
#
#   python3 design/iris.py            print the tokens and the contrast report
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import earth as e  # noqa: E402  (lch, fit and cr: the OKLCH colour maths, not the earth palette)

lch, fit, cr = e.lch, e.fit, e.cr

# the MDS tokens in use (packages/mds/src/styles.css, accent iris)
MDS = {
    "dark": dict(background="#13110E", surface="#1E1B17", secondary="#292622", foreground="#EDE7DD",
                 muted="#9F9B93", border="rgb(237 231 221 / 0.105)", border_strong="#6C6862",
                 primary="#8E9AFF", primary_text="#ADB8FF", primary_fg="#13110E",
                 iris_surface="#1A1D34", iris_border="#333778"),
    "light": dict(background="#F4EEE4", surface="#FCF6EC", secondary="#E8E2D9", foreground="#1D1A16",
                  muted="#5B5752", border="rgb(29 26 22 / 0.085)", border_strong="#8B8780",
                  primary="#483ED5", primary_text="#3F3BB6", primary_fg="#F4EEE4",
                  iris_surface="#ECEFFF", iris_border="#C5CEFF"),
}
ACCENT2_H = 285   # the second accent: a pale tint of iris
# terminal colours: (lightness to start from, chroma, hue); fit() moves the lightness until the
# colour clears the floor on every ground it can sit on (canvas, window and the selection colour)
ANSI = {
    "dark": {
        "norm": {"red": (.72, .08, 22), "orange": (.76, .075, 62), "yellow": (.82, .075, 98),
                 "green": (.76, .07, 150), "cyan": (.76, .06, 205), "blue": (.74, .08, 240),
                 "magenta": (.74, .08, 325)},
        "bright": {"red": (.80, .085, 22), "orange": (.84, .08, 62), "yellow": (.90, .08, 98),
                   "green": (.84, .075, 150), "cyan": (.84, .065, 205), "blue": (.82, .085, 240),
                   "magenta": (.82, .085, 325)},
    },
    "light": {
        "norm": {"red": (.50, .10, 22), "orange": (.50, .09, 62), "yellow": (.50, .08, 98),
                 "green": (.50, .08, 150), "cyan": (.50, .07, 205), "blue": (.50, .09, 240),
                 "magenta": (.50, .09, 325)},
        "bright": {"red": (.42, .11, 22), "orange": (.42, .10, 62), "yellow": (.42, .09, 98),
                   "green": (.42, .09, 150), "cyan": (.42, .08, 205), "blue": (.42, .10, 240),
                   "magenta": (.42, .10, 325)},
    },
}
# the contrast floor those colours must clear on every ground. The dark colours clear 7:1 on the
# canvas already; the light ones are held to 5.5:1 on the darkest ground (the selection), which is
# about 7:1 on the canvas, so a light terminal reads as well as the dark one (the dusty colours at
# 4.5:1 were hard to read, measured in the VM with ls, Helix, btop and quarkos-control).
# how much of the chroma in ANSI the terminal colours get: dark as written, light 1.6 times (the
# dusty light colours read as grey-brown; chosen by eye from a side-by-side of x1.0, x1.6 and x2.2).
# fit() still moves the lightness until the floor is met, so the contrast does not change.
CHROMA = {"dark": 1.0, "light": 1.6}
FLOOR = {"dark": {"norm": 4.5, "bright": 4.5}, "light": {"norm": 5.5, "bright": 6.8}}
# the hue of each soft background (the tint behind a message of that kind)
SOFT_H = {"success": 148, "warning": 100, "error": 22, "info": 248}


def _rgb(h):
    h = h.lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)]


def mix(a, b, t):
    """a over b at strength t, as #RRGGBB"""
    x, y = _rgb(a[:7]), _rgb(b[:7])
    return "#" + "".join(f"{round(p * t + q * (1 - t)):02X}" for p, q in zip(x, y))


def _alpha(css):
    """'rgb(237 231 221 / 0.105)' -> '#EDE7DD1B' (#RRGGBBAA, the form the generators read)"""
    m = re.match(r"rgb\((\d+) (\d+) (\d+) / ([\d.]+)\)", css)
    return "#%02X%02X%02X%02X" % (int(m[1]), int(m[2]), int(m[3]), round(float(m[4]) * 255))


def build(theme):
    t = MDS[theme]
    dark = theme == "dark"
    fg, bg = t["foreground"], t["background"]
    window = t["surface"] if dark else t["secondary"]
    raised = t["secondary"] if dark else t["surface"]
    sel = mix(fg, bg, 0.16 if dark else 0.13)
    grounds = [bg, window, sel]
    g = {
        "canvas": bg, "window": window, "raised": raised,
        "selection": sel,
        "line": _alpha(t["border"]), "line-strong": t["border_strong"],
        "rule": mix(fg, bg, 0.20 if dark else 0.17),
        "text": fg, "text-muted": t["muted"],
        "accent": t["primary_text"], "accent-solid": t["primary"],
        "accent-solid-hover": mix(fg, t["primary"], 0.14),
        "on-accent": t["primary_fg"],
        # iris as a quiet surface: the focused workspace button, the current page of the docs
        "accent-surface": t["iris_surface"], "accent-border": t["iris_border"],
    }
    g["accent-2"] = fit(0.06, ACCENT2_H, 0.80 if dark else 0.45, grounds, FLOOR[theme]["norm"], dark)
    g["accent-2-solid"] = lch(0.74, 0.06, ACCENT2_H) if dark else lch(0.45, 0.08, ACCENT2_H)
    g["on-accent-2"] = bg if dark else "#FFFFFF"
    sp = ANSI[theme]
    cs = CHROMA[theme]
    nm = {k: fit(c * cs, h, lt, grounds, FLOOR[theme]["norm"], dark) for k, (lt, c, h) in sp["norm"].items()}
    br = {k: fit(c * cs, h, lt, grounds, FLOOR[theme]["bright"], dark) for k, (lt, c, h) in sp["bright"].items()}
    for k in ("red", "green", "yellow", "blue", "cyan", "magenta"):
        g["ansi-" + k] = nm[k]
        g["ansi-bright-" + k] = br[k]
    for k, n in (("success", "green"), ("warning", "yellow"), ("error", "red"), ("info", "blue")):
        g[k] = nm[n]
        g[k + "-soft"] = lch(0.24, 0.025, SOFT_H[k]) if dark else lch(0.94, 0.03, SOFT_H[k])
    g["syntax-number"] = nm["orange"]
    if dark:
        g.update({"ansi-black": t["border_strong"], "ansi-bright-black": t["muted"],
                  "ansi-white": mix(fg, t["muted"], 0.55), "ansi-bright-white": fg})
    else:
        g.update({"ansi-black": fg, "ansi-bright-black": t["muted"],
                  "ansi-white": mix(fg, t["muted"], 0.6), "ansi-bright-white": t["muted"]})
    return g


T = {"dark": build("dark"), "light": build("light")}
names = {"dark": "Dark, iris", "light": "Light, iris"}
INK = MDS["light"]["foreground"]      # the wordmark on a light ground
PAPER = MDS["light"]["background"]


def val(theme, key):
    return T[theme][key]


def report():
    """every text colour on the grounds it sits on, at the floor it must clear; the number of failures"""
    bad = 0
    for th in T:
        rows = []

        def chk(label, fg, bg, floor=4.5):
            nonlocal bad
            r = cr(fg[:7], bg[:7])
            if r < floor:
                bad += 1
                rows.append(f"   FAIL {label}: {fg} on {bg} = {r:.2f} (< {floor})")

        for bgname in ("canvas", "window", "raised"):
            bgc = val(th, bgname)
            for k in ("text", "text-muted", "accent"):
                chk(f"{k} on {bgname}", val(th, k), bgc)
            if bgname != "raised":
                for k in ("accent-2", "success", "warning", "error", "info", "syntax-number"):
                    chk(f"{k} on {bgname}", val(th, k), bgc)
        for k in T[th]:
            if k.startswith("ansi-") and k != "ansi-black":
                chk(k + " on canvas", val(th, k), val(th, "canvas"))
                # the terminal colours (not the muted grey) are read as syntax and status colours:
                # 7:1 on the canvas, and 4.5:1 on the selection colour behind a selected line
                if k not in ("ansi-bright-black", "ansi-bright-white"):  # the greys: muted text
                    chk(k + " on canvas (7:1)", val(th, k), val(th, "canvas"), 7.0)
                    chk(k + " on selection", val(th, k), val(th, "selection"))
        for k in ("accent-2", "syntax-number", "success", "warning", "error", "info"):
            chk(k + " on selection", val(th, k), val(th, "selection"))
        for s in ("accent-solid", "accent-solid-hover"):
            chk("on-accent on " + s, val(th, "on-accent"), val(th, s))
        chk("on-accent-2 on accent-2-solid", val(th, "on-accent-2"), val(th, "accent-2-solid"))
        for k in ("success", "warning", "error", "info"):
            chk(f"{k} on {k}-soft", val(th, k), val(th, k + "-soft"))
        chk("text on selection", val(th, "text"), val(th, "selection"))
        chk("accent on selection", val(th, "accent"), val(th, "selection"))
        chk("accent on accent-surface", val(th, "accent"), val(th, "accent-surface"))
        chk("accent on accent-border", val(th, "accent"), val(th, "accent-border"))
        print(f"== {th} ({names[th]}): " + ("every text colour clears its contrast floor" if not rows else f"{len(rows)} below 4.5:1"))
        for r in rows:
            print(r)
    return bad


if __name__ == "__main__":
    for th in T:
        print("==", th)
        for k, v in T[th].items():
            print(" ", k.ljust(20), v)
    sys.exit(1 if report() else 0)
