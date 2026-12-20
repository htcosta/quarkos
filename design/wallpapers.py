"""quarkos wallpapers: every picture is drawn from the design tokens (design/iris.py), one SVG per theme, deterministic (no random numbers; the grain is an SVG filter with a fixed seed)

A wallpaper has to stay quiet: windows and the bar sit on it, and iris is already everywhere else on the desktop. So they use one hue only, at about half the chroma of the accent: grey-violet tones, with the shape carried by light and dark more than by colour. The gradients are sampled in OKLCH (stops written out), because an SVG gradient between two colours goes through grey in sRGB.

The dark pictures are the ones the image uses, for both themes (the desktop, the lock screen and the login screen read the same one); the light pictures are made too, for anyone who prefers them (quarkos-wallpaper set NAME light).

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
HUE = 280

NAMES = ["dusk", "layers", "dunes", "contours"]
DESCRIPTIONS = {
    "dusk": "Dusk: a grey-violet field rising from the lower right and a fainter one at the top left, with fine grain.",
    "layers": "Layers: five flat waves in stepped shades of grey-violet, darkest at the back in the dark theme and palest in the light one.",
    "dunes": "Dunes: five smooth ridges with a lit edge, hazy far away and deep near, under a low glow.",
    "contours": "Contours: the map lines of a soft landscape, drawn in a quiet grey-violet.",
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


def _radial(id_, cx, cy, r, pairs):
    return f'<radialGradient id="{id_}" gradientUnits="userSpaceOnUse" cx="{cx}" cy="{cy}" r="{r}">{_stops(pairs)}</radialGradient>'


def _dusk(theme):
    dark = theme == "dark"
    deep = _ramp(theme, HUE, 0.36 if dark else 0.83, 0.050 if dark else 0.040, 0.165 if dark else 0.955)
    faint = g.lch(0.28, 0.022, HUE) if dark else g.lch(0.915, 0.018, HUE)
    out = ["<defs>",
           _radial("i", 1250, 960, 1150, deep),
           _radial("c", 230, 20, 800, _alpha_ramp(faint, 0.6 if dark else 0.8)),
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
        # one hue, stepped lightness and a little chroma
        col = g.lch(0.215 + 0.17 * t, 0.008 + 0.028 * t, HUE) if dark else g.lch(0.935 - 0.17 * t, 0.008 + 0.026 * t, HUE)
        base = 470 + k * 118
        amp = 62 - k * 6
        ph = 0.9 + k * 1.15
        pts = []
        for x in range(-20, W + 21, 20):
            y = base + amp * math.sin(x * 0.0034 + ph) + amp * 0.45 * math.sin(x * 0.0087 + ph * 1.6)
            pts.append(f"{x} {y:.1f}")
        out.append(f'<path d="M{" L".join(pts)} L{W + 20} {H + 20} L-20 {H + 20}Z" fill="{col}"/>')
    return "\n".join(out) + "\n"


def _dunes(theme):
    dark = theme == "dark"
    defs = []
    shapes = []
    glow = g.lch(0.42, 0.07, HUE) if dark else g.lch(0.85, 0.05, HUE)
    defs.append(_radial("h", 1050, 430, 900,
                        [(round(k / 7, 2), glow, round((1.0 if dark else 0.95) * (1 - k / 7) ** 1.2, 3)) for k in range(8)]))
    n = 5
    for k in range(n):
        t = k / (n - 1)
        far = 1 - t
        top = g.lch(0.29 + 0.10 * far, 0.045, HUE) if dark else g.lch(0.895 - 0.13 * t, 0.030 + 0.025 * t, HUE)
        bot = g.lch(0.16 + 0.04 * far, 0.022, HUE) if dark else g.lch(0.86 - 0.15 * t, 0.026 + 0.024 * t, HUE)
        defs.append(f'<linearGradient id="d{k}" x1="0" y1="0" x2="0" y2="1">'
                    f'<stop offset="0" stop-color="{top}"/><stop offset="1" stop-color="{bot}"/></linearGradient>')
        base = 430 + k * 125
        amp = 90 - k * 8
        ph = 0.7 + k * 1.7
        pts = []
        for x in range(-20, W + 21, 20):
            y = base + amp * math.sin(x * 0.0029 + ph) + amp * 0.35 * math.sin(x * 0.0071 + ph * 1.3)
            pts.append(f"{x} {y:.1f}")
        edge = "M" + " L".join(pts)
        # the ridge, and a thin lit edge on its top
        shapes.append(f'<path d="{edge} L{W + 20} {H + 20} L-20 {H + 20}Z" fill="url(#d{k})"/>'
                      f'<path d="{edge}" fill="none" stroke="{g.lch(0.62 if dark else 0.97, 0.04, HUE)}" stroke-width="1.4" opacity="{0.26 if dark else 0.7}"/>')
    return ("<defs>" + "".join(defs) + "</defs>" + f'<rect width="{W}" height="{H}" fill="url(#h)"/>\n'
            + "\n".join(shapes) + "\n" + _grain(0.06 if dark else 0.04) + "\n")


def _contour_paths():
    """The isolines of a smooth field (a few soft hills), by marching squares, as polylines: two lists of
    path data, the thin lines and every fifth, thicker one."""
    peaks = [(1150, 700, 520, 1.0), (350, 250, 420, 0.7), (900, 150, 300, 0.4), (1500, 180, 260, 0.45)]

    def f(x, y):
        v = 0.0
        for px, py, s, a in peaks:
            v += a * math.exp(-((x - px) ** 2 + (y - py) ** 2) / (2 * s * s))
        return v + 0.04 * math.sin(x * 0.006 + y * 0.004)

    cs = 8
    nx, ny = W // cs + 1, H // cs + 1
    grid = [[f(i * cs, j * cs) for i in range(nx)] for j in range(ny)]
    thin, thick = [], []
    for li in range(25):
        lv = 0.05 * (li + 1)
        segs = []
        for j in range(ny - 1):
            for i in range(nx - 1):
                a, b, c, e = grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]
                idx = (a > lv) * 8 + (b > lv) * 4 + (c > lv) * 2 + (e > lv) * 1
                if idx in (0, 15):
                    continue
                x0, y0 = i * cs, j * cs
                pt = {"t": (round(x0 + cs * (lv - a) / (b - a), 1), y0),
                      "r": (x0 + cs, round(y0 + cs * (lv - b) / (c - b), 1)),
                      "b": (round(x0 + cs * (lv - e) / (c - e), 1), y0 + cs),
                      "l": (x0, round(y0 + cs * (lv - a) / (e - a), 1))}
                table = {1: ["lb"], 2: ["br"], 3: ["lr"], 4: ["tr"], 5: ["tl", "br"], 6: ["tb"], 7: ["tl"], 8: ["tl"],
                         9: ["tb"], 10: ["tr", "lb"], 11: ["tr"], 12: ["lr"], 13: ["br"], 14: ["lb"]}
                for s in table[idx]:
                    segs.append((pt[s[0]], pt[s[1]]))
        # join the segments that share an end point into polylines
        ends = {}
        for n_, (p, q) in enumerate(segs):
            ends.setdefault(p, []).append(n_)
            ends.setdefault(q, []).append(n_)
        used = [False] * len(segs)
        data = []
        for n_ in range(len(segs)):
            if used[n_]:
                continue
            used[n_] = True
            chain = [segs[n_][0], segs[n_][1]]
            for forward in (True, False):
                while True:
                    tip = chain[-1] if forward else chain[0]
                    nxt = next((m for m in ends.get(tip, ()) if not used[m]), None)
                    if nxt is None:
                        break
                    used[nxt] = True
                    p, q = segs[nxt]
                    other = q if p == tip else p
                    if forward:
                        chain.append(other)
                    else:
                        chain.insert(0, other)
            data.append("M" + "L".join(f"{x:g} {y:g}" for x, y in chain))
        (thick if li % 5 == 4 else thin).append("".join(data))
    return "".join(thin), "".join(thick)


def _contours(theme):
    dark = theme == "dark"
    thin, thick = _contour_paths()
    line = g.lch(0.62, 0.06, HUE) if dark else g.lch(0.52, 0.07, HUE)
    bloom = _alpha_ramp(g.lch(0.30, 0.04, HUE) if dark else g.lch(0.89, 0.035, HUE), 1.0, 7)
    return ("<defs>" + _radial("b", 1150, 700, 900, bloom) + "</defs>\n"
            f'<rect width="{W}" height="{H}" fill="url(#b)"/>\n'
            f'<path d="{thin}" stroke="{line}" stroke-width="1" fill="none" stroke-linecap="round" stroke-linejoin="round" opacity="{0.30 if dark else 0.38}"/>\n'
            f'<path d="{thick}" stroke="{line}" stroke-width="1.8" fill="none" stroke-linecap="round" stroke-linejoin="round" opacity="{0.55 if dark else 0.62}"/>\n'
            + _grain(0.05 if dark else 0.035) + "\n")


_DRAW = {"dusk": _dusk, "layers": _layers, "dunes": _dunes, "contours": _contours}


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
