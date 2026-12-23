# The palette engine: turns a theme file (design/themes/NAME.toml) into the design tokens that every
# generator reads. A theme gives the grounds, the text colours and the accent of each mode; the
# engine derives the rest (the selection, the lines, the second accent, the terminal colours) and
# fits every text colour to its contrast floor with the same OKLCH routine as oklch.fit, so a theme
# that passes `python3 design/palette.py NAME` is readable by construction.
#
#   python3 design/palette.py [NAME|FILE]   print the tokens and the contrast report
#
# The theme in use is NAME from the environment (QUARKOS_THEME, default iris), or the one a
# generator asks for with use(). The module then offers T (the tokens of both modes), val(mode, key)
# and the other names the generators have always read.
import os
import sys
import tomllib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import oklch as e  # noqa: E402  (lch, fit and cr: the OKLCH colour maths)

lch, fit, cr = e.lch, e.fit, e.cr
MODES = ("dark", "light")
THEME_DIR = os.path.join(HERE, "themes")
# the colours a theme must give, per mode
REQUIRED = ("canvas", "window", "raised", "text", "text-muted", "line-strong", "accent-solid", "accent-text",
            "accent-surface", "accent-border")
# the terminal colours: (lightness to start from, chroma, hue); fit() moves the lightness until the
# colour clears the floor on every ground it can sit on. Dusty on purpose: the accent is the only
# loud colour.
ANSI = {
    "dark": {
        "norm": {"red": (.72, .07, 25), "orange": (.76, .06, 80), "yellow": (.82, .06, 100), "green": (.76, .06, 150),
                 "cyan": (.76, .05, 205), "blue": (.74, .07, 255), "magenta": (.74, .065, 320)},
    },
    "light": {
        "norm": {"red": (.50, .075, 25), "orange": (.50, .065, 80), "yellow": (.50, .06, 100), "green": (.50, .065, 150),
                 "cyan": (.50, .055, 205), "blue": (.50, .075, 255), "magenta": (.50, .07, 320)},
    },
}
# the bright colours are lighter (dark) or darker (light) and a little stronger
CHROMA = {"dark": 1.0, "light": 1.4}
# the contrast floor of the terminal colours on every ground: the light ones are held to 5.5:1 on
# the darkest ground (the selection), about 7:1 on the canvas, so a light terminal reads as well as
# a dark one
FLOOR = {"dark": {"norm": 4.5, "bright": 4.5}, "light": {"norm": 5.5, "bright": 6.8}}
SOFT_H = {"success": 150, "warning": 100, "error": 25, "info": 255}
ACCENT2 = (265, 0.012)   # the second accent: a pale neutral


def _rgb(h):
    return [int(h[i:i + 2], 16) for i in (1, 3, 5)]


def mix(a, b, t):
    """a over b at strength t, as #RRGGBB"""
    x, y = _rgb(a[:7]), _rgb(b[:7])
    return "#" + "".join(f"{round(p * t + q * (1 - t)):02X}" for p, q in zip(x, y))


def alpha(fg, a):
    return "#%s%02X" % (fg[1:7], round(a * 255))


def _check_hex(label, v):
    if not (isinstance(v, str) and len(v) == 7 and v[0] == "#" and all(c in "0123456789abcdefABCDEF" for c in v[1:])):
        raise SystemExit(f"theme: {label} must be a colour like #RRGGBB, not {v!r}")
    return v.upper()


def read(path):
    """a theme file as a dict, checked"""
    with open(path, "rb") as f:
        spec = tomllib.load(f)
    for k in ("name", "dark", "light"):
        if k not in spec:
            raise SystemExit(f"theme {path}: '{k}' is missing")
    if not all(c.isalnum() or c in "-_" for c in spec["name"]):
        raise SystemExit(f"theme {path}: the name is letters, digits, - and _ only")
    for m in MODES:
        for k in REQUIRED:
            if k not in spec[m]:
                raise SystemExit(f"theme {path}: [{m}] has no '{k}'")
        for k, v in spec[m].items():
            if k != "name":
                _check_hex(f"[{m}] {k}", v)
    return spec


def build(spec, mode):
    s = spec[mode]
    dark = mode == "dark"
    bg, window, raised = s["canvas"], s["window"], s["raised"]
    fg, muted = s["text"], s["text-muted"]
    sel = mix(fg, bg, 0.16 if dark else 0.13)
    grounds = [bg, window, sel]
    solid = s["accent-solid"]
    on_accent = bg if dark else raised
    t = {
        "canvas": bg, "window": window, "raised": raised, "selection": sel,
        "line": alpha(fg, 0.105 if dark else 0.085), "line-strong": s["line-strong"],
        "rule": mix(fg, bg, 0.20 if dark else 0.17),
        "text": fg, "text-muted": muted,
        "accent": s["accent-text"], "accent-solid": solid,
        "accent-solid-hover": mix(fg, solid, 0.14),
        "on-accent": on_accent,
        "accent-surface": s["accent-surface"], "accent-border": s["accent-border"],
        # the ground of the wallpapers and the colour of the bar buttons: on a dark wallpaper the
        # buttons are the window colour, on a light one a tan a step darker than the wallpaper
        "ground": s.get("ground", bg),
    }
    t["button"] = window if dark else mix(fg, t["ground"], 0.12)
    # the text of an inactive workspace on its button: the muted colour, taken towards the text
    # colour until it reads at 4.6:1 (the tan of the light bar is darker than any ground the muted
    # colour was chosen for)
    t["button-text"] = muted
    for q in range(0, 101, 2):
        t["button-text"] = mix(fg, muted, q / 100)
        if cr(t["button-text"], t["button"]) >= 4.6:
            break
    h2, c2 = ACCENT2
    t["accent-2"] = fit(c2, h2, 0.80 if dark else 0.45, grounds, FLOOR[mode]["norm"], dark)
    t["accent-2-solid"] = lch(0.74, c2 + 0.01, h2) if dark else lch(0.45, c2 + 0.02, h2)
    t["on-accent-2"] = bg if dark else "#FFFFFF"
    k = CHROMA[mode]
    nm = {n: fit(c * k, h, l, grounds, FLOOR[mode]["norm"], dark) for n, (l, c, h) in ANSI[mode]["norm"].items()}
    br = {}
    for n, (l, c, h) in ANSI[mode]["norm"].items():
        lb = min(l + 0.08, 0.93) if dark else max(l - 0.08, 0.38)
        br[n] = fit(c * 1.1 * k, h, lb, grounds, FLOOR[mode]["bright"], dark)
    for n in ("red", "green", "yellow", "blue", "cyan", "magenta"):
        t["ansi-" + n] = nm[n]
        t["ansi-bright-" + n] = br[n]
    for key, n in (("success", "green"), ("warning", "yellow"), ("error", "red"), ("info", "blue")):
        t[key] = nm[n]
        t[key + "-soft"] = lch(0.24, 0.025, SOFT_H[key]) if dark else lch(0.94, 0.03, SOFT_H[key])
    t["syntax-number"] = nm["orange"]
    if dark:
        t.update({"ansi-black": s["line-strong"], "ansi-bright-black": muted,
                  "ansi-white": mix(fg, muted, 0.55), "ansi-bright-white": fg})
    else:
        t.update({"ansi-black": fg, "ansi-bright-black": muted,
                  "ansi-white": mix(fg, muted, 0.6), "ansi-bright-white": muted})
    return t


def report(T, name="theme"):
    """every text colour on the grounds it sits on, at the floor it must clear; the failures as text"""
    bad = []
    for th, tk in T.items():
        def chk(label, a, b, floor=4.5):
            r = cr(a[:7], b[:7])
            if r < floor:
                bad.append(f"{th}: {label} {a} on {b} = {r:.2f} (< {floor})")
        for bgn in ("canvas", "window", "raised"):
            for k in ("text", "text-muted", "accent"):
                chk(f"{k} on {bgn}", tk[k], tk[bgn])
            if bgn != "raised":
                for k in ("accent-2", "success", "warning", "error", "info", "syntax-number"):
                    chk(f"{k} on {bgn}", tk[k], tk[bgn])
        for k in tk:
            if k.startswith("ansi-") and k != "ansi-black":
                chk(k + " on canvas", tk[k], tk["canvas"])
                if k not in ("ansi-bright-black", "ansi-bright-white"):
                    chk(k + " on canvas (7:1)", tk[k], tk["canvas"], 7.0)
                    chk(k + " on selection", tk[k], tk["selection"])
        for k in ("accent-2", "syntax-number", "success", "warning", "error", "info"):
            chk(k + " on selection", tk[k], tk["selection"])
        for k in ("accent-solid", "accent-solid-hover"):
            chk("on-accent on " + k, tk["on-accent"], tk[k])
        chk("on-accent-2 on accent-2-solid", tk["on-accent-2"], tk["accent-2-solid"])
        for k in ("success", "warning", "error", "info"):
            chk(f"{k} on {k}-soft", tk[k], tk[k + "-soft"])
        chk("text on selection", tk["text"], tk["selection"])
        chk("accent on selection", tk["accent"], tk["selection"])
        chk("accent on accent-surface", tk["accent"], tk["accent-surface"])
        chk("accent on accent-border", tk["accent"], tk["accent-border"])
        chk("text on button", tk["text"], tk["button"])
        chk("button-text on button", tk["button-text"], tk["button"])
        chk("text on ground", tk["text"], tk["ground"])
    return bad


def load(name_or_path):
    """(spec, T) of a theme given by name (design/themes, then QUARKOS_THEME_PATH) or by file"""
    path = name_or_path
    if not os.path.isfile(path):
        dirs = [THEME_DIR] + [d for d in os.environ.get("QUARKOS_THEME_PATH", "").split(":") if d]
        found = [c for d in dirs for c in (os.path.join(d, name_or_path + ".toml"), os.path.join(d, name_or_path, "theme.toml"))
                 if os.path.isfile(c)]
        if not found:
            raise SystemExit(f"no theme named '{name_or_path}'")
        path = found[0]
    spec = read(path)
    return spec, {m: build(spec, m) for m in MODES}


def shipped():
    """the names of the themes of the repository, sorted"""
    return sorted(f[:-5] for f in os.listdir(THEME_DIR) if f.endswith(".toml"))


NAME = None
SPEC = {}
T = {}
INK = PAPER = None


def use(name):
    """make NAME the theme the module serves"""
    global NAME, SPEC, T, INK, PAPER
    SPEC, T = load(name)
    NAME = SPEC["name"]
    INK = T["light"]["text"]       # the wordmark on a light ground
    PAPER = T["light"]["canvas"]
    return T


def val(theme, key):
    return T[theme][key]


use(os.environ.get("QUARKOS_THEME", "iris"))

if __name__ == "__main__":
    if len(sys.argv) > 1:
        use(sys.argv[1])
    for th in T:
        print("==", NAME, th)
        for k, v in T[th].items():
            print(" ", k.ljust(20), v)
    bad = report(T)
    print("== " + (f"{NAME}: every text colour clears its contrast floor" if not bad else f"{NAME}: {len(bad)} below the floor"))
    for b in bad:
        print("  FAIL", b)
    sys.exit(1 if bad else 0)
