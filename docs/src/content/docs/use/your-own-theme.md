---
title: "Your own theme"
description: "Write a theme as one small file of colours, check it, add it and use it: quarkos draws the whole desktop, the login screen, the boot menu, Brave and the wallpapers from it."
---

A theme is one small file. You give it the grounds, the text colours and one accent for the dark and the light variant, and quarkos draws everything else from it: the desktop, the terminal and its programs, the lock and login screens, the boot menu, Brave and the wallpapers. `quarkos theme check` tells you whether the colours are readable before anything is built, and `quarkos theme add` refuses a file that is not. The two themes of the image, **iris** and **signal**, are files like yours ([Palette](/design/palette/) shows them).

```bash
cp "$(quarkos theme path iris)/theme.toml" mine.toml   # start from a theme of the image
$EDITOR mine.toml                                      # change the name and the colours
quarkos theme check mine.toml                          # no password: is it readable?
quarkos theme add mine.toml                            # builds it (asks for the administrator password)
quarkos theme set mine                                 # uses it
```

## The file

This is `iris.toml`, the model, complete. A theme file is TOML: a few keys at the top, then a `[dark]` and a `[light]` table with the same colour keys. Every colour is a six-digit `#RRGGBB`.

```toml
# The iris theme: graphite and cream, with iris as the one accent. A theme is this file: the
# palette engine (design/palette.py) derives every other colour from it (the terminal colours, the
# selection, the lines, the second accent) and fits each text colour to its contrast floor.
# Every colour is #RRGGBB. Copy this file, change the colours, and run
# `quarkos theme add FILE` (see the page "Your own theme" of the documentation).
name = "iris"
title = "Iris"
# the wallpaper the machine starts with
wallpaper = "haze"

[dark]
# the terminal and editor ground, the window ground, the ground of fields and cards
canvas = "#0D0E11"
window = "#16171A"
raised = "#1F2023"
text = "#E6E8EB"
text-muted = "#9FA1A7"
# borders and the lines of boxes
line-strong = "#515256"
# the one accent: fills (active workspace, focus border), text on the canvas, the quiet surface
# behind an active item, and its border
accent-solid = "#8E9AFF"
accent-text = "#ADB8FF"
accent-surface = "#1A1D34"
accent-border = "#333778"
# the ground of the wallpapers (the canvas when left out)
ground = "#0D0E11"

[light]
canvas = "#FAEFD8"
window = "#EFE1C8"
raised = "#FEFAEF"
text = "#20160F"
text-muted = "#645547"
line-strong = "#93836E"
accent-solid = "#483ED5"
accent-text = "#3F3BB6"
accent-surface = "#ECEFFF"
accent-border = "#C5CEFF"
# the light wallpapers are a step darker than the windows, so a window never merges with them
ground = "#E1D1B4"
```

### The keys at the top

| Key | What it is |
|---|---|
| `name` | the name of the theme: letters, digits, `-` and `_`. It is what you give `quarkos theme set`, and it is the name of the folder of the theme. A name that a theme of the image already has (`iris`, `signal`) is refused, so that you cannot shadow it |
| `title` | the name for people, optional (the name is used when it is left out) |
| `wallpaper` | the wallpaper the machine starts with when the theme is used, optional. One of the six names of [Look](/use/look/#wallpaper): `haze`, `contours`, `layers`, `silk`, `veil`, `shock`. `haze`, the calmest, is used when it is left out |

### The colours of each mode

The same ten keys, plus one optional, in `[dark]` and in `[light]`. Give the dark table colours that suit a dark screen and the light table colours that suit paper. The two are independent: they only share their names.

| Key | What it colours |
|---|---|
| `canvas` | the ground of the terminal and the editor, and the ground the text colours are measured against. The darkest ground in the dark mode, the lightest in the light mode |
| `window` | the ground of windows and notifications, and in the dark mode of the bar buttons and the login and lock boxes |
| `raised` | a step above the window: the ground of fields and cards. In the light mode it is also the text on a solid accent |
| `text` | the text colour |
| `text-muted` | secondary text: comments, hints, the inactive workspaces |
| `line-strong` | borders, and the border of a window that is not focused |
| `accent-solid` | the accent as a fill: the active workspace, the border of the focused window, the selected entry of the boot menu, the square of the wordmark |
| `accent-text` | the accent as text on the canvas: the prompt and the accent text of the programs |
| `accent-surface` | the quiet ground behind an active item, a much weaker accent |
| `accent-border` | the border of that surface |
| `ground` | optional: the colour the wallpapers are drawn on. The canvas when left out. In the image's light mode it is a tan a step darker than the windows, so a window never merges with the wallpaper; the light bar buttons are derived from it too |

What you do not write is derived by the palette engine ([Generators](/design/generators/)): the selection colour, the hairlines, the second accent (a pale neutral), the seven terminal colours with their bright variants, the status colours (success, warning, error, info) and the colours of the bar buttons. They are fitted to the contrast the text needs, so you do not have to choose a red that reads on your canvas: the engine finds one.

## The contrast check

`quarkos theme check FILE` reads the file, builds every colour of both modes and measures each text colour against every ground it can sit on. Nothing is built or installed, and no password is asked.

- **A good file** prints `✓ readable` and the command that adds it, and exits with 0:

```text
quarkos theme check                                  mine.toml

✓ readable      every text colour clears its contrast floor

next
  quarkos theme add mine.toml    build it into /etc/quarkos/themes
```

- **A bad colour** (a missing key, or something that is not `#RRGGBB`) stops with the reason, for example `theme: [dark] canvas must be a colour like #RRGGBB, not '0D0E11'`.
- **A readable-but-failing theme** prints how many pairs are below the floor and two lines for each, and exits with 1 (at most eight pairs are shown, then how many more there are):

```text
quarkos theme check                                  mine.toml

✗ not readable  5 colours are below their contrast floor
✗ dark text-muted on canvas
               #3A3B3F on #0D0E11 = 1.73, needs 4.5
✗ dark text-muted on window
               #3A3B3F on #16171A = 1.60, needs 4.5
✗ dark text-muted on raised
               #3A3B3F on #1F2023 = 1.46, needs 4.5
✗ dark ansi-bright-black on canvas
               #3A3B3F on #0D0E11 = 1.73, needs 4.5
✗ dark ansi-white on canvas (7:1)
               #999A9E on #0D0E11 = 6.87, needs 7.0
```

The first line of each pair is `MODE WHAT on GROUND`, the second the two colours, the contrast ratio that was measured, and the floor it had to reach. Contrast is the usual WCAG ratio, from 1:1 (no difference) to 21:1 (black on white). The floors are 4.5:1 for text, the muted text and the accent text on the canvas, the window and the raised ground; 4.5:1 for the accent text on its own surface and border and for the text on the selection; 4.5:1 for the text on a solid accent (the text of the active workspace, black or the raised ground depending on the mode); and 7:1 for the terminal colours on the canvas, which carry syntax and diffs.

To fix a report, read the colour **before** `on` and change the key of the same name in the mode that the line names:

- a `text`, `text-muted` or `accent-text` line: move that colour away from the ground, lighter in the dark mode and darker in the light mode. A muted text that is too close to the canvas is the usual failure, and it also breaks the colours derived from it (the example above: `ansi-bright-black` is the muted colour, and `ansi-white` is a mix of the text and the muted colours);
- an `on-accent` line: the text of a solid accent is the canvas in the dark mode and `raised` in the light mode, so the `accent-solid` must be far enough from that colour: a lighter accent in the dark mode, a darker one in the light mode;
- an `accent` line on `accent-surface` or `accent-border`: the surface or its border is too bright (or, in the light mode, too dark) for the accent text; make it quieter;
- a `text on button` or `text on ground` line: the `ground` (and so the bar buttons of the light mode) is too far from the text colour; bring it back towards the canvas;
- a terminal line (`ansi-...`) that is a derived colour: change `canvas` or `text-muted` rather than the line itself; the engine already moved those colours as far as it can.

Run `quarkos theme check` again after each change. `python3 /usr/share/quarkos/design/palette.py FILE` prints every colour the engine derived, if you want to see them.

## Adding, using and removing it

| Command | What it does |
|---|---|
| `quarkos theme check FILE` | the check above; no password |
| `quarkos theme add FILE` | checks the file again (a file that fails never costs a password), asks for the administrator password (itself, once, after one muted line), and builds the theme into `/etc/quarkos/themes/NAME`: every colour file, the GTK theme, the boot menu, the dark and the light Brave theme, the six wallpapers and the wordmark pictures. Adding a theme again replaces it |
| `quarkos theme set NAME` | uses the theme (asks for the administrator password): the theme of the machine, the wallpaper links, the boot menu and Brave's policy change, and your session at once; other accounts get it at their next login |
| `quarkos theme list` | the themes of the image and the ones you added, the one in use marked with `*` |
| `quarkos theme remove NAME` | removes a theme you added (asks for the administrator password). A theme of the image cannot be removed, and neither can the theme that is in use |
| `quarkos theme path [NAME]` | the folder of a theme (the one in use when no name is given) |

A theme you add is machine-wide: `/etc` is kept when the image updates, so it survives updates, and every account can choose it.

To go back, choose a theme of the image:

```bash
quarkos theme set iris
quarkos theme remove mine     # optional: take the theme away
```

## What a theme of your own gets

Everything that has colours, and it gets it from your file with the same code that builds the themes of the image:

- the desktop: sway, the bar, the notifications and the GTK file chooser, and the lock screen;
- the terminal and its programs: Alacritty, the prompt, fzf, eza, Helix, btop, Atuin, sofka, `quarkos-control` and the status box;
- the login screen and the boot menu, in the look chosen with `quarkos theme login dark|light` ([Look](/use/look/#the-look-of-the-login-screen-and-the-boot-menu)), with the wordmark in your text colour and your accent;
- Brave: a dark and a light theme extension, signed with a key that is made for the theme and kept in its folder, and swapped together with the dark and light switch ([Browser](/security/browser/));
- the wallpapers: all six, drawn from your colours (below).

What it does not get:

- **Plymouth**, the boot splash and the disk unlock screen. They live in the initramfs and keep the theme and the look the image was built with (iris, dark) until the image is built again;
- the logo files of the image, the colours of the text console before the graphical screens (the kernel arguments) and the documentation site, which are the image's and are made from the theme of the image only.

## The wallpapers are drawn from the theme

You do not supply pictures. The six wallpapers (haze, contours, layers, silk, veil and shock) are drawn by `design/wallpapers.py` from the colours of the theme, in a dark and a light drawing each: lines and shapes in the text colour on the ground, with the accent in one line or one glow. The dark pictures sit on the canvas of the dark mode and the light pictures on its `ground`, so choosing `ground` is choosing the colour of your wallpapers. The same name in another theme is the same drawing in other colours. `quarkos theme wallpaper list` shows the six, and `quarkos theme wallpaper set NAME` chooses one ([Look](/use/look/#wallpaper)).

## Starting from a theme of the image

`signal` is the smallest example of a change: it is `iris` with an orange accent, and only the four `accent-*` colours (and the name) differ. Often that is all a theme of your own needs, and it keeps every neutral and every derived colour already known to read well. If you change the neutrals as well, check the file after every change, because every derived colour moves with them.
