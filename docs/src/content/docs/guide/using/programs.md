---
title: "Programs in the image"
description: "The desktop, terminal, editor and system tools that ship in the image, and why."
sidebar:
  order: 40
---

The package list is short on purpose; anything that is not named here is not in the image. See [How quarkos decides](/guide/philosophy/).

| Area | Program |
|---|---|
| Session | greetd with `quarkos-greeter` (in the `cage` kiosk compositor), sway, swayidle, gtklock (the lock screen, started by `quarkos-lock`), swaybg |
| Root shell | `run0 -i` (or `sudo -i`, the alias) opens zsh with the same prompt as your account; the user name `root` shows in red. run0 is told not to colour the terminal red and its prompt emoji is dropped. Helix has the quarkos theme for root too (`/root/.config/helix`, copied from `/etc/skel` once) |
| Bar, notifications | waybar (transparent; workspace buttons on the left, and on the right the date and time, on a laptop the battery percentage, and a gear that opens the control center), mako. There is no program launcher: start programs from a terminal, Super+Return starts the browser |
| Screenshots, clipboard | grim, slurp, wl-clipboard. There is **no clipboard history** on purpose: nothing records what you copy (passwords included), the clipboard holds the last thing you copied and nothing else |
| Terminal and shell | kitty (tabs at the bottom, each a square button that floats inside the window: `~/.config/kitty/tab_bar.py`), zsh, starship, atuin, fzf, ripgrep, fd, jq, btop. A new account has **no bash dot files** (`.bashrc`, `.bash_profile`, `.bash_logout`, `.bashrc.d`): zsh is the shell, and a login bash still gets mise and the eza `ls` from `/etc/profile.d` |
| Editor, files | Helix, Yazi (no icons), eza (the `ls` of the shell, in the theme colours, no icons) |
| Browser | Brave Origin (confined, see [SELinux](/guide/security/selinux/)). It is the default browser system-wide (`/etc/xdg/mimeapps.list`), and its "make me the default browser" prompt is switched off by policy: that action runs `xdg-settings`, which writes `~/.config/mimeapps.list`, and the confined browser may not write there |
| Network | NetworkManager, nftables, systemd-resolved (DNS over TLS), chrony (NTS). VPN clients: NetBird and Twingate, with a bar entry each (`netbird up`, `twingate setup` to log in) |
| Hardware (and [`quarkos-control`](/guide/using/control/) to drive it) | PipeWire and WirePlumber, bluez, bolt, fwupd, brightnessctl, `ModemManager` removed by decision |
| Security | USBGuard, SELinux (enforcing), YubiKey support (`pcscd`, `ykman`), grype and betterleaks scans |
| Containers | podman |
| Passwords | the 1Password CLI (`op`) |
| Tools per user | mise (the tool list is yours, see [mise tools and provenance](/guide/security/developer-tools/)) |

Not in the image on purpose: GNOME, GDM, Flatpak, toolbox, Neovim, vim, tmux, nano, Alacritty, firewalld, sudo, the package manager at runtime, and **man pages and the `man` command** (the manuals are read online; `--help` and `tldr`-style tools still work). Also gone: `git-lfs` (git itself stays).
