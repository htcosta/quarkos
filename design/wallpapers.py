"""quarkos wallpapers: six pictures drawn from the design tokens of a theme (design/palette.py), dark and light, deterministic (no
random numbers; the grain is an SVG filter with a fixed seed). Every wallpaper is neutral lines and shapes in the text colour of
the theme on its ground, with the one accent in one line or one glow, so the same drawing is iris in the iris theme and orange in
the signal theme. The dark pictures sit on the canvas, the light ones on a ground a step darker than the windows, so a window
never merges with the wallpaper.

    wallpaper(name, theme_mode) -> SVG text (viewBox 1600 x 1000, 16:10, scaled to fill the screen)

    python3 design/wallpapers.py OUTDIR [THEME]    writes NAME-dark.svg and NAME-light.svg of every wallpaper

NAMES lists the wallpapers; DESCRIPTIONS says what each one is. The image build and quarkos theme add render these to PNG.
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import palette as g  # noqa: E402

W, H = 1600, 1000

NAMES = ["haze", "contours", "layers", "silk", "veil", "shock"]
DESCRIPTIONS = {
    "haze": "Haze: a soft light with a faint accent bloom in it and darker edges, with fine grain. The calmest.",
    "contours": "Contours: the map lines of a soft landscape, one contour in the accent colour.",
    "layers": "Layers: five flat waves in stepped neutrals, the crest of one in the accent colour.",
    "silk": "Silk: a ribbon of fine smooth curves that twist as they cross, one curve in the accent colour.",
    "veil": "Veil: seven overlapping flat translucent folds with a fine edge each, one edge in the accent colour.",
    "shock": "Shock: shells of small dots expanding from a point, thinning and shrinking outward, with gaps where the blast was weak.",
}
GRAIN = ('<filter id="n" x="0" y="0" width="100%" height="100%"><feTurbulence type="fractalNoise" baseFrequency="0.85" numOctaves="2" seed="7"/>'
         '<feColorMatrix values="0 0 0 0 0.5  0 0 0 0 0.5  0 0 0 0 0.5  0 0 0 {op} 0"/></filter>')
OPEN = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}">'


def _split(theme):
    """(mode, canvas-like ground, ink, accent) of a theme mode such as dark or light"""
    return (theme == "dark", g.val(theme, "ground"), g.val(theme, "text"), g.val(theme, "accent-solid"))


def _contour_paths():
    """The isolines of a smooth field (a few soft hills), by marching squares, as polylines: one path
    data string per level."""
    peaks = [(1150, 700, 520, 1.0), (350, 250, 420, 0.7), (900, 150, 300, 0.4), (1500, 180, 260, 0.45)]

    def f(x, y):
        v = 0.0
        for px, py, s, a in peaks:
            v += a * math.exp(-((x - px) ** 2 + (y - py) ** 2) / (2 * s * s))
        return v + 0.04 * math.sin(x * 0.006 + y * 0.004)

    cs = 8
    nx, ny = W // cs + 1, H // cs + 1
    grid = [[f(i * cs, j * cs) for i in range(nx)] for j in range(ny)]
    levels = []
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
        levels.append("".join(data))
    return levels




def contours(theme):
    dark, cv, tx, ac = _split(theme)
    win = g.val(theme, "window")
    out = [f'{OPEN}<defs><radialGradient id="b" gradientUnits="userSpaceOnUse" cx="1150" cy="700" r="700"><stop offset="0" stop-color="{win}"/>'
           f'<stop offset="1" stop-color="{cv}"/></radialGradient></defs><rect width="{W}" height="{H}" fill="{cv}"/>'
           f'<rect width="{W}" height="{H}" fill="url(#b)"/>']
    levels = _contour_paths()
    for i, d in enumerate(levels):
        if i != 13:
            out.append(f'<path d="{d}" stroke="{tx}" stroke-width="1" fill="none" stroke-linecap="round" stroke-linejoin="round" opacity="0.16"/>')
    out.append(f'<path d="{levels[13]}" stroke="{ac}" stroke-width="2.1" fill="none" stroke-linecap="round" stroke-linejoin="round" opacity="0.92"/>')
    out.append("</svg>")
    return "".join(out)


def layers(theme):
    dark, cv, tx, ac = _split(theme)
    out = [f'{OPEN}<rect width="{W}" height="{H}" fill="{cv}"/>']
    for k in range(5):
        col = g.mix(tx, cv, (0.04 + 0.045 * k) * 0.84) if dark else g.mix(tx, cv, 0.03 + 0.04 * k)
        base = 470 + k * 118
        amp = 62 - k * 6
        ph = 0.9 + k * 1.15
        pts = []
        for x in range(-20, W + 21, 20):
            y = base + amp * math.sin(x * 0.0034 + ph) + amp * 0.45 * math.sin(x * 0.0087 + ph * 1.6)
            pts.append(f"{x} {y:.1f}")
        d = "M" + " L".join(pts)
        out.append(f'<path d="{d} L{W + 20} {H + 20} L-20 {H + 20}Z" fill="{col}"/>')
        if k == 2:
            out.append(f'<path d="{d}" fill="none" stroke="{ac}" stroke-width="2" opacity="0.9"/>')
    out.append("</svg>")
    return "".join(out)


def haze(theme):
    """soft light, a faint accent bloom inside it, darker edges (a vignette) and grain"""
    dark, cv, tx, ac = _split(theme)
    glow = g.mix(tx, cv, 0.07) if dark else g.mix("#FFFFFF", cv, 0.52)
    edge = "#000000" if dark else g.mix(tx, cv, 0.5)
    vig = 0.30 if dark else 0.054
    bloom = 0.10 if dark else 0.04
    return (f'{OPEN}<defs>'
            f'<radialGradient id="g" gradientUnits="userSpaceOnUse" cx="1050" cy="560" r="1050"><stop offset="0" stop-color="{glow}"/><stop offset="1" stop-color="{cv}"/></radialGradient>'
            f'<radialGradient id="b" gradientUnits="userSpaceOnUse" cx="1100" cy="600" r="620"><stop offset="0" stop-color="{ac}" stop-opacity="{bloom}"/>'
            f'<stop offset="0.55" stop-color="{ac}" stop-opacity="{bloom * 0.35:.3f}"/><stop offset="1" stop-color="{ac}" stop-opacity="0"/></radialGradient>'
            f'<radialGradient id="v" gradientUnits="userSpaceOnUse" cx="900" cy="520" r="1100"><stop offset="0.55" stop-color="{edge}" stop-opacity="0"/>'
            f'<stop offset="1" stop-color="{edge}" stop-opacity="{vig}"/></radialGradient>'
            + GRAIN.format(op=0.035) + '</defs>'
            f'<rect width="{W}" height="{H}" fill="{cv}"/><rect width="{W}" height="{H}" fill="url(#g)"/>'
            f'<rect width="{W}" height="{H}" fill="url(#b)"/><rect width="{W}" height="{H}" fill="url(#v)"/>'
            f'<rect width="{W}" height="{H}" filter="url(#n)"/></svg>')


def silk(theme):
    dark, cv, tx, ac = _split(theme)
    out = [f'{OPEN}<rect width="{W}" height="{H}" fill="{cv}"/><g fill="none" stroke="{tx}" stroke-width="1" opacity="0.18">']
    n = 46
    accent_d = None
    for i in range(n + 1):
        t = i / n
        pts = []
        for x in range(-20, W + 21, 10):
            a = 360 + 110 * math.sin(x * 0.0038 + 0.5) + 46 * math.sin(x * 0.011)
            b = 650 + 150 * math.sin(x * 0.0033 + 2.0)
            twist = 46 * math.sin(x * 0.0075 + t * 5.5) * math.sin(math.pi * t)
            pts.append(f"{x} {a + (b - a) * t + twist:.1f}")
        d = "M" + " L".join(pts)
        if i == 23:
            accent_d = d
        else:
            out.append(f'<path d="{d}"/>')
    out.append(f'</g><path d="{accent_d}" fill="none" stroke="{ac}" stroke-width="1.8" opacity="0.9"/></svg>')
    return "".join(out)


def veil(theme):
    dark, cv, tx, ac = _split(theme)
    out = [f'{OPEN}<rect width="{W}" height="{H}" fill="{cv}"/>']
    accent_d = None
    for i in range(7):
        y0 = 180 + i * 95
        d = f"M-60 {y0} C380 {y0 - 220 + i * 25} 800 {y0 + 330 - i * 20} 1180 {y0 + 40} S1560 {y0 - 160} 1700 {y0 + 120}"
        out.append(f'<path d="{d} L1700 1100 L-60 1100Z" fill="{tx}" opacity="0.016"/>')
        out.append(f'<path d="{d}" fill="none" stroke="{tx}" stroke-width="1" opacity="0.14"/>')
        if i == 3:
            accent_d = d
    out.append(f'<path d="{accent_d}" fill="none" stroke="{ac}" stroke-width="1.9" opacity="0.9"/></svg>')
    return "".join(out)


def _lcg(seed):
    state = [seed]

    def rnd():
        state[0] = (state[0] * 1103515245 + 12345) % 2147483648
        return state[0] / 2147483648
    return rnd


_GLOW = ('<filter id="g1" x="-60%" y="-60%" width="220%" height="220%"><feGaussianBlur stdDeviation="5"/></filter>'
         '<filter id="g2" x="-100%" y="-100%" width="300%" height="300%"><feGaussianBlur stdDeviation="22"/></filter>')


def shock(theme):
    dark, cv, tx, ac = _split(theme)
    deep = g.mix(ac, cv, 0.50)
    pale = g.mix(tx, cv, 0.70)
    rnd = _lcg(11)
    cx, cyy = 980, 500
    buckets = {"pale": [], "ac": [], "deep": []}
    r = 48.0
    for k in range(1, 19):
        r *= 1.15
        n = int(2 * math.pi * r / (7 + k * 0.5))
        for i in range(n):
            a = i / n * 2 * math.pi + (rnd() - 0.5) * 0.02
            keep = 0.55 + 0.45 * math.cos(2 * (a - 0.5)) ** 2 + 0.2 * math.sin(a * 3 + k)
            if rnd() > keep:
                continue
            rr = r + (rnd() - 0.5) * 7
            f = k / 18
            rad = 3.3 * (1 - f) + 1.1
            op = 0.36 + 0.62 * (1 - f) ** 0.8
            key = "pale" if k < 4 else ("ac" if k < 13 else "deep")
            buckets[key].append(f'<circle cx="{cx + rr * math.cos(a):.0f}" cy="{cyy + rr * math.sin(a):.0f}" r="{rad:.1f}" opacity="{op:.2f}"/>')
    out = [f'{OPEN}<defs>{_GLOW}</defs><rect width="{W}" height="{H}" fill="{cv}"/>'
           f'<circle cx="{cx}" cy="{cyy}" r="70" fill="{ac}" opacity="0.3" filter="url(#g2)"/>']
    for key, col in (("deep", deep), ("ac", ac), ("pale", pale)):
        dots = "".join(buckets[key])
        out.append(f'<g fill="{col}" opacity="0.4" filter="url(#g1)">{dots}</g><g fill="{col}">{dots}</g>')
    out.append("</svg>")
    return "".join(out)


_DRAW = {"haze": haze, "contours": contours, "layers": layers, "silk": silk, "veil": veil, "shock": shock}


def wallpaper(name, theme):
    return _DRAW[name](theme) + "\n"


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "."
    if len(sys.argv) > 2:
        g.use(sys.argv[2])
    os.makedirs(out, exist_ok=True)
    for n in NAMES:
        for t in ("dark", "light"):
            open(os.path.join(out, f"{n}-{t}.svg"), "w").write(wallpaper(n, t))
    print("wrote", len(NAMES) * 2, "files to", out)
