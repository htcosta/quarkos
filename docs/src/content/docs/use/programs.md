---
title: "Programs in the image"
description: "The desktop, terminal, editor and system tools that ship in the image."
---

The package list is short on purpose: anything not named here is not in the image. The reasoning is on [What is quarkos](/start/what-is-quarkos/), and the command-line tools and where each comes from are on [Command-line tools](/build/tools/).

| Area | Program |
|---|---|
| Session | greetd with `quarkos-greeter` (in the `cage` kiosk compositor), sway, swayidle, gtklock (the lock screen, started by `quarkos-lock`), swaybg |
| Bar, notifications | waybar (transparent; workspace buttons on the left; on the right one entry per VPN client, the date and time, on a laptop the battery percentage, and a gear that opens the control center), mako. There is no program launcher: start programs from a terminal, Super+Return starts the browser |
| Screenshots, clipboard | grim, slurp, wl-clipboard. There is **no clipboard history** on purpose: nothing records what you copy, passwords included |
| Terminal and shell | kitty (tabs at the bottom, each a square button that floats inside the window: `~/.config/kitty/tab_bar.py`), zsh, starship, atuin, fzf, ripgrep, fd, jq, btop. A new account has **no bash dot files**: zsh is the shell, and a login bash still gets mise and the eza `ls` from `/etc/profile.d` |
| Editor, files | Helix, eza (the `ls` of the shell, in the theme colours, no icons), lazygit |
| Root shell | `run0 -i` (or `sudo -i`, the alias) opens zsh with the same prompt as your account; the user name `root` shows in red. Helix has the quarkos theme for root too (`/root/.config/helix`, copied from `/etc/skel` once) |
| Browser | Brave Origin, confined by [SELinux](/security/selinux/) to `~/inbox` and its own profile. It is the default browser system-wide (`/etc/xdg/mimeapps.list`); its "make me the default browser" prompt is switched off by policy, because that action writes `~/.config/mimeapps.list`, which the confined browser may not do |
| Viewer | `view` (`quarkos-view`) shows images, videos and PDFs in a small window, one file after the other with the arrow keys. It is the Brave engine in app mode with a profile that is deleted when the window closes and no network; there is no separate viewer program in the image ([Files](/use/files/#viewing-images-videos-and-pdfs)) |
| Network | NetworkManager (with iwd for Wi-Fi), nftables, systemd-resolved (DNS over TLS), chrony (NTS). VPN clients NetBird and Twingate, with a bar entry each (`netbird up`, `twingate setup` to log in) |
| Hardware | PipeWire and WirePlumber, bluez, bolt, fwupd, brightnessctl; [`quarkos-control`](/use/control/) drives them |
| Security | USBGuard, SELinux (enforcing), YubiKey tools (`pcscd`, `ykman`), grype and betterleaks scans, restic and age |
| Containers and VMs | podman; QEMU/KVM without libvirt (`qemu-system-x86_64 -enable-kvm`, `swtpm` for a guest TPM, `virtiofsd`, UEFI firmware for guests) |
| Passwords | the 1Password CLI (`op`) and the 1Password extension in Brave, installed by policy |
| Tools per user | mise: the tool list is yours, see [mise tools and provenance](/security/developer-tools/) |
| Fonts | Inter, JetBrainsMono Nerd Font Mono, Liberation |

Not in the image on purpose: GNOME, GDM, Flatpak, toolbox, Neovim, vim, tmux, nano, Alacritty, firewalld, sudo, the package manager, and **man pages and the `man` command** (read the manuals online; `--help` still works). `git` itself is there, `git-lfs` is not.
