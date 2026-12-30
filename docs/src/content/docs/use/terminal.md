---
title: "Terminal"
description: "Alacritty: a borderless, slightly transparent terminal with the dark and light colours of quarkos, its clipboard, and how to change its settings."
---

The terminal is [Alacritty](https://alacritty.org). **Super+Space** opens one, and `Ctrl+Alt+Return` opens the default terminal through `xdg-terminal-exec`. It starts zsh as a login shell, with the starship prompt and the status box ([Updates](/use/updates/#the-status-box)).

<img class="shot on-dark" src="/shots/alacritty-dark.png" width="1280" height="800" alt="An Alacritty window in the dark theme, floating on the wallpaper: a file listing, a git log and the colour palette" loading="lazy" />
<img class="shot on-light" src="/shots/alacritty-light.png" width="1280" height="800" alt="An Alacritty window in the light theme" loading="lazy" />

Alacritty draws one terminal per window and nothing else: no tabs, no panes, no menus. Tiles, stacks and tabs are sway's job and work for every program, not only for terminals: see [Windows and workspaces](/use/windows/).

## What is set

The settings are in `/etc/alacritty/alacritty.toml`.

| Setting | Value |
|---|---|
| Window | no title bar or frame (sway draws a 1 px border), 10 px of padding, 110 by 30 characters when it floats |
| Opacity | 0.96: the wallpaper shows through very slightly |
| Font | JetBrainsMono Nerd Font Mono, 10 pt, SemiBold for bold text |
| Scrollback | 100,000 lines |
| Cursor | a block that does not blink, hollow while the window has no focus |
| Shell | `/usr/bin/zsh -l` |
| Bell | zsh does not ring it for the errors of its own line editor (`unsetopt BEEP`), so a bell means that a program asked for you: in sway it turns the tab of a window that is not in focus red ([Windows](/use/windows/)) |
| `TERM` | `xterm-256color`: the package has no terminfo of its own, and the name Alacritty would use is missing on most hosts you connect to |

The keys are Alacritty's own defaults ([Key bindings](/use/keys/#alacritty)).

## Colours

The colours are not in that file. It imports `~/.config/quarkos/alacritty-theme.toml`, a link that `quarkos theme` points at the `alacritty.toml` of the dark or the light folder of the theme in use (`/usr/share/quarkos/themes/NAME/MODE/`, [Look](/use/look/)). Alacritty watches the file, so **Super+Shift+t** changes the colours of every open window at once, with no restart, and so does `quarkos theme set`. The files are generated from the theme, like the rest of the desktop ([Generators](/design/generators/)).

**What is already on the screen changes too.** The prompt, `ls` and `cat` (bat) do not print hex colours: they use the terminal's 16 colours and four more slots of the 256-colour table (16 the accent, 17 the second accent, 18 the strong line, 19 numbers in code), which the `alacritty.toml` of the theme sets. Alacritty paints a colour that is a number again when the palette changes, so the text printed before **Super+Shift+t** takes the new colours as well. A program that prints a 24-bit colour (`38;2;R;G;B`) keeps it until the line scrolls away: that is how the terminal works, so the tools of quarkos avoid it.

## Clipboard

**Text.** Selecting text with the mouse copies it to the clipboard, and **Ctrl+Shift+C** and **Ctrl+Shift+V** copy and paste. The middle button pastes the selection, as in any Wayland program. A program inside the terminal may also *put* text on the clipboard with the OSC 52 escape sequence (Helix does it over ssh), so a copy made on a remote host arrives on your clipboard. Programs may not *read* the clipboard that way: Alacritty's manual warns that any program could then take what you copied.

**Images.** A terminal shows text, so Alacritty can neither display an image nor paste one: pasting a picture into it inserts nothing. The clipboard itself holds images without trouble, and the screenshot keys put the picture there ([Key bindings](/use/keys/#screenshots-and-media-keys)); paste it into Brave or any other program that takes images. From a shell, `wl-clipboard` is in the image:

```bash
wl-copy --type image/png < picture.png    # put a file on the clipboard
wl-paste --list-types                     # what the clipboard holds
wl-paste --type image/png > clipboard.png # save the image on it
```

## Changing the settings

A `~/.config/alacritty/alacritty.toml` of your own **replaces** the system file entirely. Start from a copy and keep the `import` line, or the colours follow the theme no more:

```bash
mkdir -p ~/.config/alacritty
cp /etc/alacritty/alacritty.toml ~/.config/alacritty/
```

Alacritty reads the file again when it changes, in every open window. One window can take a setting for its own life on the command line, for example a solid background: `alacritty -o window.opacity=1`.
