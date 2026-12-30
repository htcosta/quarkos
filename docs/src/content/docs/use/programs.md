---
title: "Programs in the image"
description: "The desktop, terminal, editor and system tools that ship in the image."
---

The package list is short on purpose: anything not named here is not in the image. The reasoning is on [What is quarkos](/start/what-is-quarkos/), and the command-line tools and where each comes from are on [Command-line tools](/build/tools/).

| Area | Program |
|---|---|
| Session | greetd with `quarkos-greeter` (in the `cage` kiosk compositor), sway, swayidle, `quarkos-lock` (the lock screen, started by `quarkos lock`), swaybg |
| Bar, notifications | waybar (transparent; workspace buttons on the left; on the right one entry per VPN client you installed, the date and time, on a laptop the battery percentage, and a gear that opens the control center), mako. There is no program launcher: start programs from a terminal, Super+Return starts the browser |
| Screenshots, clipboard | grim, slurp, wl-clipboard. There is **no clipboard history** on purpose: nothing records what you copy, passwords included |
| Terminal and shell | [Alacritty](/use/terminal/) (borderless and a little see-through; sway does the tiling, stacking and tabs), zsh, starship, atuin, fzf, ripgrep, fd, jq, btop. A new account has **no bash dot files**: zsh is the shell, and bash still gets mise, the eza `ls` and the bat `cat` from `/etc/profile.d` |
| Editor | Helix, eza (the ls of the shell, in the theme colours, no icons), bat (the cat of the shell, highlighted in the theme colours), lazygit |
| Root shell | `run0 -i` (or `sudo -i`, the alias) opens zsh with the same prompt as your account; the user name `root` shows in red. Helix gets the same config for root too (`/root/.config/helix`, copied from `/etc/skel` once) |
| Browser | Brave Origin, confined by [SELinux](/security/selinux/) to `~/inbox` and its own profile. It is the default browser system-wide (`/etc/xdg/mimeapps.list`); its "make me the default browser" prompt is switched off by policy, because that action writes `~/.config/mimeapps.list`, which the confined browser may not do |
| Viewer | `view` (`quarkos view`) shows images, videos and PDFs in a small window, one file after the other with the arrow keys. It is the Brave engine in app mode with a profile that is deleted when the window closes and no network; there is no separate viewer program in the image ([Files](/use/files/#viewing-images-videos-and-pdfs)) |
| Network | NetworkManager (with iwd for Wi-Fi), nftables, systemd-resolved (DNS over TLS), chrony (NTS). VPN clients are not in the image: they are [recipes](/use/recipes/) |
| Diagnostics | `dig` and `nslookup` (bind-utils), `lspci` (pciutils), `lsusb` (usbutils), `v4l2-ctl` (v4l-utils), `aplay` and `amixer` (alsa-utils), `notify-send` (libnotify), `upower`, `wl-mirror` (mirrors a screen, see the [control center](/use/control/)), `qemu-img` |
| Hardware | PipeWire and WirePlumber, bluez, bolt, fwupd, brightnessctl; [`quarkos-control`](/use/control/) drives them |
| Security | USBGuard, SELinux (enforcing), YubiKey tools (`pcscd`, `ykman`), grype and betterleaks scans, restic and age |
| Containers and VMs | podman; QEMU/KVM without libvirt (`qemu-system-x86_64 -enable-kvm`, `swtpm` for a guest TPM, `virtiofsd`, UEFI firmware for guests; no 32-bit emulator, `qemu-system-i386`) |
| VPN clients, password manager command lines | not in the image, [recipes](/use/recipes/) that you choose: NetBird, Twingate and Tailscale (a bar entry each), the 1Password app, and the 1Password CLI (`op`), the Bitwarden CLI (`bw`) and the Proton Pass CLI (`pass-cli`), the Brave extensions of the three password managers, and the Proton Drive CLI (`proton-drive`). `quarkos recipes install NAME` |
| Tools per user | mise: the tool list is yours, see [mise tools and provenance](/security/developer-tools/) |
| Fonts | Inter, JetBrainsMono Nerd Font Mono, Liberation, Noto Color Emoji. For Chinese, Japanese, Korean, Arabic, Hebrew, Thai, the Indic scripts and more, install the [extra fonts](/use/recipes/#extra-fonts). A new account's Brave draws pages that name no font, and `sans-serif`, in Inter; an account made before that sets it once in `brave://settings/fonts` |

Not in the image on purpose: GNOME, GDM, Flatpak, toolbox, Neovim, vim, tmux, nano, kitty, firewalld, sudo, the package manager, and **man pages and the `man` command** (read the manuals online; `--help` still works). `git` itself is there, `git-lfs` is not.
