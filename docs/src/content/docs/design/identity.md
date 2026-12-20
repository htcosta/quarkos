---
title: "Identity"
description: "The quarkos look: warm grounds, one iris accent, Inter and JetBrains Mono, and the rule that every text colour is measured."
---

The design system is code. One file, `design/iris.py`, defines the palette. One generator, `design/gen-theme.py`, writes the theme files of the image and the stylesheet of this site from it, and two more generators cover the rest of the desktop ([Generators](/design/generators/)). Nothing is copied by hand, so the desktop and the documentation cannot drift apart.

## The idea

Warm and quiet. The grounds are the brown-black of the dark theme and the paper of the light theme, taken from the Monnad Design System. The accent is **iris**, a blue-violet, and it is the only vivid colour: the second accent is a pale tint of iris, not another hue, and the terminal and status colours are dusty tones (low chroma) that stay out of the way, so a screen full of output stays calm.

The wallpapers are the same idea drawn: the ground and shades of iris, nothing else. There are four (dusk, layers, dunes and contours), each in a dark and a light version, drawn at about half the strength of the accent so that the iris stays where it matters. The dark ones are the wallpapers of the image, behind both themes. See [Look](/use/look/).

## The wordmark

The name is always lower case, `quarkos`, set in Inter Bold with tight spacing and stored as an outline (`design/wordmark.json`), so it looks the same everywhere without the font. The monogram is the `q` on an iris square.

<div class="q-brand">
  <img src="/wordmark-sand.svg" alt="quarkos wordmark, light on dark" class="q-brand-dark" height="40">
  <img src="/wordmark-ink.svg" alt="quarkos wordmark, dark on light" class="q-brand-light" height="40">
  <img src="/monogram.svg" alt="quarkos monogram" width="64" height="64">
</div>

## Type

| Use | Face |
|---|---|
| Interface and prose | **Inter** (the greeter, the bar and the boot screen use it too) |
| Code and the terminal | **JetBrains Mono** (JetBrainsMono Nerd Font Mono in Alacritty) |

Inter is a Fedora package. The Nerd Font build of JetBrains Mono is a pinned, checksum-verified download made by `build_files/build.sh`, because Fedora packages only the plain face.

## The contrast rule

Every text colour is fitted so it clears 4.5:1 on every ground it can sit on, in both themes. The terminal colours, which carry syntax and status, are held higher: 7:1 on the canvas and 4.5:1 on the selection colour behind a selected line (the light theme's are fitted to 5.5:1 on that selection, because dusty colours at the bare 4.5:1 were hard to read in a light terminal). `python3 design/iris.py` prints the report and lists any pair that fails. Colours are chosen in OKLCH, where equal steps look equal, and moved away from the ground until the ratio is met. A new colour cannot be added by eye and quietly fail.

Readable is not enough: the seven terminal colours must also be distinguishable. They differ in hue, and no two are closer than about 5 apart (OKLab distance x100) in either theme. They are dusty tones on purpose; a palette where every colour has the same lightness and no chroma passes the contrast report and is still unreadable as syntax and diff colours.

Lines are not text. Boxes, rules and separators use their own token, `rule` (dark `#3F3C37`, light `#CFCAC1`, about 1.4 to 1.7:1 on the ground), far quieter than the muted text colour.

## Where the tokens go

The same tokens become the colours of the boot screen and the greeter, the wallpaper, sway and waybar, mako, the lock screen, Alacritty, Helix, btop, Atuin, the starship prompt, fzf, eza, the GTK file chooser, Brave's theme and this site. [Generators](/design/generators/) lists the file each one writes.

<style>
.q-brand { display: flex; gap: 2rem; align-items: center; flex-wrap: wrap; padding: 1.5rem; border: 1px solid var(--q-line); border-radius: var(--q-radius); background: var(--q-window); }
.q-brand-light { display: none; }
:root[data-theme='light'] .q-brand-dark { display: none; }
:root[data-theme='light'] .q-brand-light { display: block; }
</style>
