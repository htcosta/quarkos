---
title: "Wallpaper, login and lock screen"
description: "One wallpaper for the desktop, the lock screen and the login screen, how to choose it, and how the two screens look."
sidebar:
  order: 27
---

The desktop, the lock screen and the login screen always show **the same wallpaper**. It is one setting for the machine, changed with one command.

```
quarkos-wallpaper list          # the wallpapers in the image, the current one marked with *
quarkos-wallpaper current       # only the name of the current one
quarkos-wallpaper set ridges    # use ridges everywhere (asks for the administrator password)
```

## The wallpapers

Each one is drawn from the design tokens by `design/wallpapers.py` and exists in a dark and a light version. The picture follows the theme: the dark version shows in the dark theme, the light one in the light theme, and **the login screen is always dark**, so it always shows the dark version.

| Name | What it is |
|---|---|
| `quarkos` | **Contours**: topographic lines around a hill, every sixth one in clay. The default. |
| `strata` | Layers of rock, each a barely different earth tone, with one clay seam. |
| `ridges` | Ranges of hills one behind the other, hazier in the distance, in a faint clay haze. |
| `lattice` | A fine grid of dots that swells into a soft halftone sphere, with a few clay dots. |

## How it works

The image keeps every wallpaper as `NAME-dark.png` and `NAME-light.png` in `/usr/share/backgrounds/quarkos`. The choice is two links in `/etc/quarkos/background`:

| Link | Points at | Read by |
|---|---|---|
| `dark.png` | `NAME-dark.png` | sway and the lock screen in the dark theme, and the login screen always |
| `light.png` | `NAME-light.png` | sway and the lock screen in the light theme |

Nothing else names a wallpaper file: sway (`sway-colors-*.conf`), the lock screen (`gtklock-*.css`) and the login screen (`/etc/greetd/greeter.css`) all read those two links, so they cannot drift apart. `quarkos-theme-switch` needs no wallpaper step of its own: each theme reads its own link. `/etc` is kept when the image updates, so your choice stays. `quarkos-audit` fails if any file names a wallpaper directly.

`set` changes the links as root (through `run0`) and then tells the running sway to show the new picture at once. The lock and login screens read the link the next time they appear.

## The login screen

A square card in the notification colour with a thin quiet line: the wordmark, a user name field, a password field, a line for the message, and under it the time in the accent colour and the date, centred. The message line is always there, so a wrong-password message does not move the card. The field you type in gets one thin accent line. There is no hint text.

## The lock screen

The same card: the user name, the password field, the message line, the time and the date. It follows the dark or light theme (`~/.config/quarkos/gtklock.css`), and Enter unlocks. It starts with Super+Ctrl+l, from `quarkos-idle` and before suspend.

## Adding a wallpaper

Add a function to `design/wallpapers.py` (it returns SVG, dark and light from the tokens), add its name to `NAMES` and `DESCRIPTIONS`, and run `python3 design/gen-theme.py`. The image build renders every SVG in `usr/share/quarkos/wallpapers` into the two PNGs. Design it on a canvas first, so the text of the lock card is checked against it.
