#!/usr/bin/env python3
"""Runs every generator for every theme of design/themes (the themes of the image), one process each, so that
a generator never sees the tokens of two themes. Run from the repo root: python3 design/gen-all.py [NAME ...]
(the names of the themes to generate, all of them by default). Afterwards: python3 design/palette.py NAME
prints the contrast report of a theme."""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import palette  # noqa: E402

names = sys.argv[1:] or palette.shipped()
for name in names:
    env = dict(os.environ, QUARKOS_THEME=name)
    env.pop("QUARKOS_OUT", None)
    for gen in ("gen-theme", "gen-desktop", "gen-gtk", "gen-brave", "gen-brave-search"):
        subprocess.run([sys.executable, os.path.join(HERE, gen + ".py")], env=env, check=True, stdout=subprocess.DEVNULL)
    print("generated", name)
