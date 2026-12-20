---
title: "Generators"
description: "How the design tokens become theme files: which script writes what, what is system-wide and what comes from /etc/skel."
---

The design system is code in `design/`. Nothing in it runs inside the image: the scripts write files that are committed, and the image build copies them like any other file of `system_files/`. Run every generator from the root of the repository.

## The files

| File | What it is |
|---|---|
| `iris.py` | the palette: the grounds and the iris primary of the Monnad Design System, a pale second accent, dusty terminal colours, and the contrast report (`python3 design/iris.py`) |
| `earth.py` | the colour maths of the palette (OKLCH and the contrast fit); the earlier earth palette is still in the file |
| `wordmark.json` | the outlined `quarkos` wordmark and the geometry of the `q` monogram |
| `wallpapers.py` | the four wallpapers (dusk, layers, dunes and contours), one SVG per theme, with no random numbers |
| `starship.base.toml` | the part of the starship config shared by both themes (`@IRIS@` is replaced per mode) |
| `gen-theme.py` | writes the theme files of the terminal tools, the boot screen, the kernel console colours and this site |
| `gen-gtk.py` | writes the GTK3 themes `quarkos-dark` and `quarkos-light` |
| `gen-sway.py` | writes the colours of sway, waybar, mako, Alacritty, the lock screen, the greeter and sofka |
| `gen-brave.py` | builds the two Brave theme extensions and the policies that install them |
| `gen-cli-shots.py` | takes the terminal pictures of the landing page (the status box and the `quarkos-control` dashboard) from the programs' own output, in both themes; it is run by hand and needs a headless Chrome and the terminal font, see the top of the file |
| the Plymouth theme | not generated: `quarkos.script` is written by hand in `system_files/usr/share/plymouth/themes/quarkos`, and its pictures are drawn from the dark tokens by `build_files/render-plymouth.py` at image build time |

## Regenerate

After changing a token:

```bash
python3 design/gen-theme.py
python3 design/gen-gtk.py
python3 design/gen-sway.py
python3 design/iris.py       # the contrast report: it must list no failure
```

`mise run docs-build` runs `gen-theme.py` first, and so does the `docs` pipeline stage, so the site always carries the current tokens. The generators wrap the comments they write to 100 columns with `scripts/wrapcomments.py`: change the generator, not its output ([Procedures](/build/procedures/) lists the helper scripts).

## What each generator writes

`gen-theme.py`, under `system_files/` unless noted:

- the btop, Helix, fzf and eza themes, and the starship config of each mode (`etc/quarkos/starship-dark.toml`, `starship-light.toml`);
- the wordmark and monogram SVGs and the wallpaper SVGs (`usr/share/quarkos/`);
- the Plymouth configuration and the kernel arguments that colour the text console (`usr/lib/bootc/kargs.d/10-quarkos.toml`);
- the files copied into a new account from `/etc/skel` (below);
- in `docs/`: the token stylesheet and JSON, the brand SVGs and the favicon.

`gen-sway.py`: the sway colours, the waybar stylesheet, the mako configuration, the Alacritty colours (`alacritty-dark.toml`, `alacritty-light.toml`) and the lock screen CSS of each mode (`usr/share/quarkos/sway/`), the sofka skins (`usr/share/quarkos/sofka/`) and the greeter CSS (`etc/greetd/greeter.css`).

`gen-gtk.py`: `usr/share/themes/quarkos-<mode>/{index.theme,gtk-3.0/gtk.css}`. The themes style every GTK3 window, in practice the file chooser that the portal shows for Brave. They import GTK's built-in Adwaita for the widget structure and replace its colours with the tokens. `quarkos-theme-switch` sets the `gtk-theme` key together with the colour scheme, so the theme follows the switch live.

`gen-brave.py` needs only Python and the `openssl` command. Brave takes its colours from a theme extension and a theme has one set of colours, so it builds two, packs each as a CRX3 file and writes the update manifests and the two managed policies under `system_files/usr/share/quarkos/brave/`, plus the policy in use, `etc/brave/policies/managed/10-quarkos-theme.json`. Each extension id comes from its signing key (`design/brave/*.pem`). The keys sign nothing but these themes and are not in the repository: copy them to `design/brave/` before running the script, or it makes new keys and new ids. Raise `VERSION` in the script when the colours change, because Brave only updates to a higher version. [Browser](/security/browser/) describes how the switch changes the policy.

The wallpaper PNGs and the greeter's wordmark PNG are not committed: `build.sh` renders them from the SVGs with `rsvg-convert` at image build time.

## System-wide files and /etc/skel

A theme is system-wide, in the image and updated with it, when the tool searches a system folder: Helix (`/usr/lib64/helix/runtime/themes`), btop (`/usr/share/btop/themes`), starship and fzf (`/etc/quarkos`, `/usr/share/quarkos/fzf`), eza (`/usr/share/quarkos/eza`), the Alacritty settings (`/etc/alacritty/alacritty.toml`, with the colours linked from `/usr/share/quarkos/sway`), GTK and the sway tools.

Tools that read their themes only from `~/.config` get them from `/etc/skel`. `useradd` copies `system_files/etc/skel/` into the home folder of a new account once, and from then on the files belong to that user. `gen-theme.py` writes these generated ones there: the Atuin themes in `atuin/themes/`.

An existing account gets none of it automatically. `cp -rn /etc/skel/. ~` copies what is missing and overwrites nothing, and `quarkos-theme-switch --update-themes` refreshes the generated theme files ([Look](/use/look/)). The home folder layout is under [Files](/use/files/), and the mise settings under [Developer tools](/security/developer-tools/).
