---
title: "Look"
description: "The dark and light theme switch, the one dark wallpaper, and how the login and lock screens look."
---

The look of quarkos is one palette in two variants, dark and light, carried through the boot screen, the login, the desktop, the terminal and the editor (see [Identity](/design/identity/)). Two commands change it: `quarkos-theme-switch` flips dark and light, and `quarkos-wallpaper` chooses the picture.

## Dark and light

**Super+Shift+t** (or `quarkos-theme-switch`) flips the whole desktop between the dark and the light theme. A notification says which one is in use.

| What | How it follows |
|---|---|
| GTK apps and the file chooser | the colour scheme and the `quarkos-dark` or `quarkos-light` GTK theme, set through `gsettings` |
| sway, waybar, mako, the lock screen | links in `~/.config/quarkos/` are pointed at the dark or light variant in `/usr/share/quarkos/sway/`, and sway, waybar and mako are reloaded |
| the wallpaper | stays: both links in `/etc/quarkos/background` (`dark.png`, `light.png`) name the same dark picture, so one ground sits behind both themes |
| Alacritty | `~/.config/quarkos/alacritty-theme.toml` is pointed at the dark or light file in `/usr/share/quarkos/sway/`, and every open Alacritty window reads it again by itself, live |
| Helix | the `theme =` line in `~/.config/helix/config.toml` is rewritten and every running `hx` is told to reload |
| btop | `color_theme` is rewritten and btop reloads live |
| sofka (the Kubernetes interface) | `~/.config/sofka/conf.d/10-quarkos-skin.toml` is pointed at the dark or light skin in `/usr/share/quarkos/sofka/`; a running sofka reads it with `:reload`. Your own `config.toml` wins over the skin |
| starship prompt, fzf, eza | read the mode file `/tmp/theme_switcher.mode` before each prompt |
| Atuin | the theme name in its config is rewritten |

At login `quarkos-theme-switch --init` runs from the session script: it makes the per-user parts match the current colour scheme, and repairs a btop or Atuin theme name that points at a theme that does not exist.

### Brave: the one step that asks for a password

Brave takes its colours from a theme extension, and a theme has a single set of colours, so quarkos ships two (`quarkos dark` and `quarkos light`) and a managed policy in `/etc/brave/policies/managed/10-quarkos-theme.json` names the one in use. A policy overrides the user, so that folder is **root-owned on purpose**: anything running as you could otherwise force-install extensions into Brave.

So after the rest of the desktop has switched, the switch asks for **the administrator password** for this one step:

- From a terminal, the question is asked right there. From the **Super+Shift+t** key there is no terminal, so a small floating window carries the prompt. Close it (or press Ctrl+C) to skip: Brave then keeps its other theme and nothing else is affected.
- `quarkos-theme-switch --brave` makes Brave match the current scheme and asks again. Nothing asks for a password at login.
- What runs as root is `/usr/libexec/quarkos/brave-theme dark|light`: it copies one of the two policy files of the image over `10-quarkos-theme.json`. It takes no path and no other value. There is no polkit rule that lets it run without the password, and `quarkos-audit` fails if one appears.
- Brave reads the changed policy at once: the new theme is installed within seconds, with no restart. A policy file that is not world readable is silently ignored, which is why the helper sets mode 0644.

### Updating the theme files you copied

Tools that read their themes only from `~/.config` get them from `/etc/skel` when the account is created, and from then on the files are yours. The system never rewrites them on its own. When a new image changes a theme, refresh on request:

```bash
quarkos-theme-switch --update-themes --dry-run   # list what would change
quarkos-theme-switch --update-themes             # copy the changed files
```

Only theme files are copied: the Atuin themes, and only the ones that differ. `config.toml`, `theme.toml`, the mise files and themes you added under your own names are never touched; a quarkos theme file you edited **is** overwritten. The Helix, btop and Alacritty theme files are system-wide and update with the image by themselves. What is system-wide and what comes from `/etc/skel` is listed in [Generators](/design/generators/).

## Wallpaper

The desktop, the lock screen and the login screen always show **the same wallpaper**, in the dark and in the light theme: a quiet dark ground that works behind both. It is one setting for the machine, changed with one command:

```bash
quarkos-wallpaper list              # the wallpapers in the image, the current one marked with *
quarkos-wallpaper current           # only the name of the current one
quarkos-wallpaper set dunes         # use dunes everywhere (asks for the administrator password)
quarkos-wallpaper set dunes light   # the light picture of dunes instead, in both themes
```

Each wallpaper is drawn from the design tokens by `design/wallpapers.py`, in one hue only and at about half the strength of the accent, because iris is already everywhere else on the desktop: the shapes come from light and dark more than from colour. Each exists in a dark and a light version. The dark one is what the image uses; the light one is there if you prefer it.

| Name | What it is |
|---|---|
| `dusk` | **Dusk**: a grey-violet field rising from the lower right and a fainter one at the top left, with fine grain. The default |
| `layers` | **Layers**: five flat waves in stepped grey-violet, darkest at the back |
| `dunes` | **Dunes**: five smooth ridges with a lit edge, hazy far away and deep near, under a low glow |
| `contours` | **Contours**: the map lines of a soft landscape, in a quiet grey-violet |

The image keeps every wallpaper as `NAME-dark.png` and `NAME-light.png` in `/usr/share/backgrounds/quarkos`. The choice is two links in `/etc/quarkos/background`, and both name the same picture:

| Link | Read by |
|---|---|
| `dark.png` | sway and the lock screen in the dark theme, and the login screen always |
| `light.png` | sway and the lock screen in the light theme |

Nothing else names a wallpaper file: sway, the lock screen and the login screen all read those two links, so they cannot drift apart, and the theme switch needs no wallpaper step of its own. `/etc` is kept when the image updates, so your choice stays. `quarkos-audit` fails if any file names a wallpaper directly, or if the two links name different pictures. `set` changes the links as root (through `run0`) and then tells the running sway to show the new picture at once; the lock and login screens read the link the next time they appear.

To add a wallpaper, add a function to `design/wallpapers.py` (it returns SVG, dark and light, from the design tokens), add its name to `NAMES` and `DESCRIPTIONS`, and run `python3 design/gen-theme.py`. The image build renders every SVG into the two PNGs. See [Generators](/design/generators/) for the rest of the generated files.

The lock screen shows it too, in both themes: a dark ground behind a card in the colours of the theme.

<img class="shot on-dark" src="/shots/lock-dark.png" width="1280" height="800" alt="The lock screen in the dark theme: a dark card with the user name, a password field, the time and the date, over the dusk wallpaper" loading="lazy" />
<img class="shot on-light" src="/shots/lock-light.png" width="1280" height="800" alt="The lock screen in the light theme: a light card over the same dark dusk wallpaper" loading="lazy" />

## The login screen

A square card in the notification colour with a thin quiet line: the wordmark, a user name field, a password field, a line for the message, and under it the time in the accent colour and the date, centred. The message line is always there, so a wrong-password message does not move the card. The field you type in gets one thin accent line. There is no hint text. See [Boot and login](/use/boot-and-login/#the-greeter).

## The lock screen

The same card: the user name, the password field, the message line, the time and the date. It follows the dark or light theme (`~/.config/quarkos/gtklock.css`), and Enter unlocks. It starts with Super+Ctrl+l, from `quarkos-idle` and before suspend.
