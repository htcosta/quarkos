#!/usr/bin/env python3
"""Draws the pictures of the quarkos Plymouth theme (the script theme quarkos.script lays them out) with rsvg-convert, and puts
the colours of the theme into the script.

The boot splash is the wordmark with an accent segment sweeping across a hairline track below it. The theme plays 36 "throbber"
frames; every frame already contains the wordmark, so nothing else has to line up with it. The unlock screen keeps the wordmark
where it is and adds a line for the field, a square per typed character and a caret.
Sizes (1x; the script doubles them on a tall panel): field 305x40, square 8x8, caret 2x20.
Colours: the tokens of one theme and mode (/usr/share/quarkos/themes/NAME/tokens.json), the theme and the look of the image
(dark by default). Usage: render-plymouth.py <theme dir> [THEME [MODE]]
"""
import json
import re
import subprocess
import sys

OUT = sys.argv[1]
THEME = sys.argv[2] if len(sys.argv) > 2 else "iris"
MODE = sys.argv[3] if len(sys.argv) > 3 else "dark"
FRAMES = 36
TOK = json.load(open(f"/usr/share/quarkos/themes/{THEME}/tokens.json"))[MODE]
LINE_STRONG = TOK["line-strong"]
ACCENT = TOK["accent-solid"]
TEXT = TOK["text"]
WORDMARK = open(f"/usr/share/quarkos/themes/{THEME}/{MODE}/wordmark.svg").read()
PATHS = re.findall(r"<(?:path|rect)[^>]*/>", WORDMARK)
VIEWBOX = [float(x) for x in re.search(r'viewBox="([^"]+)"', WORDMARK).group(1).split()]


def render(svg, name, width=None, height=None):
    cmd = ["rsvg-convert"]
    if width:
        cmd += ["-w", str(width), "-h", str(height)]
    cmd += ["-o", f"{OUT}/{name}", "/dev/stdin"]
    subprocess.run(cmd, input=svg.encode(), check=True)


# One frame: 300 x 120 px, the wordmark 224 wide (the word and the accent square), the track 240
# wide, the segment 64 wide.
FW, FH = 300, 120
WM_W = 224
scale = WM_W / VIEWBOX[2]
wm_h = VIEWBOX[3] * scale
wm_x = (FW - WM_W) / 2 - VIEWBOX[0] * scale
wm_y = 6 - VIEWBOX[1] * scale
# where the middle of the word is in the picture: halfway between the baseline and the top of the
# tallest letter
WM_CY = wm_y - 36.4 * scale
TRACK_W, SEG_W = 240, 64
TRACK_Y = round(WM_CY + 62)
TRACK_X = (FW - TRACK_W) / 2
# the wordmark as the group the frames and the picture of the unlock screen share
WM = f'<g transform="translate({wm_x:.2f} {wm_y:.2f}) scale({scale:.4f})">{"".join(PATHS)}</g>'


def frame(i):
    # the segment moves from fully left of the track to fully right of it, clipped to the track
    pos = -SEG_W + (TRACK_W + SEG_W) * i / FRAMES
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{FW}" height="{FH}" viewBox="0 0 {FW} {FH}">
  <defs><clipPath id="t"><rect x="{TRACK_X}" y="{TRACK_Y - 1}" width="{TRACK_W}" height="3"/></clipPath></defs>
  {WM}
  <rect x="{TRACK_X}" y="{TRACK_Y}" width="{TRACK_W}" height="1" fill="{LINE_STRONG}"/>
  <g clip-path="url(#t)"><rect x="{TRACK_X + pos:.2f}" y="{TRACK_Y - 1}" width="{SEG_W}" height="3" fill="{ACCENT}"/></g>
</svg>"""


for i in range(FRAMES):
    render(frame(i), f"throbber-{i + 1:04d}.png")
render(f'<svg xmlns="http://www.w3.org/2000/svg" width="{FW}" height="{FH}" viewBox="0 0 {FW} {FH}">{WM}</svg>', "wordmark.png")

# The field of the unlock screen is the field of the login screen: a line, nothing else.
render(f"""<svg xmlns="http://www.w3.org/2000/svg" width="305" height="40" viewBox="0 0 305 40">
  <rect x="0" y="39" width="305" height="1" fill="{LINE_STRONG}"/>
</svg>""", "entry.png")
render(f"""<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8" viewBox="0 0 8 8"><rect width="8" height="8" fill="{TEXT}"/></svg>""", "bullet.png")
render(f"""<svg xmlns="http://www.w3.org/2000/svg" width="2" height="20" viewBox="0 0 2 20"><rect width="2" height="20" fill="{ACCENT}"/></svg>""", "caret.png")

# the colours of the script (Plymouth takes 0 to 1 for each channel)
rgb = lambda h: ", ".join(f"{int(h[i:i + 2], 16) / 255:.3f}" for i in (1, 3, 5))  # noqa: E731
path = f"{OUT}/quarkos.script"
script = open(path).read()
for key, val in (("CANVAS", rgb(TOK["ground"])), ("MUTED", rgb(TOK["text-muted"])), ("ERROR", rgb(TOK["error"])),
                 ("TEXT", rgb(TEXT)), ("WM_CY", f"{WM_CY:.1f}")):
    script = script.replace(f"@{key}@", val)
assert "@" not in re.sub(r"#.*", "", script), "a placeholder of quarkos.script was not replaced"
open(path, "w").write(script)
