---
title: "Theme switching"
description: "What the dark and light switch changes, what follows it live, and how to refresh the theme files you copied."
sidebar:
  order: 26
---

**Super+Shift+t** (or `quarkos-theme-switch`) flips the whole desktop between the dark and the light theme. The palette is the same earth palette in both; see [Identity](/admin/design/identity/).

## What it changes

| What | How it follows |
|---|---|
| GTK apps and the file chooser | the colour scheme and the `quarkos-dark` or `quarkos-light` GTK theme, set through `gsettings` |
| sway, waybar, mako, the lock screen | links in `~/.config/quarkos/` are pointed at the dark or light variant in `/usr/share/quarkos/sway/`, and sway, waybar and mako are reloaded |
| the wallpaper | each theme reads its own link in `/etc/quarkos/background` (`dark.png`, `light.png`), so the picture changes with the theme; which wallpaper that is, is chosen with [`quarkos-wallpaper`](/guide/using/wallpaper/) |
| kitty | its `dark-theme.auto.conf` and `light-theme.auto.conf` follow the colour scheme by themselves, live |
| Helix | the `theme =` line in `~/.config/helix/config.toml` is rewritten and every running `hx` is told to reload |
| btop | `color_theme` is rewritten and btop reloads live |
| sofka (the Kubernetes interface, in the place of k9s) | `~/.config/sofka/conf.d/10-quarkos-skin.toml` is pointed at the dark or light skin in `/usr/share/quarkos/sofka/`; a running sofka reads it with `:reload`. Your own `config.toml` wins over the skin |
| starship prompt, fzf | read the mode file `/tmp/theme_switcher.mode` before each prompt |
| Atuin | the theme name in its config is rewritten |
| Yazi | follows the terminal's dark or light by itself |

## Brave: the one step that asks for a password

Brave takes its colours from a theme extension, and a theme has a single set of colours, so quarkos ships two (`quarkos dark` and `quarkos light`) and a managed policy in `/etc/brave/policies/managed/10-quarkos-theme.json` names the one in use. A policy overrides the user, so that folder is **root-owned on purpose**: anything running as you could otherwise force-install extensions into Brave.

So after the rest of the desktop has switched, the switch asks for **the administrator password** for this one step:

- From a terminal, the question is asked right there. From the **Super+Shift+t** key there is no terminal, so a small floating window carries the prompt. Close it (or press Ctrl+C) to skip: Brave then keeps its other theme and nothing else is affected.
- `quarkos-theme-switch --brave` makes Brave match the current scheme and asks again. Nothing asks for a password at login.
- What runs as root is `/usr/libexec/quarkos/brave-theme dark|light`: it copies one of the two policy files of the image over `10-quarkos-theme.json`. It takes no path and no other value. There is no polkit rule that lets it run without the password (`quarkos-audit` fails if one appears).
- Brave reads the changed policy at once: the new theme is installed within seconds, with no restart (Brave shows "Installed theme"). A policy file that is not world readable is silently ignored, which is why the helper sets mode 0644.

## At login

`quarkos-theme-switch --init` runs from the session script: it makes the per-user parts match the current colour scheme, and repairs a btop or Atuin theme name that points at a theme that does not exist.

## Updating the theme files you copied

Tools that read their themes only from `~/.config` get them from `/etc/skel` when the account is created, and from then on the files are yours. The system never rewrites them on its own. When a new image changes a theme, refresh on request:

```bash
quarkos-theme-switch --update-themes --dry-run   # list what would change
quarkos-theme-switch --update-themes             # copy the changed files
```

Only theme files are copied: kitty's `*-theme.auto.conf` and `tab_bar.py` (the square tabs), Atuin themes and Yazi flavours, and only the ones that differ. `config.toml`, `theme.toml`, the mise files and themes you added under your own names are never touched;
a quarkos theme file you edited **is** overwritten. kitty is told to reload. The Helix and btop theme files are system-wide and update with the image by themselves.
The full account of what is system-wide and what comes from `/etc/skel` is in [Design tooling and theme files](/admin/design/tooling/).
