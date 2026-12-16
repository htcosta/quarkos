---
title: "Identity"
description: "The quarkos look: earth tones, a clay accent, Inter and JetBrains Mono, and the rule that every text colour is measured."
sidebar:
  order: 10
---

The design system is code. One file, `design/earth.py`, defines the palette; one generator, `design/gen-theme.py`, writes every theme file of the image **and the stylesheet of this site** from it. Nothing is
copied by hand, so the desktop and the documentation cannot drift apart.

## The idea

Warm, quiet and a little geological: the dark theme is a brown-black, not grey; the light theme is paper. The accent is **clay**, a burnt orange, and the second accent is **fig**, a muted violet.
Status colours (sage, ochre, brick, slate) are earthy as well, so a warning never shouts louder than the content.

The wallpapers are the same idea drawn: a flat canvas with quiet hairlines and a little clay. There are four (contours, strata, ridges, lattice), each in a dark and a light version; see [Wallpaper](/guide/using/wallpaper/).

## The wordmark

The name is always lower case, `quarkos`, set in Inter Bold with tight tracking (-0.055em) and drawn as an outline, so it looks the same everywhere without the font. The monogram is the `q` on a clay rounded square.

<div class="q-brand">
  <img src="/wordmark-sand.svg" alt="quarkos wordmark, light on dark" class="q-brand-dark" height="40">
  <img src="/wordmark-ink.svg" alt="quarkos wordmark, dark on light" class="q-brand-light" height="40">
  <img src="/monogram.svg" alt="quarkos monogram" width="64" height="64">
</div>

## Type

| Use | Face |
|---|---|
| Interface and prose | **Inter** (the greeter and the clipboard list use it too) |
| Code and the terminal | **JetBrains Mono** (JetBrainsMono Nerd Font in kitty) |

## The contrast rule

Every text colour is **fitted** so it clears 4.5:1 on every ground it can sit on, in both themes. `python3 design/earth.py` prints the report and fails if any pair does not. Colours are chosen in OKLCH
(equal steps look equal) and moved away from the ground until the ratio is met, so a new colour cannot be added by eye and quietly fail.

Readable is not enough: the seven terminal colours must also be **distinguishable**. They are fitted with different hues and enough chroma that the closest pair is about 7 apart (OKLab distance x100) or more; a palette where every colour has the same lightness and low chroma passes the contrast report and is still unreadable as syntax and diff colours.

Lines are not text. Boxes, rules and separators use their own token, `rule` (dark `#3F3C36`, light `#C5BFB7`, about 1.6 to 1.7:1 on the ground), far quieter than the muted text colour.

## Where the tokens go

The same tokens become the colours of: the greeter and boot screen, the wallpaper, sway and waybar, mako, the lock screen, kitty, Helix, btop, Atuin, Yazi, the starship prompt, fzf, the GTK file chooser, Brave's
theme and this site. See [Design tooling and theme files](/admin/design/tooling/).

<style>
.q-brand { display: flex; gap: 2rem; align-items: center; flex-wrap: wrap; padding: 1.5rem; border: 1px solid var(--q-line); border-radius: var(--q-radius); background: var(--q-window); }
.q-brand-light { display: none; }
:root[data-theme='light'] .q-brand-dark { display: none; }
:root[data-theme='light'] .q-brand-light { display: block; }
</style>
