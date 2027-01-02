---
title: "Windows and workspaces"
description: "Columns that scroll in niri, tabs in a column, how to give a workspace a name, and what happens to the names."
---

[niri](https://github.com/niri-wm/niri) arranges the windows, for every program in the same way: in columns beside each other, on a strip that goes on past the edge of the screen. Opening a window never makes another one smaller. Terminals have no panes or tabs of their own ([Terminal](/use/terminal/)), and an editor next to a log next to `btop` is three columns on one workspace.

## Columns

A new window opens as a column to the right of the focused one and takes half of the screen. With more columns than fit, the strip scrolls so that the focused one is in view. Move the focus with **Super+h j k l** or the arrows, and a column or a window with **Super+Shift** and the same keys.

- **Super+r** goes through the widths of a column: a third, half, two thirds, the whole screen. **Super+-** and **Super+=** change it in steps of 10 %, and **Super+e** gives it the whole width and back.
- **Super+b** puts the window into the column on its left, below what is there, or takes it out of its column to the left. **Super+v** does the same to the right.
- **Super+c** brings the column to the middle of the screen, **Super+f** is fullscreen.
- **Super+o** shows all workspaces and windows from a distance. Pick one with the mouse or the arrows, and press it again to go back.

<img class="shot on-dark" src="/shots/desktop-dark.png" width="1280" height="800" alt="Three Alacritty windows in the dark theme: Helix on the left, in focus, a file listing and btop on the right, a little faded, and a bar with the workspaces 1: code, 2: ops and 3: notes" loading="lazy" />
<img class="shot on-light" src="/shots/desktop-light.png" width="1280" height="800" alt="The same three windows in the light theme" loading="lazy" />

## Tabs

**Super+w** shows the windows of a column as tabs: one at a time, each with the whole height. A line at the top of the column has a part for each tab, and the one that is shown has the accent colour. Move between them with **Super+j** and **Super+k**. The same key puts them below each other again.

The title of a window is the one its program sets. A terminal with the quarkos shell says `~/work/quarkos` while the prompt waits and `nvim ci/lib.sh` while a command runs (the first 40 characters of the command, with control characters shown as `^[`). A program that is not a shell, such as Helix on its own, keeps its own title.

**The focus is the fade.** Every window has the same thin grey line around it, in focus or not. The window in focus is drawn at full strength and every other window at 60 % opacity. The line of a window whose program rang the bell, and its tab, turn red until you look at it. For another level, put a rule of your own in `~/.config/niri/local.kdl` (`1.0` switches it off):

```kdl
window-rule {
    match is-focused=false
    opacity 0.8
}
```

## Windows that float

Dialogs float in the middle of the screen: the file dialog, the password prompt, and a window an extension opens of its own, such as Bitwarden popped out, which keeps the size the extension asks for. A web app installed from Brave is named the same way as an extension's window, so it floats too. The small windows that Google Meet and Microsoft Teams open for a call float as well. **Super+Shift+Space** puts a floating window back into the row and floats one of the row.

The keys are listed in [Key bindings](/use/keys/#windows).

## Workspaces

Workspaces are above each other, and each screen has its own. There is always an empty one at the end: put a window there and a new empty one follows. One that loses its last window goes away, and those below it move up. **Super+1** to **Super+9** go to a workspace of the screen by its place, and **Super+Shift+1** to **9** send the focused window there; a number past the end is the empty one. The bar shows the workspaces that have windows, and the one you are on.

When a screen is unplugged its workspaces move to another screen, and they go back when it returns. A closed lid turns the laptop panel off when another screen is on.

### Naming a workspace

**Super+Shift+r** names the workspace you are on. A small window opens in the middle of the screen with the current name filled in: type the name and press Enter. An empty name takes it away, and Ctrl+C keeps what was there.

<img class="shot on-dark" src="/shots/workspace-rename-dark.png" width="1280" height="800" alt="The rename window over the desktop in the dark theme: the workspace number, a line of help and the field 1: code" loading="lazy" />
<img class="shot on-light" src="/shots/workspace-rename-light.png" width="1280" height="800" alt="The rename window in the light theme" loading="lazy" />

The bar then shows `3 mail`. **The keys do not change**: **Super+3** still goes to the third workspace. For a script, `quarkos workspace mail` does the same without a question, and `quarkos workspace ""` takes the name away.

Things to know:

- A name is at most 24 characters, cannot be only a number, and two workspaces cannot have the same one.
- A workspace with a name stays when its last window closes, until you take the name away. Names are kept while the session runs, and a new session starts without them.
