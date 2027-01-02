---
title: "Generators"
description: "How a theme file becomes the files of every program: which script writes what, where the files live, and how to regenerate them."
---

The design system is code in `design/`. A theme is a small file of colours, `design/themes/NAME.toml`, and the scripts turn it into the colour files of every program. The scripts run in two places: in a checkout of the repository, where they write files that are committed (the themes of the image, which the image build copies like any other file of `system_files/`), and on a running machine, where `quarkos theme add` runs the same scripts on a file of your own ([Your own theme](/use/your-own-theme/)). Run every generator from the root of the repository.

## The files

| File | What it is |
|---|---|
| `themes/iris.toml`, `themes/signal.toml` | the two themes of the image: the grounds, the text colours and the accent of each mode. [Your own theme](/use/your-own-theme/) explains the format |
| `palette.py` | the palette engine: reads a theme file, derives every other colour (the selection, the lines, the second accent, the terminal and status colours, the button colours), fits each text colour to its contrast floor and prints the contrast report (`python3 design/palette.py NAME`) |
| `oklch.py` | the colour maths of the engine (OKLCH and the contrast fit) |
| `wordmark.json` | the outlined `quarkos` wordmark |
| `make-wordmark.py` | outlines the wordmark from Inter SemiBold into `wordmark.json`. It needs fontTools, uharfbuzz and the font, and the result is committed, so it is run by hand and only when the wordmark changes |
| `wallpapers.py` | the six wallpapers (haze, contours, layers, silk, veil and shock), drawn in the colours of any theme, one SVG for each mode, with no random numbers |
| `starship.base.toml` | the part of the starship config shared by every theme (`@IRIS@` is replaced by the accent of the theme and mode) |
| `gen-theme.py` | writes the colour files of the terminal tools, the wordmark and the file with the tokens of the theme; for the default theme also the logo, the kernel console colours, the neutral boot screens and this site |
| `gen-desktop.py` | writes the colours of niri, waybar, mako, Alacritty, sofka, the lock screen and the login screen |
| `gen-gtk.py` | writes the GTK3 theme of the theme and mode |
| `gen-brave.py` | builds the dark and the light Brave theme extension and the policies that install them |
| `gen-brave-search.py` | writes `brave-search.filters` of a theme: the custom filter that gives search.brave.com the colours of the theme (the default theme also writes the starting profile in `/etc/skel`) |
| `gen-all.py` | runs the four generators above for every theme of `design/themes` (or for the names it is given) |
| `gen-cli-shots.py` | takes the terminal pictures of the landing page (the status box, the audit and the `quarkos-control` dashboard) from the programs' own output, in both themes (`gen-cli-shots.py motd` makes only the status box); the audit picture needs the saved output of `quarkos check audit --all --static` in `AUDIT_ANSI`; it is run by hand and needs a headless Chrome and the terminal font, see the top of the file |
| the Plymouth theme | not generated: `quarkos.script` is written by hand in `system_files/usr/share/plymouth/themes/quarkos`, and `build_files/render-plymouth.py` draws its pictures at image build time, in the neutral colours of the boot screens |

## Regenerate

After changing a theme file (or the engine, or a generator):

```bash
python3 design/gen-all.py              # every theme of design/themes
python3 design/gen-all.py signal       # only the named theme
python3 design/palette.py iris         # the contrast report: it must list no failure
python3 design/palette.py signal
```

`QUARKOS_THEME=NAME` selects the theme for a single generator (`QUARKOS_THEME=signal python3 design/gen-desktop.py`). `mise run docs-build` runs `gen-theme.py` first, and so does the `docs` pipeline stage, so the site always carries the current tokens. The generators wrap the comments they write to 100 columns with `scripts/wrapcomments.py`: change the generator, not its output ([Procedures](/build/procedures/) lists the helper scripts).

The wordmark is the one script that `gen-all.py` never runs: `python3 design/make-wordmark.py /path/to/Inter-SemiBold.ttf` rewrites `wordmark.json`, and then `gen-all.py` carries the new outline into the files.

## What each generator writes

The files of a theme are in `system_files/usr/share/quarkos/themes/NAME/`, one folder for each mode (`dark/` and `light/`), plus two files in the theme folder itself: `theme.toml` (a copy of the theme file) and `tokens.json` (every token of both modes, which the programs and the scripts read).

`gen-theme.py` writes, in each mode folder:

- `btop.theme`, `helix.toml`, `atuin.toml`, `starship.toml`, `fzf.opts`, `eza.colors` and `bat.tmTheme`: the colours of the terminal tools. The prompt, `ls` and bat (`starship.toml`, `eza.colors`, `bat.tmTheme`) use colour numbers, not hex: the 16 of the terminal and slots 16 to 19, which `alacritty.toml` sets to the accent, the second accent, the strong line and the colour of numbers in code, so that text already printed follows a change of theme;
- `colors.env`: the colours of the programs that read a file of `KEY='#RRGGBB'` lines (`quarkos-control`);
- `wordmark.svg`: the word in the text colour plus a circle in the accent colour;

For the default theme only, `gen-theme.py` also writes the boot screens, which belong to the image and not to a theme, in `system_files/usr/share/quarkos/boot`:

- `tokens.json`: the five colours Plymouth draws with (the dark ground, the text, the muted text, the strong line and the error colour);
- `wordmark.svg`: the wordmark with its circle in the text colour, no accent;
- `grub/`: the boot menu, `theme.txt` and the selection pictures (the selected entry is marked by a 3 px bar in the text colour at its left).

They have no theme because the unlock screen and the splash live in the initramfs and cannot follow one: they are the same for every theme and look.

For the default theme only (iris), it also writes the logo SVGs (`usr/share/quarkos/quarkos-*.svg`), the kernel arguments that colour the text console (`usr/lib/bootc/kargs.d/10-quarkos.toml`) and, in `docs/`, the token stylesheet and JSON (`src/styles/quarkos-tokens.css`, `tokens.json`), the brand SVGs (the wordmark, and the icon with no tile in a dark, a light and a mode-neutral drawing) and the favicon.

`gen-desktop.py`, in each mode folder: `niri-colors.kdl`, `waybar.css`, `mako.conf`, `alacritty.toml`, `sofka-skin.toml`, `gtklock.css` (the lock screen; the name is that of an older locker, kept for the themes people added) and `greeter.css` (the login screen).

`gen-gtk.py`: `gtk/index.theme` and `gtk/gtk-3.0/gtk.css` in each mode folder. The theme styles every GTK3 window, in practice the file chooser that the portal shows for Brave. It imports GTK's built-in Adwaita for the widget structure and replaces its colours with the tokens. `quarkos theme` sets the `gtk-theme` key together with the colour scheme, so the theme follows the switch live.

`gen-brave.py` needs only Python and the `openssl` command. Brave takes its colours from a theme extension and an extension has one set of colours, so each theme has two, one for each mode: it packs each as a CRX3 file and writes `brave.crx`, `brave-update.xml` and `brave-policy.json` in the mode folder. For iris it also writes the policy the image starts with, `etc/brave/policies/managed/10-quarkos-theme.json`. Each extension id comes from its signing key. The keys sign nothing but these themes and are not in the repository: iris uses `design/brave/quarkos-theme.pem` (dark) and `quarkos-theme-light.pem`, and signal has its own, `quarkos-theme-signal.pem` and `quarkos-theme-signal-light.pem`. Copy them to `design/brave/` before running the script, or it makes new keys and new ids. Raise `VERSION` in the script when the colours change, because Brave only updates to a higher version. A theme built on a machine keeps its own keys in its own folder. [Browser](/security/browser/) describes how the switch changes the policy.

`gen-brave-search.py` needs only Python. Brave Search draws everything from CSS variables of its own (`--color-page-background` and about 400 more). Brave's Shields accept custom filters, and one cosmetic filter, `search.brave.com##:root:style(...)`, sets about 110 of them on the page root. Each value is `light-dark(LIGHT, DARK)`, so the page follows the browser's dark or light look by itself; the round shapes get a small radius, the site icons and picture cards are hidden, and a few more rules give the active tab and the Ask button the accent. The file is written between two comment lines, `! quarkos brave search begin` and `! quarkos brave search end`: `quarkos theme` replaces only that block in the profile and keeps the rules you added. The filters do nothing unless Developer mode is on (Shields, Content filters), so the default theme also writes `Default/Preferences` with it on, next to the `Local State` that holds the filters. That `Local State` also turns off Brave's cache of compiled filters (the flag `brave-adblock-dat-cache`), and `quarkos theme` does the same in a profile that has no choice for it: with the cache on, the custom filters of a new profile wait for every filter list to download, and a filter changed while Brave is closed is not read at the next start.

## What the image build adds

Some files are not committed: the pictures are drawn at image build time from the files above. `build.sh` runs `usr/libexec/quarkos/theme-render` for every theme of the image. It draws the wallpapers (`wallpapers/NAME-dark.png` and `NAME-light.png` in the theme folder, rendered from the SVGs of `wallpapers.py` with `rsvg-convert`) and the wordmark picture of the login screen (`wordmark.png` in each mode folder). `build.sh` draws the wordmark of the boot menu (`boot/grub/wordmark.png`) once, and the Plymouth pictures are drawn by `render-plymouth.py` from `boot/tokens.json`, the same for every theme. The image also carries the design scripts and the theme files in `/usr/share/quarkos/design`, which is what lets `quarkos theme add` build a theme on a machine.

A theme you add is built into `/etc/quarkos/themes/NAME/` with the same layout: the same scripts, the same `theme-render`, the same files, except for the logo, the kernel arguments and the docs tokens, which belong to the image.

## What lives where

Nothing is copied into a home folder any more. A program finds the colours of the theme in use through links:

- `~/.config/quarkos/theme` points at the folder of the theme and mode in use (`/usr/share/quarkos/themes/NAME/MODE`, or `/etc/quarkos/themes/NAME/MODE` for a theme you added). niri, waybar, mako, the lock screen, sofka, the prompt, fzf, eza, the status box and `quarkos-control` read their files through it;
- Alacritty reads `~/.config/quarkos/alacritty-theme.toml`, a link to the file itself, because it watches the file and not the folder;
- Helix, btop and Atuin read a theme by name, `quarkos`, from a link in their own config folder (`~/.config/helix/themes/quarkos.toml` and so on);
- the GTK theme is a link in `~/.local/share/themes/`;
- the login screen and the Brave policy read the theme from `/etc/quarkos/theme.conf`, not from a home.

`quarkos theme` keeps all these links, at login and at every switch ([Look](/use/look/)). The files you own are the programs' own configs (`config.toml` of Helix and Atuin, `btop.conf`), which only name the theme, and a theme file you put there under another name is never touched. The home folder layout is under [Files](/use/files/), and the mise settings under [Developer tools](/security/developer-tools/).
