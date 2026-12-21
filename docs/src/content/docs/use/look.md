---
title: "Look"
description: "The theme of the machine, the dark and light switch, the wallpapers, the look of the login screen and the boot menu, and the commands that change them."
---

The look of quarkos is one theme in two variants, dark and light, carried through the boot menu, the login, the desktop, the terminal and the editor (see [Identity](/design/identity/)). The image has two themes, **iris** (graphite and cream with a blue-violet accent, the default) and **signal** (the same neutrals with an orange accent), and you can add your own ([Your own theme](/use/your-own-theme/)). Two commands change the look, each for one thing:

| Command | What it chooses |
|---|---|
| `quarkos-theme` | the theme of the machine (iris, signal or one you added), its variant, dark or light (`quarkos-theme --variant dark\|light\|toggle`, or Super+Shift+t), and the look of the login screen and the boot menu |
| `quarkos-wallpaper` | the wallpaper, one of the six drawn in the colours of the theme |

## Dark and light

**Super+Shift+t** (or `quarkos-theme --variant toggle`) flips the whole desktop between the dark and the light variant of the theme in use. A notification says which one is in use.

The switch keeps one link, `~/.config/quarkos/theme`, pointing at the folder of the theme and the mode in use (`/usr/share/quarkos/themes/NAME/MODE`, or `/etc/quarkos/themes/NAME/MODE` for a theme you added). That folder holds a colour file for each program, and the programs read their colours through the link. Nothing is copied into your home: changing the mode or the theme is moving a link and telling what is running to read its colours again.

| What | How it follows |
|---|---|
| GTK apps and the file chooser | the colour scheme and the `quarkos-dark` or `quarkos-light` GTK theme (links in `~/.local/share/themes`), set through `gsettings` |
| sway, waybar, mako, the lock screen | read their files through `~/.config/quarkos/theme`; sway, waybar and mako are reloaded |
| the wallpaper | sway shows `/etc/quarkos/background/dark.png` or `light.png`, the dark and the light picture of the same wallpaper, so the picture changes with the mode |
| Alacritty | `~/.config/quarkos/alacritty-theme.toml` is a link to the colour file, and every open Alacritty window reads it again by itself, live |
| Helix, btop, Atuin | their theme is named `quarkos` and is a link in their own config folder; a running `hx` and btop are told to reload |
| sofka (the Kubernetes interface) | `~/.config/sofka/conf.d/10-quarkos-skin.toml` is a link to the skin of the theme; a running sofka reads it with `:reload`. Your own `config.toml` wins over the skin |
| starship prompt, fzf, eza, the status box, `quarkos-control` | read the files of the theme and the mode before each prompt or each start |

At login `quarkos-theme init` runs from the session script: it makes the links match the current colour scheme and the theme of the machine, and points a btop or Atuin or Helix setting that names an old `quarkos-dark` or `quarkos-light` at `quarkos`. A theme file you put in those folders under another name is never touched.

### Brave: the one step that asks for a password

Brave takes its colours from a theme extension, and a theme has a single set of colours, so every theme has two (a dark and a light Brave theme) and a managed policy in `/etc/brave/policies/managed/10-quarkos-theme.json` names the one in use. A policy overrides the user, so that folder is **root-owned on purpose**: anything running as you could otherwise force-install extensions into Brave.

So after the rest of the desktop has switched, the switch asks for **the administrator password** for this one step:

- From a terminal, the question is asked right there. From the **Super+Shift+t** key there is no terminal, so a small floating window carries the prompt. Close it (or press Ctrl+C) to skip: Brave then keeps its other theme and nothing else is affected.
- `quarkos-theme brave` makes Brave match the current scheme and asks again. Nothing asks for a password at login. `quarkos-theme set` swaps the policy in the same step as the setting, so it asks once.
- What runs as root is `/usr/libexec/quarkos/brave-theme dark|light`: it copies the policy file of the theme in use and the mode over `10-quarkos-theme.json`. It takes no path and no other value. There is no polkit rule that lets it run without the password, and `quarkos-audit` fails if one appears.
- Brave reads the changed policy at once: the new theme is installed within seconds, with no restart. A policy file that is not world readable is silently ignored, which is why the helper sets mode 0644.

### Updating the theme files you copied

There is nothing to update. Older images copied theme files from `/etc/skel` into your home, and `quarkos-theme-switch --update-themes` (now `quarkos-theme update-themes`) refreshed them. The themes are links into the theme folders now, and they change with the image by themselves. It only prints that there is nothing to copy. The old name, `quarkos-theme-switch`, still works and calls `quarkos-theme`, so a key binding of yours keeps working.

## The theme of the machine

The theme is one setting for the whole machine, like the wallpaper, and it is changed with one command:

```bash
quarkos-theme list            # the themes, the one in use marked with *
quarkos-theme current         # only the name of the one in use
quarkos-theme set signal      # use signal (asks for the administrator password)
quarkos-theme set iris        # and back
```

`set` writes `/etc/quarkos/theme.conf` as root, links the wallpaper of the new theme, swaps Brave's policy and puts the new boot menu on `/boot`, and applies the theme to the account you are in at once. Other accounts get it at their next login. `/etc` is kept when the image updates, so your choice stays.

`/etc/quarkos/theme.conf` is three lines, and the commands above are the way to change them:

| Key | What it is | Changed by |
|---|---|---|
| `theme=iris` | the theme of the machine: a folder of `/usr/share/quarkos/themes` or `/etc/quarkos/themes` | `quarkos-theme set NAME` |
| `login=dark` | the look of the login screen and the boot menu, `dark` or `light` | `quarkos-theme login dark\|light` |
| `wallpaper=haze` | the wallpaper; a theme's own default when the line is left out or names a wallpaper the theme does not have | `quarkos-wallpaper set NAME` |

### The look of the login screen and the boot menu

The login screen and the boot menu (GRUB) are shown before anyone is logged in, so they cannot follow your desktop's dark and light switch. They have a look of their own, **dark by default**:

```bash
quarkos-theme login light     # a light login screen and boot menu (asks for the administrator password)
quarkos-theme login dark      # and back
```

The setting is the `login=` line of `/etc/quarkos/theme.conf`. The login screen reads it every time it starts. The boot menu is copied to `/boot` from the theme and this setting at every boot by `quarkos-grub-theme`, and `login` and `set` do that step at once. The lock screen is different: it follows the live dark or light theme of your session.

Plymouth, the boot splash and the disk unlock screen, is the one part that does not follow. It lives in the initramfs, so it keeps the theme and the look the image was built with (iris, dark) until the image is built again. A theme of your own has everything else.

## Wallpaper

The wallpaper is one setting for the machine: the desktop, the lock screen and the login screen show the same one, each in the dark or the light picture to match its own mode. There are six, drawn from the colours of the theme in use, and the same name in another theme is the same drawing in other colours:

```bash
quarkos-wallpaper list              # the wallpapers of the theme in use, the current one marked with *
quarkos-wallpaper current           # only the name of the current one
quarkos-wallpaper set silk          # use silk everywhere (asks for the administrator password)
```

| Name | What it is |
|---|---|
| `haze` | **Haze**: a soft light with a faint accent bloom in it and darker edges, with fine grain. The calmest, and the default |
| `contours` | **Contours**: the map lines of a soft landscape, one contour in the accent colour |
| `layers` | **Layers**: five flat waves in stepped neutrals, the crest of one in the accent colour |
| `silk` | **Silk**: a ribbon of fine smooth curves that twist as they cross, one curve in the accent colour |
| `veil` | **Veil**: seven overlapping flat translucent folds with a fine edge each, one edge in the accent colour |
| `shock` | **Shock**: shells of small dots expanding from a point, thinning and shrinking outward, with gaps where the blast was weak |

Each is drawn by `design/wallpapers.py` from the tokens of the theme: lines and shapes in the text colour on the ground, with the accent in one line or one glow. Each has a dark and a light drawing. The dark ones sit on the canvas. The light ones sit on a ground a step darker than the windows, so a window never merges with the wallpaper. The image renders them for every theme of the image as `NAME-dark.png` and `NAME-light.png` in the `wallpapers` folder of the theme, and `quarkos-theme add` renders them for a theme you add.

The choice is two links in `/etc/quarkos/background`, and they name the dark and the light picture of the same wallpaper (they used to name one dark picture for both themes):

| Link | Read by |
|---|---|
| `dark.png` | sway and the lock screen in the dark theme, and the login screen in the dark look |
| `light.png` | sway and the lock screen in the light theme, and the login screen in the light look |

Nothing else names a wallpaper file: sway, the lock screen and the login screen all read those two links, so they cannot drift apart, and the theme switch needs no wallpaper step of its own. `quarkos-theme set` points the links at the same wallpaper of the new theme, or at the new theme's own default if it has no wallpaper of that name. `/etc` is kept when the image updates, so your choice stays. `quarkos-audit` fails if any file names a wallpaper directly, or if the two links do not name the two pictures of one wallpaper. `set` changes the links as root (through `run0`) and then tells the running sway to show the new picture at once; the lock and login screens read the link the next time they appear.

To add a wallpaper to the image, add a function to `design/wallpapers.py` (it returns SVG, dark and light, from the design tokens), add its name to `NAMES` and `DESCRIPTIONS`, and rebuild; the image build renders every SVG into the two PNGs for every theme. See [Generators](/design/generators/) for the rest of the generated files.

## The look of each screen

The bar is transparent with square, filled buttons: in the dark theme the buttons are the window colour, in the light theme a tan a step darker than the wallpaper. The active workspace is the one button in the solid accent colour, and the focused window has a 1 px border in the accent colour at 40% (the other windows a quiet grey), so the focus is visible without being loud. A VPN button that needs a login or whose service is not running becomes a chip: its text on the soft fill of the warning or error tone. Notifications are the window colour with a hairline.

The lock screen shows the wallpaper too, in both themes: one square box (the terminal's colour in the light theme, the window colour in the dark one) with the user name, a password field, the time and the date.

<img class="shot on-dark" src="/shots/lock-dark.png" width="1280" height="800" alt="The lock screen in the dark theme: a square box with the user name, a password field, the time and the date, over the wallpaper" loading="lazy" />
<img class="shot on-light" src="/shots/lock-light.png" width="1280" height="800" alt="The lock screen in the light theme: a light square box over the wallpaper" loading="lazy" />

## The login screen

One square box: the wordmark (the word in the text colour and a square in the accent colour), a user name field and a password field, each an underlined line and not a box, a line for the message, and under them the time and the date. The message line is always there, so a wrong-password message does not move the box. The field you type in gets one thin accent line. There is no hint text. The box is the terminal's colour in the light look and the window colour in the dark one. The look is dark unless you set `quarkos-theme login light`, see above. See [Boot and login](/use/boot-and-login/#the-greeter).

## The lock screen

The same box with the time in place of the wordmark: the user name, the password field, the message line, the time and the date. It follows the dark or light theme of your session (`~/.config/quarkos/theme/gtklock.css`), and Enter unlocks. It starts with Super+Ctrl+l, from `quarkos-idle` and before suspend.
