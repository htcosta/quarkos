#!/usr/bin/env python3
"""Outlines the wordmark from Inter SemiBold and writes design/wordmark.json: the word `quarkos` in
Inter 600 with -0.025 em of letter spacing, kerned (HarfBuzz), and the `q` monogram. The accent square
that ends the wordmark is drawn by gen-theme.py, because its colour is the theme's.

Needs fontTools and uharfbuzz and the Inter font; the result is committed, so only a change of the
wordmark runs this (the generators never do):
    python3 design/make-wordmark.py /path/to/Inter-SemiBold.ttf
"""
import json
import os
import sys

import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

FONT = sys.argv[1]
WORD = "quarkos"
TRACK = -0.025          # em
tt = TTFont(FONT)
gs = tt.getGlyphSet()
upm = tt["head"].unitsPerEm
blob = hb.Blob.from_file_path(FONT)
face = hb.Face(blob)
font = hb.Font(face)
buf = hb.Buffer()
buf.add_str(WORD)
buf.guess_segment_properties()
hb.shape(font, buf, {"kern": True, "liga": False})
order = tt.getGlyphOrder()
S = 100.0 / upm        # one em is 100 units, so the numbers stay small
x = 0.0
pen = SVGPathPen(None, ntos=lambda v: ("%.2f" % v).rstrip("0").rstrip("."))
for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
    name = order[info.codepoint]
    tp = TransformPen(pen, (S, 0, 0, -S, x + pos.x_offset * S, -pos.y_offset * S))
    gs[name].draw(tp)
    x += pos.x_advance * S + TRACK * 100
path = pen.getCommands()
# the bounding box of the outline, from the glyphs themselves
from fontTools.pens.boundsPen import BoundsPen  # noqa: E402
bp = BoundsPen(None)
x = 0.0
for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
    name = order[info.codepoint]
    gs[name].draw(TransformPen(bp, (S, 0, 0, -S, x + pos.x_offset * S, -pos.y_offset * S)))
    x += pos.x_advance * S + TRACK * 100
bbox = [round(v, 2) for v in bp.bounds]
# the monogram: the glyph q alone, centred in a 128 square
qn = tt.getBestCmap()[ord("q")]
qp = SVGPathPen(gs, ntos=lambda v: ("%.2f" % v).rstrip("0").rstrip("."))
gs[qn].draw(TransformPen(qp, (S, 0, 0, -S, 0, 0)))
qb = BoundsPen(gs)
gs[qn].draw(TransformPen(qb, (S, 0, 0, -S, 0, 0)))
qx0, qy0, qx1, qy1 = qb.bounds
SQ = 128
sc = 0.62 * SQ / (qy1 - qy0) if False else 70.0 / (qx1 - qx0)
tx = (SQ - (qx1 - qx0) * sc) / 2 - qx0 * sc
ty = (SQ - (qy1 - qy0) * sc) / 2 - qy0 * sc
out = {"wordmark_path": path, "bbox": bbox, "cap": round(-bbox[1], 2), "x": 0, "adv": round(x, 2),
       "q_path": qp.getCommands(), "q_bbox": [round(v, 2) for v in qb.bounds],
       "mono": {"tx": round(tx, 2), "ty": round(ty, 2), "s": round(sc, 4), "S": SQ},
       "dot": {"size": 17, "gap": 7}}
here = os.path.dirname(os.path.abspath(__file__))
json.dump(out, open(os.path.join(here, "wordmark.json"), "w"), indent=1)
print("wordmark", bbox, "advance", out["adv"])
