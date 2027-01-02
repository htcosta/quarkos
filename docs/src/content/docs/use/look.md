---
title: "Look"
description: "The theme of the machine, the dark and light switch, the wallpapers, the look of the login screen, the neutral boot screens, and the commands that change them."
---

The look of quarkos is one theme in two variants, dark and light, carried through the login, the desktop, the terminal and the editor (see [Identity](/design/identity/)). The boot screens before the login are neutral and the same for every theme. The image has two themes, **iris** (graphite and cream with a blue-violet accent, the default) and **signal** (the same neutrals with an orange accent), and you can add your own ([Your own theme](/use/your-own-theme/)). Two commands change the look, each for one thing:

| Command | What it chooses |
|---|---|
| `quarkos theme` | the theme of the machine (iris, signal or one you added), its variant, dark or light (`quarkos theme --variant dark\|light\|toggle`, or Super+Shift+t), and the look of the login screen |
| `quarkos theme wallpaper` | the wallpaper, one of the six drawn in the colours of the theme |

## Dark and light

**Super+Shift+t** (or `quarkos theme --variant toggle`) flips the whole desktop between the dark and the light variant of the theme in use. A notification says which one is in use, and in a terminal each step prints a line of its own:

```text
quarkos theme                                           signal

✓ theme         signal, dark
✓ terminals     open windows recoloured
✓ wallpaper     haze, the dark picture
! login screen  stays light
! Brave         keeps its other theme

next
  quarkos theme sync    from a terminal: it asks for the password
```

A `!` is a step that did not follow, with the command that changes it. The login screen and Brave are the two steps that need the administrator password (the key has no terminal, so a small window asks for it). `quarkos theme --variant` with no word prints only `dark` or `light`, for scripts.

The switch keeps one link, `~/.config/quarkos/theme`, pointing at the folder of the theme and the mode in use (`/usr/share/quarkos/themes/NAME/MODE`, or `/etc/quarkos/themes/NAME/MODE` for a theme you added). That folder holds a colour file for each program, and the programs read their colours through the link. Nothing is copied into your home: changing the mode or the theme is moving a link and telling what is running to read its colours again.

| What | How it follows |
|---|---|
| GTK apps and the file chooser | the colour scheme and the `quarkos-dark` or `quarkos-light` GTK theme (links in `~/.local/share/themes`), set through `gsettings` |
| niri, waybar, mako, the lock screen | read their files through `~/.config/quarkos/theme`; niri, waybar and mako are reloaded |
| the wallpaper | the desktop shows `/etc/quarkos/background/dark.png` or `light.png`, the dark and the light picture of the same wallpaper, so the picture changes with the mode |
| Alacritty | `~/.config/quarkos/alacritty-theme.toml` is a link to the colour file, and every open Alacritty window reads it again by itself, live |
| Helix, btop, Atuin | their theme is named `quarkos` and is a link in their own config folder; a running `hx` and btop are told to reload |
| sofka (the Kubernetes interface) | `~/.config/sofka/conf.d/10-quarkos-skin.toml` is a link to the skin of the theme; a running sofka reads it with `:reload`. Your own `config.toml` wins over the skin |
| starship prompt, fzf, eza, `quarkos-control` | read the files of the theme and the mode before each prompt or each start |
| bat, so `cat` in a terminal | its theme is made of colour numbers that Alacritty sets from the theme, so text already on the screen changes too |
| `quarkos` commands and the status box | print with the terminal's own 16 colours and colour 16 of the 256 table, the accent, which Alacritty sets from the theme: text already on the screen changes with the theme too |

At login `quarkos theme init` runs from the session script: it makes the links match the current colour scheme and the theme of the machine, and points a btop or Atuin or Helix setting that names an old `quarkos-dark` or `quarkos-light` at `quarkos`. A theme file you put in those folders under another name is never touched.

### Brave: the one step that asks for a password

Brave takes its colours from a theme extension, and a theme has a single set of colours, so every theme has two (a dark and a light Brave theme) and a managed policy in `/etc/brave/policies/managed/10-quarkos-theme.json` names the one in use. A policy overrides the user, so that folder is **root-owned on purpose**: anything running as you could otherwise force-install extensions into Brave.

So after the rest of the desktop has switched, the switch asks for **the administrator password** for this one step:

- From a terminal, the command prints one muted line (this changes the system: it asks for the administrator password) and the question is asked right there. From the **Super+Shift+t** key there is no terminal, so a small floating window carries the prompt. Close it (or press Ctrl+C) to skip: the login screen and Brave then keep their other look and nothing else is affected. The password dialog names the unit `quarkos-run-theme`.
- `quarkos theme sync` makes the login screen and Brave match the current variant and asks again. Nothing asks for a password at login. `quarkos theme set` does the same in the same root run as the setting and the wallpaper links, so it asks once.
- What runs as root is `/usr/libexec/quarkos/brave-theme dark|light`: it copies the policy file of the theme in use and the mode over `10-quarkos-theme.json`. It takes no path and no other value. There is no polkit rule that lets it run without the password, and `quarkos check audit` fails if one appears.
- Brave reads the changed policy at once: the new theme is installed within seconds, with no restart. A policy file that is not world readable is silently ignored, which is why the helper sets mode 0644.

### Brave Search

search.brave.com is drawn in the colours of the theme too, as text only (no site icons next to the results, no picture cards) and with small corners instead of pills: the ground, the text and the greys of the look, and the accent of the theme for the links, the active tab and the buttons. It follows the dark or light look of the browser by itself. It is a custom filter of Brave's Shields (a local setting of your profile, not an extension), seeded for a new account and kept by `quarkos theme`: `set`, `apply` and `sync` replace the block between the two `! quarkos brave search` comment lines in the profile, and keep any rule you add outside it. Brave writes its settings when it closes, so with Brave running the command says the colours follow once it is closed (at the latest at the next login). Turning Developer mode off in Shields (Content filters) switches it off. To have the colours from the first page, quarkos also turns off Brave's cache of compiled filters (`brave://flags`, "Enable adblock DAT file caching", set to Disabled): with the cache on, a new profile shows them only after Brave has downloaded its filter lists, and a theme change is not picked up at the next start. A choice you make for that flag stays, except **Default**, which `quarkos theme` sets to Disabled again. If Brave Search renames its colour variables, the page falls back to its own colours.

### Updating the theme files

There is nothing to update: the theme files of your home are links into the theme folders, and they change with the image by themselves.

## The theme of the machine

The theme is one setting for the whole machine, like the wallpaper, and it is changed with one command:

```bash
quarkos theme list            # the themes, the one in use marked with *
quarkos theme current         # only the name of the one in use
quarkos theme set signal      # use signal (asks for the administrator password)
quarkos theme set iris        # and back
quarkos theme set signal --variant dark   # and the variant too
```

`set` asks for the administrator password itself, once, and prints a line for each step:

```text
quarkos theme                                           signal

this changes the system: it asks for the administrator password
✓ theme         signal, dark
✓ wallpaper     haze, in the colours of signal
✓ login screen  dark
✓ Brave         theme extension switched
✓ terminals     open windows recoloured
```

It writes `/etc/quarkos/theme.conf` as root, links the wallpaper of the new theme, makes the login screen dark or light like the variant, swaps Brave's policy, and applies the theme to the account you are in at once. Other accounts get it at their next login. `/etc` is kept when the image updates, so your choice stays. `list` and `current` print plain lines for scripts (`list` marks the one in use with `*`) and never ask for a password.

`/etc/quarkos/theme.conf` is three lines, and the commands above change them (the login line follows the variant, so there is no command for it):

| Key | What it is | Changed by |
|---|---|---|
| `theme=iris` | the theme of the machine: a folder of `/usr/share/quarkos/themes` or `/etc/quarkos/themes` | `quarkos theme set NAME` |
| `login=dark` | the look of the login screen, `dark` or `light`, always the variant of the last change | `quarkos theme set` and `--variant` |
| `wallpaper=haze` | the wallpaper; a theme's own default when the line is left out or names a wallpaper the theme does not have | `quarkos theme wallpaper set NAME` |

### The login screen and the lock screen

Both wear the theme you chose, with its accent. The lock screen follows the live dark or light variant of your session. The login screen is shown before anyone is logged in, so it cannot ask your session: it reads the `login=` line of `/etc/quarkos/theme.conf`, which `quarkos theme set` and every change of variant write as root (the same password prompt as Brave's). The default theme is iris, dark, so a new machine starts with a dark login screen, and changing to signal light makes the login screen signal and light as well.

### The boot screens have no theme

The boot menu (GRUB), the disk unlock screen and the boot splash (Plymouth) are neutral: the dark ground, the wordmark in the text colour, and greys, with no accent. They are the same for iris, signal and a theme you add, and they stay dark when you change to the light variant. The unlock screen and the splash live in the initramfs, which a running machine cannot change, so they could not follow a theme, and a menu that did would disagree with them. The theme, with its accent, starts at the login screen.

## Wallpaper

The wallpaper is one setting for the machine: the desktop, the lock screen and the login screen show the same one, each in the dark or the light picture to match its own mode. There are six, drawn from the colours of the theme in use, and the same name in another theme is the same drawing in other colours:

```bash
quarkos theme wallpaper list              # the wallpapers of the theme in use, the current one marked with *
quarkos theme wallpaper current           # only the name of the current one
quarkos theme wallpaper set silk          # use silk everywhere (asks for the administrator password)
```

`set` prints one line for the change:

```text
quarkos theme wallpaper                                 signal

this changes the system: it asks for the administrator password
✓ wallpaper     silk
· the desktop, the lock screen and the login screen show it
```

| Name | What it is |
|---|---|
| `haze` | **Haze**: a soft light with a faint accent bloom in it and darker edges, with fine grain. The calmest, and the default |
| `contours` | **Contours**: the map lines of a soft landscape, one contour in the accent colour |
| `layers` | **Layers**: five flat waves in stepped neutrals, the crest of one in the accent colour |
| `silk` | **Silk**: a ribbon of fine smooth curves that twist as they cross, one curve in the accent colour |
| `veil` | **Veil**: seven overlapping flat translucent folds with a fine edge each, one edge in the accent colour |
| `shock` | **Shock**: shells of small dots expanding from a point, thinning and shrinking outward, with gaps where the blast was weak |

Each is drawn by `design/wallpapers.py` from the tokens of the theme: lines and shapes in the text colour on the ground, with the accent in one line or one glow. Each has a dark and a light drawing. The dark ones sit on the canvas. The light ones sit on a ground a step darker than the windows, so a window never merges with the wallpaper. The image renders them for every theme of the image as `NAME-dark.png` and `NAME-light.png` in the `wallpapers` folder of the theme, and `quarkos theme add` renders them for a theme you add.

The choice is two links in `/etc/quarkos/background`, and they name the dark and the light picture of the same wallpaper (they used to name one dark picture for both themes):

| Link | Read by |
|---|---|
| `dark.png` | the desktop and the lock screen in the dark theme, and the login screen in the dark look |
| `light.png` | the desktop and the lock screen in the light theme, and the login screen in the light variant |

Nothing else names a wallpaper file: the desktop, the lock screen and the login screen all read those two links, so they cannot drift apart, and the theme switch needs no wallpaper step of its own. `quarkos theme set` points the links at the same wallpaper of the new theme, or at the new theme's own default if it has no wallpaper of that name. `/etc` is kept when the image updates, so your choice stays. `quarkos check audit` fails if any file names a wallpaper directly, or if the two links do not name the two pictures of one wallpaper. `set` changes the links as root (it asks for the administrator password itself, in the unit `quarkos-run-wallpaper`) and then shows the new picture on the running desktop at once; the lock and login screens read the link the next time they appear.

To add a wallpaper to the image, add a function to `design/wallpapers.py` (it returns SVG, dark and light, from the design tokens), add its name to `NAMES` and `DESCRIPTIONS`, and rebuild; the image build renders every SVG into the two PNGs for every theme. See [Generators](/design/generators/) for the rest of the generated files.

## The look of each screen

The bar is transparent with square, filled buttons: in the dark theme the buttons are the window colour, in the light theme a tan a step darker than the wallpaper. The active workspace is the one button in the solid accent colour, and every window and every tab has the same 1 px quiet grey line. The tab in focus is the solid accent colour, and the focus of a window is its opacity (the others are drawn at 60 %), so there is no loud border. The VPN button is the same button in every state: only its shield (which changes shape) and its count change colour. Notifications are the window colour with a hairline.

The lock screen shows the wallpaper too, in both themes: one square box (the terminal's colour in the light theme, the window colour in the dark one) with the time and the date, the user name and a password field, and the wordmark floating over the bottom of the screen.

<img class="shot on-dark" src="/shots/lock-dark.png" width="1280" height="800" alt="The lock screen in the dark theme: a square box with the user name, a password field, the time and the date, over the wallpaper" loading="lazy" />
<img class="shot on-light" src="/shots/lock-light.png" width="1280" height="800" alt="The lock screen in the light theme: a light square box over the wallpaper" loading="lazy" />

## The login screen

One square box: the time and the date at the top, then a user name field and a password field, each an underlined line and not a box, and a line for the message, which is centred. The message line is always there, so a wrong-password message does not move the box. The field you type in gets one thin accent line. The help text of an empty field ("Username", "Password", "Security key PIN") is a soft grey, and what you type is in the text colour. The wordmark (the word in the text colour and a circle in the accent colour) is not in the box: it floats over the bottom of the screen, with a soft shadow so it can be read over any wallpaper. The box is the terminal's colour in the light look and the window colour in the dark one. It is dark or light like your last change of variant, see above. See [Boot and login](/use/boot-and-login/#the-greeter).

## The lock screen

The same box: the time and the date, the user name, the password field and the message line, with the wordmark floating over the bottom of the screen. With a [security key](/use/security-key/) plugged in the field asks for its PIN ("Security key PIN", with a small hardware key at the right end of the field, in the accent colour), with a link in the accent colour over to the password. With more than one monitor, the box is on the one that has the keyboard. It follows the dark or light theme of your session (`gtklock.css` and `wordmark.png` in `~/.config/quarkos/theme`), and Enter unlocks. It starts with Super+Ctrl+l, from `/usr/libexec/quarkos/idle` and before suspend.
