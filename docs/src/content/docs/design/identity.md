---
title: "Identity"
description: "The quarkos look: graphite and cream, one accent, Inter and JetBrains Mono, themes as data, and the rule that every text colour is measured."
---

The design system is code, and a theme is data. A theme is one small file of colours in `design/themes/`: the two of the image are `iris.toml` and `signal.toml`. The palette engine, `design/palette.py`, derives every other colour from it. The generators write the theme files of the image and the stylesheet of this site from the result ([Generators](/design/generators/)). Nothing is copied by hand, so the desktop and the documentation cannot drift apart, and a theme you write yourself gets the same treatment ([Your own theme](/use/your-own-theme/)).

## The idea

Quiet and neutral, with one colour. The grounds are graphite in the dark theme (canvas `#0D0E11`) and a warm cream paper in the light theme (canvas `#FAEFD8`). The accent is the only vivid colour: **iris**, a blue-violet (`#8E9AFF` dark, `#483ED5` light), in the iris theme, and an orange signal (`#FB7A39` dark, `#C44405` light) in the signal theme. The two themes share every neutral, so the choice of a theme is the choice of one accent. The second accent is a pale neutral, not another hue, and the terminal and status colours are dusty tones (low chroma) that stay out of the way, so a screen full of output stays calm.

The accent is used sparingly and for the same things everywhere: the active workspace and the tab in focus, the circle of the wordmark on the login screen, and the border of the focused panel in `quarkos-control`. The bar buttons, the notifications and the login box are the grounds themselves.

The wallpapers are the same idea drawn: neutral lines and shapes in the text colour of the theme, with the accent in one line or one glow. There are six (haze, contours, layers, silk, veil and shock), each in a dark and a light drawing, and they are drawn from the tokens of whichever theme is in use, so the same wallpaper is iris in one theme and orange in the other. The light ones sit on a ground a step darker than the windows, so a window never merges with the wallpaper. See [Look](/use/look/#wallpaper).

## The wordmark

The name is always lower case, `quarkos`, set in Inter SemiBold with tight spacing and stored as an outline (`design/wordmark.json`, made by `design/make-wordmark.py`), so it looks the same everywhere without the font. The wordmark is the word in the text colour of the theme and mode plus a small circle in the accent colour, a full stop, the same kind of circle as the dot of the icon. On the boot screens and on this site the icon stands before it, as tall as the word; the login screen shows the wordmark alone.

<div class="q-brand">
  <img src="/wordmark-sand.svg" alt="quarkos wordmark, light on dark" class="q-brand-dark" width="224" height="40">
  <img src="/wordmark-ink.svg" alt="quarkos wordmark, dark on light" class="q-brand-light" width="224" height="40">
  <img src="/monogram-sand.svg" alt="quarkos icon, for dark grounds: a dot inside three arcs" class="q-brand-dark" width="64" height="64">
  <img src="/monogram-ink.svg" alt="quarkos icon, for light grounds: a dot inside three arcs" class="q-brand-light" width="64" height="64">
</div>

## The icon

The icon is one quark: a dot in the accent colour inside three arcs in the text colour, with no tile and no background, so it sits on any ground (`design/gen-theme.py` draws it from the theme tokens). It has two drawings, one for dark grounds (the dark theme's colours) and one for light grounds (the light theme's). The favicon of this site and the icon that `os-release` names (the picture other tools find for the system) cannot say which they want: they are the dark drawing, with a style with which a browser switches to the light one. On the boot screens, which have no accent, the whole icon is in the text colour.

## Type

| Use | Face |
|---|---|
| Interface and prose | **Inter** (the login screen, the bar and the boot screen use it too) |
| Code and the terminal | **JetBrains Mono** (JetBrainsMono Nerd Font Mono in Alacritty) |

Inter is a Fedora package. The Nerd Font build of JetBrains Mono is a pinned, checksum-verified download made by `build_files/build.sh`, because Fedora packages only the plain face.

## The contrast rule

Every text colour is fitted so it clears 4.5:1 on every ground it can sit on, in both themes. The terminal colours, which carry syntax and status, are held higher: 7:1 on the canvas and 4.5:1 on the selection colour behind a selected line (the light theme's are fitted to 5.5:1 on that selection, because dusty colours at the bare 4.5:1 were hard to read in a light terminal). A theme file only has to give the grounds, the text colours and the accent. The palette engine derives the rest and moves each derived colour away from the ground in OKLCH, where equal steps look equal, until the ratio is met. The colours the theme file gives itself are checked, not moved: `python3 design/palette.py NAME` prints the report and lists any pair that fails, and `quarkos theme add` refuses a file that fails ([Your own theme](/use/your-own-theme/#the-contrast-check)). A new colour cannot be added by eye and quietly fail.

Readable is not enough: the seven terminal colours must also be distinguishable. They differ in hue, and no two are closer than about 5 apart (OKLab distance x100) in either theme. They are dusty tones on purpose; a palette where every colour has the same lightness and no chroma passes the contrast report and is still unreadable as syntax and diff colours.

Lines are not text. Boxes, rules and separators use their own token, `rule` (dark `#383A3D`, light `#D5CAB6`), far quieter than the muted text colour, and the hairline of a window is the text colour at a low alpha.

## Where the tokens go

The same tokens become the colours of the login screen, the wallpapers, sway and waybar, mako, the lock screen, Alacritty, Helix, btop, Atuin, the starship prompt, fzf, eza, sofka, the GTK file chooser, Brave's theme and this site. [Generators](/design/generators/) lists the file each one writes, and [Palette](/design/palette/) shows the values.
