"""quarkos wallpapers: every picture is drawn from the design tokens (design/earth.py), one SVG per theme, deterministic (no random numbers).

A wallpaper has to stay quiet: windows, the bar and a centred card sit on it. So the strongest line is a hairline at about the strength of the
contour lines of the first wallpaper, and the accent (clay) is used once, sparingly, in each picture.

    wallpaper(name, theme) -> SVG text (viewBox 1600 x 1000, 16:10, fill-scaled by sway)

NAMES lists the wallpapers; DESCRIPTIONS says what each one is. Used by design/gen-theme.py (the files in the image) and by the design canvas.
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import earth as g  # noqa: E402

W, H = 1600, 1000

NAMES = ["quarkos", "strata", "ridges", "lattice"]
DESCRIPTIONS = {
    "quarkos": "Contours: topographic lines around a hill, every sixth one in clay. The original.",
    "strata": "Strata: layers of rock, each a barely different earth tone, with one clay seam.",
    "ridges": "Ridges: ranges of hills one behind the other, hazier in the distance, in a faint clay haze.",
    "lattice": "Lattice: a fine grid of dots that swells into a soft halftone sphere, with a few clay dots.",
}


# ----------------------------------------------------------------- colour helpers
def _rgb(h):
    h = h.lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)]


def mix(a, b, t):
    """a over b at strength t, as #RRGGBB."""
    x, y = _rgb(a[:7]), _rgb(b[:7])
    return "#" + "".join(f"{round(p * t + q * (1 - t)):02X}" for p, q in zip(x, y))


def tok(theme, k):
    return g.val(theme, k)[:7]


def _hairline(theme):
    """The colour and opacity of the quiet line: the design system's own `line` token (text colour at about 12 percent)."""
    v = g.val(theme, "line")
    return v[:7], int(v[7:9], 16) / 255


# ----------------------------------------------------------------- one-dimensional smooth noise
# from sines (no random numbers)
def _noise(x, seed, octaves=5, base=1.0):
    total, amp, freq, norm = 0.0, 1.0, base, 0.0
    for o in range(octaves):
        total += amp * math.sin(freq * x * 2 * math.pi + seed * 1.7 + o * 2.3 + math.sin(seed * 0.9 + o))
        norm += amp
        amp *= 0.5
        freq *= 2.1
    return total / norm


def _f(v):
    return f"{v:.1f}"


# ----------------------------------------------------------------- 1. contours (the original)
def _contours(theme):
    line, op = _hairline(theme)
    accent = tok(theme, "accent")
    cx, cy, step, n = 1180, 700, 46, 30
    out = ""
    for i in range(1, n + 1):
        pts = []
        for a in range(0, 361, 3):
            t = math.radians(a)
            w = 0.085 * math.sin(2 * t + 0.9 + 0.020 * i) + 0.055 * math.sin(3 * t + 2.1 - 0.015 * i) + 0.028 * math.sin(5 * t + 0.4 + 0.03 * i)
            r = step * i * (1 + w)
            pts.append(f"{cx + r * math.cos(t):.1f},{cy + r * math.sin(t) * 0.82:.1f}")
        idx = i % 6 == 0
        out += (f'<polygon points="{" ".join(pts)}" fill="none" stroke="{accent if idx else line}" '
                f'stroke-width="{2.1 if idx else 1.5}" stroke-opacity="{0.55 if idx else op}" stroke-linejoin="round"/>\n')
    return out


# ----------------------------------------------------------------- 2. strata
def _strata(theme):
    canvas, window, raised, selection = (tok(theme, k) for k in ("canvas", "window", "raised", "selection"))
    accent = tok(theme, "accent")
    line, op = _hairline(theme)
    # from the canvas at the top, step by step to a darker (dark theme: lighter) earth tone at the
    # bottom
    far = mix(raised if theme == "dark" else selection, canvas, 1.0)
    n = 15
    out = ""
    seam = 9  # the clay seam is the edge of this layer
    for i in range(n):
        y0 = 70 + i * 62
        pts = [(x, y0 + 26 * _noise(x / W, i * 1.3 + 0.4, 4, 0.7) + 10 * math.sin(x / 240 + i)) for x in range(-20, W + 41, 20)]
        d = "M" + " L".join(f"{_f(x)},{_f(y)}" for x, y in pts) + f" L{W + 20},{H + 20} L-20,{H + 20} Z"
        out += f'<path d="{d}" fill="{mix(far, canvas, i / (n - 1))}"/>\n'
        edge = "M" + " L".join(f"{_f(x)},{_f(y)}" for x, y in pts)
        if i == seam:
            out += f'<path d="{edge}" fill="none" stroke="{accent}" stroke-width="2" stroke-opacity="0.55"/>\n'
        else:
            out += f'<path d="{edge}" fill="none" stroke="{line}" stroke-width="1.2" stroke-opacity="{op}"/>\n'
    return out


# ----------------------------------------------------------------- 3. ridges
def _ridges(theme):
    canvas, window, raised, selection = (tok(theme, k) for k in ("canvas", "window", "raised", "selection"))
    accent = tok(theme, "accent")
    line, op = _hairline(theme)
    haze = mix(accent, canvas, 0.10 if theme == "dark" else 0.16)
    out = ""
    n = 7
    for i in range(n):
        base = 470 + i * 78
        amp = 70 + i * 9
        pts = [(x, base - amp * (0.5 + 0.5 * _noise(x / W, i * 2.9 + 1.0, 5, 0.9)) - 8 * i) for x in range(-20, W + 41, 16)]
        top = "M" + " L".join(f"{_f(x)},{_f(y)}" for x, y in pts)
        # far ranges are hazy (toward the clay haze), near ranges are the canvas colour itself
        fill = mix(haze, canvas, 1 - i / (n - 1)) if i < n - 1 else canvas
        out += f'<path d="{top} L{W + 20},{H + 20} L-20,{H + 20} Z" fill="{fill}"/>\n'
        out += f'<path d="{top}" fill="none" stroke="{line}" stroke-width="1.3" stroke-opacity="{op + 0.03}"/>\n'
    return out


# ----------------------------------------------------------------- 4. lattice (a halftone sphere)
def _lattice(theme):
    line, _ = _hairline(theme)
    accent = tok(theme, "accent")
    pitch = 40
    fx, fy, rad = 1100, 600, 640
    out = ""
    clay = {(24, 14), (25, 16), (28, 15), (27, 12), (22, 17), (29, 18)}
    for j in range(0, H // pitch + 2):
        for i in range(0, W // pitch + 2):
            x, y = i * pitch + 20, j * pitch + 20
            d = math.hypot((x - fx) / 1.0, (y - fy) / 0.85)
            swell = max(0.0, 1 - d / rad)
            r = 1.1 + 6.2 * swell ** 1.4
            o = 0.16 + 0.42 * swell
            if (i, j) in clay:
                out += f'<circle cx="{x}" cy="{y}" r="{r:.2f}" fill="{accent}" fill-opacity="0.7"/>\n'
            else:
                out += f'<circle cx="{x}" cy="{y}" r="{r:.2f}" fill="{line}" fill-opacity="{o * 0.55:.3f}"/>\n'
    return out


_DRAW = {"quarkos": _contours, "strata": _strata, "ridges": _ridges, "lattice": _lattice}


def wallpaper(name, theme):
    canvas = tok(theme, "canvas")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}">\n'
            f'<!-- quarkos wallpaper "{name}", {theme} (drawn by design/wallpapers.py from the design tokens) -->\n'
            f'<rect width="{W}" height="{H}" fill="{canvas}"/>\n' + _DRAW[name](theme) + '</svg>\n')


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "."
    os.makedirs(out, exist_ok=True)
    for n in NAMES:
        for t in ("dark", "light"):
            open(os.path.join(out, f"{n}-{t}.svg"), "w").write(wallpaper(n, t))
    print("wrote", len(NAMES) * 2, "files to", out)
