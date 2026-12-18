---
title: "Key bindings"
description: "The sway and kitty key bindings of quarkos, grouped by what they do."
---

`Super` is the Windows key. The sway bindings are in `/etc/sway/config`. **Alt is left alone by sway on purpose**: kitty uses it for panes and tabs (see [kitty](#kitty)). A `~/.config/sway/config` of your own replaces the system file entirely, so copy it there to start from it. Extra settings that should keep the system file go in `~/.config/sway/config.d/*.conf`, which is read last.

## Apps

| Keys | Action |
|---|---|
| <kbd>Super</kbd> <kbd>Space</kbd> | terminal (kitty) |
| <kbd>Ctrl</kbd> <kbd>Alt</kbd> <kbd>Return</kbd> | the default terminal through `xdg-terminal-exec` |
| <kbd>Super</kbd> <kbd>Return</kbd> | browser (Brave Origin); there is no program launcher |
| <kbd>Super</kbd> <kbd>n</kbd> | [quarkos-control](/use/control/): the control center of the machine, 16 sections |
| <kbd>Super</kbd> <kbd>Shift</kbd> <kbd>t</kbd> | [switch between dark and light](/use/look/) |
| <kbd>Super</kbd> <kbd>Ctrl</kbd> <kbd>l</kbd> | lock the screen |
| <kbd>Super</kbd> <kbd>Shift</kbd> <kbd>l</kbd> | the [session menu](#the-session-menu): lock, log out, suspend, restart, shut down |
| <kbd>Super</kbd> <kbd>Shift</kbd> <kbd>c</kbd> | reload the sway configuration |

## Windows

| Keys | Action |
|---|---|
| <kbd>Super</kbd> <kbd>h</kbd> <kbd>j</kbd> <kbd>k</kbd> <kbd>l</kbd> or the arrows | move focus |
| <kbd>Super</kbd> <kbd>Shift</kbd> <kbd>h</kbd> <kbd>j</kbd> <kbd>k</kbd> or the arrows | move the window (to the right only with the arrow: <kbd>Super</kbd> <kbd>Shift</kbd> <kbd>l</kbd> is the session menu) |
| <kbd>Super</kbd> <kbd>Shift</kbd> <kbd>q</kbd> | close the window |
| <kbd>Super</kbd> <kbd>b</kbd> / <kbd>Super</kbd> <kbd>v</kbd> | split horizontally / vertically |
| <kbd>Super</kbd> <kbd>s</kbd> / <kbd>w</kbd> / <kbd>e</kbd> | stacking / tabbed / toggle split layout |
| <kbd>Super</kbd> <kbd>f</kbd> | fullscreen |
| <kbd>Super</kbd> <kbd>Shift</kbd> <kbd>Space</kbd> | toggle floating |
| <kbd>Super</kbd> <kbd>a</kbd> | focus the parent container |
| <kbd>Super</kbd> <kbd>r</kbd> | resize mode (<kbd>h</kbd> <kbd>j</kbd> <kbd>k</kbd> <kbd>l</kbd> or arrows, <kbd>Return</kbd> or <kbd>Esc</kbd> leaves) |
| <kbd>Super</kbd> <kbd>Shift</kbd> <kbd>-</kbd> / <kbd>Super</kbd> <kbd>-</kbd> | send to / show the scratchpad |

## Workspaces

| Keys | Action |
|---|---|
| <kbd>Super</kbd> <kbd>1</kbd> to <kbd>9</kbd> | go to workspace. With an external screen it is the main one: 1 to 5 are on it and 6 to 9 on the laptop panel, wherever the focus is. With no external screen the laptop panel has 1 to 9, and 1 to 5 move to the external screen when it is plugged in and come back when it is unplugged |
| <kbd>Super</kbd> <kbd>Shift</kbd> <kbd>1</kbd> to <kbd>9</kbd> | move the window to workspace |
| <kbd>Super</kbd> <kbd>[</kbd> / <kbd>]</kbd> | previous / next workspace |
| <kbd>Super</kbd> <kbd>Shift</kbd> <kbd>[</kbd> / <kbd>]</kbd> | move the window to the previous / next workspace |
| <kbd>Super</kbd> <kbd>Tab</kbd> | back to the last workspace |

## Screenshots and media keys

Screenshots go to `~/downloads/screenshots` and onto the clipboard, with a notification.

| Keys | Action |
|---|---|
| <kbd>Print</kbd> | select an area |
| <kbd>Shift</kbd> <kbd>Print</kbd> | the whole screen |
| <kbd>Super</kbd> <kbd>Print</kbd> | a window |
| volume, mute, microphone mute, brightness keys | work while the screen is locked, and each shows its result in a [notification](/use/notifications/) |

The screen locks after 5 minutes and before suspend, and the display switches off after 10 minutes (on a virtual machine it never does). On battery the screen dims after 30 seconds. All the times are yours to change in the Power section of [quarkos-control](/use/control/#power-when-to-turn-things-off).

## The session menu

<kbd>Super</kbd> <kbd>Shift</kbd> <kbd>l</kbd> opens a small window in the middle of the screen with five actions, each on one letter:

| Key | Action | |
|---|---|---|
| <kbd>l</kbd> | Lock | acts at once |
| <kbd>o</kbd> | Log out | closes this session and its programs |
| <kbd>s</kbd> | Suspend | the screen locks first |
| <kbd>r</kbd> | Restart | installs a downloaded update, if there is one |
| <kbd>p</kbd> | Shut down | powers off |

Everything except Lock asks once more: the line says "Enter again to confirm", and <kbd>Enter</kbd> or the same letter again does it. <kbd>Esc</kbd> or any other key cancels. It is the same window as `quarkos-control session`, so logging out is <kbd>Super</kbd> <kbd>Shift</kbd> <kbd>l</kbd>, <kbd>o</kbd>, <kbd>o</kbd>.

## kitty

kitty has its own panes and tabs on the Alt keys, so there is no tmux. Inside kitty these take the place of the shell's own Alt keys with the same name (zsh's `Alt+.` and `Alt+,`, which insert the last argument of the previous command, and `Alt+1` to `Alt+9`, a numeric argument).

| Keys | Action |
|---|---|
| <kbd>Alt</kbd> <kbd>h</kbd> <kbd>j</kbd> <kbd>k</kbd> <kbd>l</kbd> | focus the pane to the left, below, above, right |
| <kbd>Alt</kbd> <kbd>=</kbd> / <kbd>Alt</kbd> <kbd>-</kbd> | new pane side by side / stacked, in the current directory |
| <kbd>Alt</kbd> <kbd>Shift</kbd> <kbd>h</kbd> <kbd>j</kbd> <kbd>k</kbd> <kbd>l</kbd> | resize the pane |
| <kbd>Alt</kbd> <kbd>Space</kbd> | new tab in the current directory |
| <kbd>Alt</kbd> <kbd>.</kbd> / <kbd>Alt</kbd> <kbd>,</kbd> | next / previous tab |
| <kbd>Alt</kbd> <kbd>Shift</kbd> <kbd>.</kbd> / <kbd>Alt</kbd> <kbd>Shift</kbd> <kbd>,</kbd> | move the tab forward / backward |
| <kbd>Alt</kbd> <kbd>1</kbd> to <kbd>9</kbd> | go to tab |
| <kbd>Alt</kbd> <kbd>Shift</kbd> <kbd>r</kbd> or <kbd>Ctrl</kbd> <kbd>b</kbd> then <kbd>r</kbd> | rename the tab |
| <kbd>Alt</kbd> <kbd>/</kbd> | the scrollback in a pager (search with <kbd>/</kbd>, quit with <kbd>q</kbd>) |
| <kbd>Ctrl</kbd> <kbd>b</kbd> then <kbd>Shift</kbd> <kbd>s</kbd> | type into every pane of the tab at once |
| <kbd>F12</kbd> | pass every key to the program inside (a remote kitty or tmux) until <kbd>F12</kbd> again |

## Touchpad

Tap to click, two-finger scroll in the **traditional direction** (move the fingers down to scroll down, like a scroll wheel, not like a phone), and the left and right buttons pressed together make a middle click. For the other direction, put `natural_scroll enabled` in an `input type:touchpad` block of a file in `~/.config/sway/config.d/`.
