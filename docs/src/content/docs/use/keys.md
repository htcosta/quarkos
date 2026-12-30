---
title: "Key bindings"
description: "The sway and Alacritty key bindings of quarkos, grouped by what they do."
---

`Super` is the Windows key. The sway bindings are in `/etc/sway/config`. **Alt is left alone by sway on purpose**: the shell and Helix use it. A `~/.config/sway/config` of your own replaces the system file entirely, so copy it there to start from it. Extra settings that should keep the system file go in `~/.config/sway/config.d/*.conf`, which is read last.

## Apps

| Keys | Action |
|---|---|
| <kbd>Super</kbd> <kbd>Space</kbd> | terminal ([Alacritty](#alacritty)) |
| <kbd>Ctrl</kbd> <kbd>Alt</kbd> <kbd>Return</kbd> | the default terminal through `xdg-terminal-exec` |
| <kbd>Super</kbd> <kbd>Return</kbd> | browser (Brave Origin); there is no program launcher |
| <kbd>Super</kbd> <kbd>n</kbd> | [quarkos-control](/use/control/): the control center of the machine, 17 sections |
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
| <kbd>Super</kbd> <kbd>s</kbd> / <kbd>w</kbd> / <kbd>e</kbd> | stacking / tabbed / toggle split layout (see [Windows and workspaces](/use/windows/)) |
| <kbd>Super</kbd> <kbd>f</kbd> | fullscreen |
| <kbd>Super</kbd> <kbd>Shift</kbd> <kbd>Space</kbd> | toggle floating |
| <kbd>Super</kbd> <kbd>a</kbd> | focus the parent container |
| <kbd>Super</kbd> <kbd>r</kbd> | resize mode (<kbd>h</kbd> <kbd>j</kbd> <kbd>k</kbd> <kbd>l</kbd> or arrows, <kbd>Return</kbd> or <kbd>Esc</kbd> leaves) |
| <kbd>Super</kbd> <kbd>Shift</kbd> <kbd>-</kbd> / <kbd>Super</kbd> <kbd>-</kbd> | send to / show the scratchpad |

## Workspaces

| Keys | Action |
|---|---|
| <kbd>Super</kbd> <kbd>1</kbd> to <kbd>9</kbd> | go to workspace. With an external screen it is the main one: 1 to 5 are on it and 6 to 9 on the laptop panel, wherever the focus is. With no external screen the laptop panel has 1 to 9, and 1 to 5 move to the external screen when it is plugged in and come back when it is unplugged. Closing the lid with an external screen turns the laptop panel off, so its workspaces move to the external screen until you open the lid |
| <kbd>Super</kbd> <kbd>Shift</kbd> <kbd>1</kbd> to <kbd>9</kbd> | move the window to workspace |
| <kbd>Super</kbd> <kbd>[</kbd> / <kbd>]</kbd> | previous / next workspace |
| <kbd>Super</kbd> <kbd>Shift</kbd> <kbd>[</kbd> / <kbd>]</kbd> | move the window to the previous / next workspace |
| <kbd>Super</kbd> <kbd>Tab</kbd> | back to the last workspace |
| <kbd>Super</kbd> <kbd>Shift</kbd> <kbd>r</kbd> | [name the workspace](/use/windows/#naming-a-workspace) you are on ("3: mail"); the number stays, so <kbd>Super</kbd> <kbd>3</kbd> still goes there |

## Screenshots and media keys

Screenshots go to `~/inbox/screenshots` and onto the clipboard, with a notification.

| Keys | Action |
|---|---|
| <kbd>Print</kbd> | select an area |
| <kbd>Shift</kbd> <kbd>Print</kbd> | the whole screen |
| <kbd>Super</kbd> <kbd>Print</kbd> | a window |
| <kbd>Super</kbd> <kbd>m</kbd> | before a call: the microphone of a Bluetooth headset on or off. While it is on the sound is mono, and a red microphone shows in the bar |
| volume, mute, microphone mute, brightness keys | work while the screen is locked, and each shows its result in a [notification](/use/notifications/) |

The screen locks after 5 minutes and before suspend, and the display switches off after 10 minutes (on a virtual machine it never does). On battery the screen dims after 30 seconds and the computer suspends after 15 minutes; on mains power it does not suspend by itself. All the times are yours to change in the Power section of [quarkos-control](/use/control/#power-when-to-turn-things-off).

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

## Alacritty

Alacritty has no panes or tabs of its own: sway tiles, stacks and tabs the windows ([Windows and workspaces](/use/windows/)), so every key with <kbd>Alt</kbd> is the program's own. These are Alacritty's default keys, which quarkos keeps. The config is [described on its own page](/use/terminal/).

| Keys | Action |
|---|---|
| <kbd>Ctrl</kbd> <kbd>Shift</kbd> <kbd>c</kbd> / <kbd>v</kbd> | copy / paste. Selecting text with the mouse copies it too, and the middle button (or <kbd>Shift</kbd> <kbd>Insert</kbd>) pastes the selection |
| <kbd>Ctrl</kbd> <kbd>Shift</kbd> <kbd>f</kbd> / <kbd>b</kbd> | search the scrollback forward / backward (<kbd>Enter</kbd> for the next match, <kbd>Esc</kbd> leaves) |
| <kbd>Ctrl</kbd> <kbd>Shift</kbd> <kbd>Space</kbd> | vi mode: move with <kbd>h</kbd> <kbd>j</kbd> <kbd>k</kbd> <kbd>l</kbd>, select with <kbd>v</kbd>, copy with <kbd>y</kbd>, search with <kbd>/</kbd> |
| <kbd>Ctrl</kbd> <kbd>Shift</kbd> <kbd>o</kbd> | label every link on screen with a letter, then open one by typing it |
| <kbd>Shift</kbd> <kbd>PageUp</kbd> / <kbd>PageDown</kbd> | scroll a page; <kbd>Shift</kbd> <kbd>Home</kbd> / <kbd>End</kbd> go to the top and the bottom |
| <kbd>Ctrl</kbd> <kbd>=</kbd> / <kbd>-</kbd> / <kbd>0</kbd> | bigger, smaller, back to the normal font size |
| <kbd>Ctrl</kbd> <kbd>l</kbd> | clear the screen |

## Touchpad

Tap to click, two-finger scroll in the **traditional direction** (move the fingers down to scroll down, like a scroll wheel, not like a phone), and the left and right buttons pressed together make a middle click. For the other direction, put `natural_scroll enabled` in an `input type:touchpad` block of a file in `~/.config/sway/config.d/`.
