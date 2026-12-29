---
title: "Windows and workspaces"
description: "Tiles, stacks and tabs in sway, how to give a workspace a name, and what happens to the names."
---

sway arranges the windows, so every program gets the same layouts: tiles side by side, a stack of title bars, or tabs. Terminals have no panes or tabs of their own ([Terminal](/use/terminal/)), and an editor next to a log next to `btop` is three windows on one workspace.

## Tiles

A new window opens next to the focused one and takes half of its space. **Super+b** and **Super+v** choose how the next window splits the focused one, side by side or one above the other. Move focus with **Super+h j k l** or the arrows, move a window with **Super+Shift** and the same keys, and resize in the resize mode (**Super+r**).

<img class="shot on-dark" src="/shots/desktop-dark.png" width="1280" height="800" alt="Three tiled Alacritty windows in the dark theme: Helix on the left, in focus, a file listing and btop on the right, a little faded, and a bar with the workspaces 1: code, 2: ops and 3: notes" loading="lazy" />
<img class="shot on-light" src="/shots/desktop-light.png" width="1280" height="800" alt="The same three tiled windows in the light theme" loading="lazy" />

## Stacking

**Super+s** puts the windows of the container into a stack: one window is shown, and the title of every other one is a line above it. Move up and down the stack with **Super+j** and **Super+k** (or the arrows). The title is the one the program in the window sets; `alacritty --title NAME` sets one by hand.

<img class="shot on-dark" src="/shots/layout-stacked-dark.png" width="1280" height="800" alt="Three windows in a stack in the dark theme: the titles hx alacritty.toml, btop and ~/src/quarkos in three lines, the selected one filled with the accent colour, and the Helix window below them" loading="lazy" />
<img class="shot on-light" src="/shots/layout-stacked-light.png" width="1280" height="800" alt="The same stack in the light theme" loading="lazy" />

## Tabs

**Super+w** is the same with the titles side by side, like the tabs of a browser. Move between them with **Super+h** and **Super+l** (or the arrows).

**How the titles look.** The title bars are about 30 px high and the title starts at the left. Every tab, every stacked row and every window has the same normal line, a quiet grey, around it, in focus or not, so there is a line under the tabs too. The tab in focus is the solid accent colour, like the active workspace button of the bar. The other tabs have the fill of an inactive workspace button and the normal text colour. A tab whose terminal rang the bell has a soft red fill with red text, until you look at it. The terminal sets its own title, so a tab says `~/work/quarkos` while the prompt waits and `nvim ci/lib.sh` while a command runs (the first 40 characters of the command, with control characters shown as `^[`). Only zsh with the quarkos configuration does this; a program that is not a shell, such as Helix on its own, keeps its own title.

**The focus is the fade.** No window has a coloured border. The window in focus is drawn at full strength and every other window at 60 % opacity, so you see where you are in tiles, stacks and tabs alike. sway has no opacity by focus state of its own: `/usr/libexec/quarkos/sway-focus-fade`, started by the sway config, sets it again at every change of focus. Its title fades with a window, but the tabs and rows that are not shown stay at full strength so the titles of a group stay readable. To change the level, put one number from 0.2 to 1 in `~/.config/quarkos/fade.conf` (`1` switches it off); it is read at the next change of focus.

<img class="shot on-dark" src="/shots/layout-tabbed-dark.png" width="1280" height="800" alt="Three windows as tabs in the dark theme: the tab btop is selected, filled with the accent colour, and btop fills the window" loading="lazy" />
<img class="shot on-light" src="/shots/layout-tabbed-light.png" width="1280" height="800" alt="The same tabs in the light theme" loading="lazy" />

## Windows that float

Dialogs float in the middle of the screen: the file dialog, the password prompt, and a window an extension opens of its own, such as Bitwarden popped out, which keeps the size the extension asks for. A web app installed from Brave is named the same way as an extension's window, so it floats too. The small windows that Google Meet and Microsoft Teams open for a call float as well. **Super+Shift+Space** tiles a floating window and floats a tiled one.

**Super+e** goes back to tiles. The layouts nest: a stack can sit next to a tile, and **Super+a** selects the container that holds the focused window, so a move or a resize then acts on the whole stack. The keys are listed in [Key bindings](/use/keys/#windows).

## Workspaces

**Super+1** to **Super+9** go to a workspace, and **Super+Shift+1** to **9** send the focused window there. The bar shows the workspaces that have windows, and the one you are on.

### Naming a workspace

**Super+Shift+r** names the workspace you are on. A small window opens in the middle of the screen with the current name filled in: type the name and press Enter. An empty name goes back to the bare number, and Ctrl+C keeps what was there.

<img class="shot on-dark" src="/shots/workspace-rename-dark.png" width="1280" height="800" alt="The rename window over the desktop in the dark theme: the workspace number, a line of help and the field 1: code" loading="lazy" />
<img class="shot on-light" src="/shots/workspace-rename-light.png" width="1280" height="800" alt="The rename window in the light theme" loading="lazy" />

The workspace is then called `3: mail`, and the bar shows all of that. **The number stays in front, so the keys do not change**: **Super+3** still goes to it, because the key asks for the workspace *number* 3. For a script, `quarkos workspace mail` does the same without a question, and `quarkos workspace ""` takes the name away.

Things to know:

- A name is at most 24 characters. Quotes, backslashes, semicolons and commas are dropped, because sway would read them as part of a command.
- sway removes a workspace that has no windows when you leave it, and its name with it. Names are kept while the session runs, and a new session starts with the numbers again.
- The rules that send workspaces 1 to 5 to the external screen and 6 to 9 to the laptop panel match the plain numbers. A workspace you named **before** the screen was plugged in stays where it is, and the screen gets an empty workspace with the plain number; **Super+3** goes to the named one. Name the workspaces after the screens are connected to avoid this.
