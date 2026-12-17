#!/usr/bin/env python3
"""Draws the pictures of the quarkos Plymouth theme (the script theme quarkos.script lays them out) with rsvg-convert.

The boot splash is the wordmark with a clay segment sweeping across a hairline track below it. The theme
plays 36 "throbber" frames; every frame already contains the wordmark, so nothing else has to line up with it.
Sizes (1x; the script doubles them on a tall panel): entry 305x44, bullet 10x10.
Colors are the dark-theme tokens of design/earth.py. Usage: render-plymouth.py <theme dir>
"""
import re
import subprocess
import sys

OUT = sys.argv[1]
FRAMES = 36
LINE_STRONG = "#5a5248"
ACCENT = "#e88855"
TEXT = "#ede4d3"
FIELD = "#1b1815"
WORDMARK = open("/usr/share/quarkos/quarkos-wordmark-sand.svg").read()
PATH = re.search(r' d="([^"]+)"', WORDMARK).group(1)
VIEWBOX = [float(x) for x in re.search(r'viewBox="([^"]+)"', WORDMARK).group(1).split()]


def render(svg, name, width=None, height=None):
    cmd = ["rsvg-convert"]
    if width:
        cmd += ["-w", str(width), "-h", str(height)]
    cmd += ["-o", f"{OUT}/{name}", "/dev/stdin"]
    subprocess.run(cmd, input=svg.encode(), check=True)


# One frame: 300 x 120 px at 2x of the logical size, wordmark 240 wide, track 140 wide, segment 48
# wide.
FW, FH = 300, 120
WM_W = 240
scale = WM_W / VIEWBOX[2]
wm_h = VIEWBOX[3] * scale
wm_x = (FW - WM_W) / 2 - VIEWBOX[0] * scale
wm_y = 6 - VIEWBOX[1] * scale
TRACK_W, SEG_W, TRACK_Y = 140, 48, 6 + wm_h + 28
TRACK_X = (FW - TRACK_W) / 2


def frame(i):
    # the segment moves from fully left of the track to fully right of it, clipped to the track
    pos = -SEG_W + (TRACK_W + SEG_W) * i / FRAMES
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{FW}" height="{FH}" viewBox="0 0 {FW} {FH}">
  <defs><clipPath id="t"><rect x="{TRACK_X}" y="{TRACK_Y:.1f}" width="{TRACK_W}" height="2" rx="1"/></clipPath></defs>
  <path transform="translate({wm_x:.2f} {wm_y:.2f}) scale({scale:.4f})" fill="{TEXT}" d="{PATH}"/>
  <rect x="{TRACK_X}" y="{TRACK_Y:.1f}" width="{TRACK_W}" height="2" rx="1" fill="{LINE_STRONG}"/>
  <g clip-path="url(#t)"><rect x="{TRACK_X + pos:.2f}" y="{TRACK_Y:.1f}" width="{SEG_W}" height="2" fill="{ACCENT}"/></g>
</svg>"""


for i in range(FRAMES):
    render(frame(i), f"throbber-{i + 1:04d}.png")

# The input box is the greeter's field (etc/greetd/greeter.css, entry): the field fill, a square 1
# px border, the clay border while it has the focus (it always has here).
render(f"""<svg xmlns="http://www.w3.org/2000/svg" width="305" height="44" viewBox="0 0 305 44">
  <rect x="0.5" y="0.5" width="304" height="43" fill="{FIELD}" stroke="{ACCENT}" stroke-width="1"/>
</svg>""", "entry.png")

render(f"""<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10" viewBox="0 0 10 10"><circle cx="5" cy="5" r="5" fill="{TEXT}"/></svg>""", "bullet.png")

