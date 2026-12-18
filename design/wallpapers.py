"""quarkos wallpapers: every picture is drawn from the design tokens (design/iris.py), one SVG per theme, deterministic (no random numbers; the grain is an SVG filter with a fixed seed)

A wallpaper has to stay quiet: windows and the bar sit on it. Both use one hue only, the ground and shades of iris at a low chroma, and the gradients are sampled in OKLCH (stops written out), because an SVG gradient between two colours goes through grey in sRGB.

    wallpaper(name, theme) -> SVG text (viewBox 1600 x 1000, 16:10, fill-scaled by sway)

NAMES lists the wallpapers; DESCRIPTIONS says what each one is. Used by design/gen-theme.py (the files in the image).
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import iris as g  # noqa: E402

W, H = 1600, 1000

NAMES = ["dusk", "layers"]
DESCRIPTIONS = {
    "dusk": "Dusk: iris at two strengths on the ground, a deep field rising from the lower right and a faint one at the top left, with fine grain.",
    "layers": "Layers: five flat waves in stepped shades of iris, darkest at the back in the dark theme and palest in the light one.",
}


def tok(theme, k):
    return g.val(theme, k)[:7]


def _stops(pairs):
    return "".join(f'<stop offset="{o}" stop-color="{c}"' + (f' stop-opacity="{a}"' if a is not None else "") + "/>" for o, c, a in pairs)


def _ramp(theme, hue, l0, c0, l1, n=7):
    """n opaque stops from (l0, c0) at the centre to the canvas at the edge, all of one hue, in OKLCH"""
    out = []
    for k in range(n - 1):
        t = k / (n - 1)
        out.append((round(t, 2), g.lch(l0 + (l1 - l0) * t ** 0.8, c0 * (1 - t) ** 1.1, hue), None))
    out.append((1, tok(theme, "canvas"), None))
    return out


def _alpha_ramp(color, a0, n=6):
    return [(round(k / (n - 1), 2), color, round(a0 * (1 - k / (n - 1)) ** 1.6, 3)) for k in range(n)]


def _grain(op):
    return ('<filter id="n" x="0" y="0" width="100%" height="100%"><feTurbulence type="fractalNoise" baseFrequency="0.85" numOctaves="2" seed="7"/>'
            f'<feColorMatrix values="0 0 0 0 0.5  0 0 0 0 0.5  0 0 0 0 0.5  0 0 0 {op} 0"/></filter>'
            f'<rect width="{W}" height="{H}" filter="url(#n)"/>')


def _dusk(theme):
    dark = theme == "dark"
    deep = _ramp(theme, 280, 0.38 if dark else 0.90, 0.095 if dark else 0.045, 0.165 if dark else 0.955)
    faint = g.lch(0.30, 0.035, 280) if dark else g.lch(0.925, 0.02, 280)
    out = ["<defs>",
           f'<radialGradient id="i" gradientUnits="userSpaceOnUse" cx="1250" cy="960" r="1150">{_stops(deep)}</radialGradient>',
           f'<radialGradient id="c" gradientUnits="userSpaceOnUse" cx="230" cy="20" r="800">{_stops(_alpha_ramp(faint, 0.6 if dark else 0.7))}</radialGradient>',
           "</defs>",
           f'<rect width="{W}" height="{H}" fill="url(#i)"/>', f'<rect width="{W}" height="{H}" fill="url(#c)"/>',
           _grain(0.06 if dark else 0.045)]
    return "\n".join(out) + "\n"


def _layers(theme):
    dark = theme == "dark"
    out = []
    n = 5
    for k in range(n):
        t = k / (n - 1)
        # back to front: the darkest first in the dark theme, the palest first in the light one;
        # one hue, stepped lightness and chroma
        col = g.lch(0.215 + 0.17 * t, 0.012 + 0.058 * t, 280) if dark else g.lch(0.925 - 0.16 * t, 0.010 + 0.05 * t, 280)
        base = 470 + k * 118
        amp = 62 - k * 6
        ph = 0.9 + k * 1.15
        pts = []
        for x in range(-20, W + 21, 20):
            y = base + amp * math.sin(x * 0.0034 + ph) + amp * 0.45 * math.sin(x * 0.0087 + ph * 1.6)
            pts.append(f"{x} {y:.1f}")
        out.append(f'<path d="M{" L".join(pts)} L{W + 20} {H + 20} L-20 {H + 20}Z" fill="{col}"/>')
    return "\n".join(out) + "\n"


_DRAW = {"dusk": _dusk, "layers": _layers}


def wallpaper(name, theme):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}">\n'
            f'<!-- quarkos wallpaper "{name}", {theme} (drawn by design/wallpapers.py from the design tokens) -->\n'
            f'<rect width="{W}" height="{H}" fill="{tok(theme, "canvas")}"/>\n' + _DRAW[name](theme) + "</svg>\n")


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "."
    os.makedirs(out, exist_ok=True)
    for n in NAMES:
        for t in ("dark", "light"):
            open(os.path.join(out, f"{n}-{t}.svg"), "w").write(wallpaper(n, t))
    print("wrote", len(NAMES) * 2, "files to", out)
