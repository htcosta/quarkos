---
title: "Archive: the GNOME-era image"
description: "The history of the first image (GNOME, Aurora theme, Alacritty and tmux), kept for the lessons in it. Not the current state."
sidebar:
  order: 30
---

:::caution[Archive]
Everything on this page describes the **GNOME image** (theme name "Aurora"), the sibling repository `../ublue-workstation` that the sway image was copied from on 2026-12-10. It is kept because some lessons still apply
(the initramfs ownership bug, the Plymouth plugin crash, the build lessons), but the desktop, the theme name, the terminal, the first-boot setup and the install route it describes are **not** what quarkos is now.
Read [Current state](/admin/project/current-state/) for that.
:::

Lessons that still apply to the sway image:

- A regenerated initramfs must be owned by root: if `stat -c %u /usr` inside a build container is not `0`, fix the podman store before building (dracut records owners; a uid-1000 `mount` made systemd fail with "must be superuser to use mount"). `build.sh` fails the build if any initramfs entry is not root-owned.
- Plymouth's `script` plugin crashed `plymouthd` with this Fedora's Plymouth (a missing upstream fix); the standard `two-step` plugin is fine and is what quarkos uses.
- `bootc switch` compares the image reference (the file name), not the contents: give every archive a unique name.
- Never set `PATH` in `/etc/environment.d`: a `PATH=${PATH}:...` line can produce a `PATH` without the system directories.
- `cp -a` of `system_files` must not preserve ownership, or rpm rejects packages that write through the `/usr/sbin` symlink.

The sway image started as a copy of the earlier GNOME image repository on 2026-12-10 (that repository, the Aurora-based image and the NixOS twin were deleted on 2026-12-15, only the shared `output/` folder was kept) and kept the base (`fedora-bootc:45`), the trimming, the tool set, the Plymouth boot splash and the earth and clay design;
everything below was written for the GNOME image and still says "Aurora" and "GNOME" (the code now says `quarkos`). 

## Goal

A personal workstation OS image, defined as code, with only what the maintainer needs.

- Base: plain `quay.io/fedora/fedora-bootc:45` (about 540 packages). Universal Blue's
  `base-main` was dropped: it adds about 900 packages the maintainer does not use.
- GNOME Shell + GDM on Wayland, no Software, Tour, Maps. Weak deps are off everywhere.
- Hardware: Lenovo ThinkPad X1, Intel graphics, Intel Wi-Fi and Bluetooth.
- Look: the **Aurora** theme (name chosen by the maintainer). Adwaita dark backgrounds, Nebula's green and magenta, orbit-ring wallpaper/avatar/boot mark.
- Terminal: Alacritty (Zellij was tried and dropped). `xdg-terminal-exec` default is `Alacritty.desktop`.
- mise is installed (no tools baked in yet).

## Layout

| Path | Purpose |
|---|---|
| `Containerfile` | `FROM fedora-bootc:45`, runs `build_files/build.sh`, ends with `bootc container lint` |
| `build_files/build.sh` | trims the base, installs packages, installs mise, enables services |
| `system_files/` | copied to `/`: dconf defaults, vendor repo files (brave, netbird, twingate, mise), netbird unit, tmpfiles |
| `mise.toml` | `mise run lint` (shellcheck), `mise run build` (podman build) |

## Decisions made

- Fedora bootc base, not `base-main`. GNOME, not sway (a sway variant was rejected).
- SELinux is `enforcing`. A switch from a system without SELinux labels (Bluefin Dakota) boots
  into a broken state, so the image must be installed onto a labeled disk: install stock Fedora
  Silverblue first, then `bootc switch`.
- Brave Origin, NetBird and Twingate come from their own RPM repos. Brave lives in `/opt`.
  NetBird's `%post` is skipped (`tsflags=noscripts`) and its unit is shipped statically.
  Twingate publishes unsigned RPMs, so its repo has `gpgcheck=0`.
- mise comes from its own signed RPM repo (`system_files/etc/yum.repos.d/mise.repo`). Only mise
  itself is installed. Which of the dotfiles' `[tools]` to bake in is UNDECIDED (maintainer wants to
  discuss). Measured earlier: the 20 CLI tools are about 1.4 GB (kubescape 284 MB, openbao 174,
  k9s 134, talosctl 114, opentofu 109) and install in about 40 s with `mise install --system`
  into `/usr/share/mise` (`MISE_SYSTEM_DATA_DIR`); mise needs a scratch `HOME` in the build.
- The dotfiles' apt packages (incus, wl-clipboard, pipx, ...) were tried and rejected: the maintainer
  asked only for mise. Add only what the maintainer names. tmux was added on request.
- `gnome-shell` hard-requires `gnome-control-center`, so Settings and its webkit dependencies stay.
- `bootc` requires `podman` and `skopeo`; `udisks2`/`gvfs` need `mdadm`; keep them.
- Dotfiles (zsh, nvim, tmux, git, ssh) live in `$HOME` and are applied by the maintainer, not baked in.
  Newer versions of the baked mise tools, and go/python/node/rust/ansible, install into `$HOME`.

## Verified

- `shellcheck` is clean. `build.sh` runs to completion in a throwaway container (965 packages,
  `/usr` 3.3 GB of which `/usr/share/mise` 1.4 GB, plus Brave in `/opt` 453 MB) and the trimmed
  packages stay gone.
- Alacritty is installed, `Alacritty.desktop` is the terminal
  default and the dock favourite; Zellij is gone.
- A previous image (783 packages) booted on a Silverblue-installed disk with SELinux enforcing.

## Not verified

- First boot of the current package set: Brave, NetBird, Twingate, firewalld, YubiKey stack.
- `bootloader-update.service` fails on the test VM because bootupd refuses to touch the shim when
  the Microsoft UEFI CA 2023 key is missing from firmware; leave it, update firmware via fwupd.
- On a Silverblue-installed disk, `systemd-remount-fs` fails until the installer's `/` line in
  `/etc/fstab` is commented out. This is machine state, not part of the image.

## Open questions

- Where do the repo and image live? The maintainer wants GitLab; instance and group undecided. A
  registry would replace copying a tar around and give normal `bootc upgrade`.
- Signing (cosign) once a registry exists. Never commit `cosign.key`.
- Pin the base by digest once the package set is stable.

## Aurora theme (look, boot splash, LUKS screen)

Design preview (private artifact, can be re-opened/edited): https://claude.ai/artifact/TAFLaPUC1T4AqgR5RPXmJC

- Backgrounds match Adwaita dark exactly (`#222226` window, `#1d1d20` view, `#2e2e32` header bar). Everything else is free:
  green `#57e389` / `#26a269`, magenta `#c061cb` / `#a175b2` (from Nebula); light mode `#197a49` / `#7a4e8b`.
- GNOME's own accent is `green` (`accent-color` in `system_files/etc/dconf/db/local.d/00-defaults`, and for GDM in `gdm.d/10-aurora`).
- Wallpapers and the avatar are SVG in `system_files/usr/share/aurora/`, rendered to PNG at build time with `rsvg-convert`
  (GNOME cannot show SVG backgrounds) into `/usr/share/backgrounds/aurora/` and `/usr/share/aurora/avatar.png`.
  They are set through dconf (`picture-uri`, `picture-uri-dark`) and listed in the background picker.
- Avatar: no initials, a small version of the wallpaper. It is per-user machine state (AccountsService), so run
  `aurora-set-avatar` once after the first login.
- Alacritty: colors in `/usr/share/aurora/alacritty/aurora-{dark,light}.toml`, system default `/etc/alacritty/alacritty.toml`.
  Your dotfiles' `~/.config/alacritty` replaces the system file, so point `current-theme.toml` there:
  `[general] import = ["/usr/share/aurora/alacritty/aurora-dark.toml"]` (theme-switcher would write `-light` for light mode).
- Boot splash and disk passphrase screen: Plymouth's standard `two-step` plugin (same layout and settings as Fedora's spinner
  theme) with Aurora graphics, in `system_files/usr/share/plymouth/themes/aurora/`. `build_files/render-plymouth.py` draws the
  orbit animation (36 frames), lock, field and bullet at build time; `watermark.png` is a committed render of `design/watermark.svg`.
  `plymouth-plugin-label` is installed and then removed again (`rpm -e --nodeps` in build.sh): it draws all Plymouth text, and the maintainer wants the passphrase screen to be only the lock and the box (no prompt line, no keyboard layout indicator; keyboard.png/keymap-render.png are not shipped). Checked live with plymouthd + `plymouth ask-for-password`: two-step does not crash without it (the script-plugin crash below is a different code path). Kernel args `rhgb quiet` come from
  `system_files/usr/lib/bootc/kargs.d/10-aurora.toml`.
- A first version used Plymouth's `script` plugin and crashed `plymouthd` at boot (backtrace in `ply_console_viewer_hide`):
  Fedora's plymouth 26.134.222 lacks upstream's 2026-08-06 fix "script: check if console_viewer is enabled", so the script
  plugin dereferences a NULL console viewer whenever no text plugin is installed. Standard themes were fine; stay on two-step.

### Initramfs rebuild (the risky part)

The base has no Plymouth, so `build.sh` installs it and regenerates the initramfs with `dracut` (same config as the base,
`/usr/lib/dracut/dracut.conf.d`, plus `/etc/dracut.conf.d/90-aurora.conf`). Compared with the base initramfs:

- Gone: `clevis*`, `tpm2-tss` (their packages are removed; dracut fails on them, so they are `--omit`ted), and the
  network-in-initramfs modules (`network`, `network-manager`, `nfs`, `nvmf`, `kernel-network-modules`, `dbus`, `walinuxagent`).
  Consequence: no TPM/clevis disk unlock and no network boot. Passphrase unlock is unaffected.
- Added: `plymouth`, `drm` (i915 and xe modules).
- Still there: `crypt`, `crypt-lib`, `systemd-cryptsetup`, `ostree`, `bootc`, `lvm`, `btrfs`, `dm`, `fido2`, `pkcs11`.
- The `cryptsetup` CLI is no longer in the initramfs (it only came in through clevis). A systemd initramfs unlocks with
  `systemd-cryptsetup`, which is present.

**Verified:** `build.sh` exits 0 (934 packages), the initramfs contains `two-step.so`, `label-freetype.so`, the fonts and font
links, `drm.so`, the theme with all graphics and the `systemd-ask-password-plymouth` units, TOML themes parse, PNG sizes are right (wallpapers 2880x1800, avatar 512).

**NOT verified (needs a real boot):** how the splash and the passphrase screen actually look (Plymouth draws to the GPU and
could not be captured in the sandbox), that typing a passphrase works with the new initramfs, and first boot of the whole
image. If the script has an error Plymouth falls back to a text theme and the prompt still works. Keep the previous
deployment as the rollback entry in the boot menu until a boot is confirmed (`bootc rollback`).

## Latest build

- `output/ublue-workstation-aurora.oci.tar` (2.2 GB; builds 1 and 2 did not boot, build 3 booted in a VM; build 8 (shared mise tools) was reverted and build 9 booted; this is build 11: build 10 + mise activation in shells), sha256 `f126cf4ade5414380e3408b5d154047e841b958845174e1ba46369773f11a1ea`
  (also in `output/ublue-workstation-aurora.oci.tar.sha256`). Image tag `localhost/ublue-workstation:aurora`, 934 packages.
- Real `podman build --no-cache` passed, `bootc container lint`: 14 checks passed, no warnings.
- Install on the Silverblue-installed machine: `sudo bootc switch --transport oci-archive /path/to/<archive>.oci.tar`, reboot.
  `bootc switch` compares the image *reference* (the file name), not the contents: switching to the same name that is already
  deployed prints "Image specification is unchanged" and does nothing. Give every build a unique file name
  (`ublue-workstation-aurora-<first 8 of sha256>.oci.tar`). Never create the unique name as a hard link BEFORE re-exporting to the plain name: `podman save -o` overwrites in place and the link would silently change content (this happened once and was fixed). Export to a fresh name, then link, or run `sudo bootc upgrade` from the
  directory the original reference was given in.
  The previous deployment stays in the boot menu as the rollback (`sudo bootc rollback`).
- **Boot failure 1 (Plymouth crash):** see the Plymouth notes above.
- **Boot failure 2 (emergency mode after the passphrase):** the regenerated initramfs had 2,536 files owned by uid 1000,
  including the setuid `/usr/bin/mount`, so systemd (root) ran `mount` as uid 1000 and `sysroot.mount` failed with
  "must be superuser to use mount". Cause: the local podman store held the base image with shifted ownership (files showed as
  uid 1000), and dracut records owners. Fixes: (1) the base image was re-pulled as real root (`podman rmi --all`, `pull`), so
  `stat /usr` in a container is 0:0; (2) `build.sh` wraps `cpio` with `-R 0:0` for dracut and fails the build if any initramfs
  entry is not owned by root. The same quirk had also put uid 1000 on 642 entries in the build layer (`/etc`, ...); the
  final archive was scanned layer by layer and has no non-root owners except service accounts (colord, geoclue, unbound).
  If a build ever shows `stat -c %u /usr` != 0 inside a container, fix the store before building.
- After the first successful VM boot (build 3) two things showed on the GDM login screen, both fixed in build 4:
  the Fedora logo (now `org.gnome.login-screen logo` -> `/usr/share/aurora/aurora-logo.png`, set in `gdm.d/10-aurora`) and a
  "Twingate Client: Status Offline" notification (the package enables `twingate-desktop-notifier.service` for every user,
  including the greeter session; `build.sh` now runs `systemctl --global disable` on it; per user:
  `systemctl --user enable --now twingate-desktop-notifier`).
- The user's avatar is machine state; `aurora-set-avatar --once` now runs automatically at first login (see above).
- `build.sh` normalizes modes of the copied system_files (dirs 0755, files 0644/0755): the repo checkout has 0775/0664.
- GDM's background is flat and not themable without patching the shell theme (not done).
- Build lesson: `cp -a` of system_files must not preserve ownership (`--no-preserve=ownership`), otherwise rpm rejects
  packages that write through the `/usr/sbin` symlink ("Unsafe symlink", hit with Twingate). Twingate's repo is unpinned
  ("latest"), so its version can change between builds.
- `output/ublue-workstation-lean.oci.tar` is the old archive (before Aurora); delete it when no longer needed.

## The maintainer's dotfiles applied as image defaults

- **Just Perfection:** `system_files/etc/dconf/db/local.d/01-just-perfection` is the maintainer's `[org/gnome/shell]
  enabled-extensions` and `[org/gnome/shell/extensions/just-perfection]` block copied verbatim from the dotfiles' `gnome/settings.dconf`
  (25 keys, all checked against the installed extension's schema, version 37, which supports GNOME Shell 51). The extension is the RPM, so the
  dotfiles' `scripts/install-just-perfection.sh` is not needed here. `panel=false` hides the top bar on the desktop (shown in the Overview).
- **Alacritty:** `system_files/etc/alacritty/alacritty.toml` is the dotfiles' `alacritty/alacritty.toml` verbatim from `[env]` down;
  only the theme import differs (Aurora dark instead of `current-theme.toml` -> nebula). `~/.config/alacritty` in the dotfiles
  replaces it entirely, and the dotfiles' `theme-switcher` only edits that file. The JetBrainsMono Nerd Font is not in the image
  (the dotfiles' `install-nerd-fonts.sh` installs it into `~/.local/share/fonts`); until then Alacritty uses the system monospace font.
- Heads-up: applying the dotfiles' `gnome/settings.dconf` (user database) overrides the image defaults, e.g. its
  `accent-color='purple'` beats the image's `green`. Change the dotfile if the image default should win.

## Machine setup that runs by itself (`aurora-setup`)

Things stored on the machine, not in the image, are fixed by a one-shot service that is safe to run any number of times
(`aurora-setup.service` -> `/usr/libexec/aurora/aurora-setup`, only on image-based systems):

1. The Silverblue installer's live `/` line in `/etc/fstab` is commented out (original kept as `/etc/fstab.aurora-orig`).
   Otherwise `systemd-remount-fs` fails on every boot. The first boot after the switch still shows it once; the unit is
   cleared with `reset-failed` and the fix is in place from the next boot.
2. Silverblue's preinstalled Flatpaks listed in `/etc/aurora/remove-flatpaks.list` (Contacts, Weather, Maps, Calendar,
   Snapshot/Camera, Media Writer, Text Editor, Decibels/Audio Player) are uninstalled once, plus unused runtimes. Stamp:
   `/var/lib/aurora/flatpaks-removed` (delete it to run the step again). Edit the list to add or drop apps.
3. `aurora-set-avatar --once` runs from a GNOME autostart entry (`/etc/xdg/autostart/aurora-avatar.desktop`) once per user
   and skips system accounts such as gdm. Stamp: `~/.local/state/aurora/avatar-set`.

Tested with a stub `flatpak` and a fake fstab: idempotent, only installed apps on the list are touched, nothing happens on a
non-image system. NOT tested on a real boot (systemd, real Flatpak, polkit for `SetIconFile`).

## Shared mise tools: tried and REMOVED

Build 8 added shared mise tools (a timer that installed the dotfiles' tools into `/var/usrlocal/share/mise`, plus `environment.d` and
`profile.d` files). The maintainer reverted it after that build showed a black screen after the LUKS password (GDM could not start the
login-screen session: "gdm-wayland-session: Unable to run session", 7 times, then "maximum number of display failures reached").
Build 9 (build 7 without the mise pieces) booted fine in the maintainer's VM, so the cause is within the build 8 mise changes and builds 4-7
(GDM logo, mode normalization, aurora-setup, avatar autostart, Just Perfection and keybinding defaults) are confirmed OK. Which of the three
mise pieces (the `PATH=${PATH}:...` environment.d line, the profile.d file, the timer/service) did it was not isolated; the environment.d PATH
line is the prime suspect. `mise` itself is still installed from its RPM; tools stay per user
(the dotfiles' `sync-global-tools.sh`).

What was learned (useful if this is tried again):
- `mise install --system` + a plain `mise upgrade` as root works into `MISE_SYSTEM_DATA_DIR`; normal users run the tools through its shims.
- mise resolves `latest` from the user's own installs first, so exact pinned versions are needed in the shared config.
- mise refuses a system-wide rust ("install rust as your user instead").
- In this image `/usr/local` is a real directory in the read-only image; `/var/usrlocal` is the writable place.
- A `PATH=${PATH}:...` line in `/etc/environment.d/*.conf` is fragile: when systemd runs the generator without PATH set it yields
  `PATH=:...` with no system directories (reproduced), and GDM takes its session PATH from the systemd user manager. Never set PATH there.
- To see why GDM cannot start a session: enable `[debug] Enable=true` in `/etc/gdm/custom.conf` (the reason is logged at debug level only).

## Default Flatpaks, theme-switch fix, aurora-bootstrap-apps (build 10, not booted yet)

- **Default apps:** `aurora-setup` (first boot, root, retried every boot until it succeeds) installs the apps of `/etc/aurora/install-flatpaks.list`
  system-wide from Flathub: Refine (`page.tesk.Refine`) and Extension Manager (`com.mattjakeman.ExtensionManager`). Flatpaks live in `/var`,
  which an image cannot carry, so "default" means installed at first boot (needs network once; the GNOME 51 runtime is the big download).
  Each id is handled ONCE (`/var/lib/aurora/flatpaks-installed.list`, `flatpaks-removed.list`), so an app the user removes or reinstalls later is
  left alone; a newer image that adds an id to a list gets it handled on the next boot. The old single stamp `flatpaks-removed` is migrated
  (its eight original ids are carried over). Verified: stub scenarios (fresh machine, second boot, user uninstall, migration, offline, install failure)
  and a real system-wide install of both apps as root (Extension Manager 0.7.0, Refine 0.9.0).
- **Stock Extensions app:** `org.gnome.Extensions` is in `/etc/aurora/remove-flatpaks.list`. The hidden `org.gnome.Shell.Extensions.desktop`
  (`NoDisplay=true`, from the gnome-shell RPM) must stay: it is the service that opens extension settings windows (Just Perfection's too).
- **Just Perfection + Extension Manager:** Flathub metadata shows Extension Manager targets GNOME 51 and has `org.gnome.Shell.Extensions=talk`, i.e. it
  uses the Shell's extension D-Bus API, which lists system extensions, toggles them and opens their prefs. Just Perfection's prefs.js, schema and metadata
  are in the image and its defaults are system dconf. NOT verified: the app's window itself (no display in the build sandbox).
- **aurora-theme-switch fix:** Alacritty only watches config files that exist when it starts (Alacritty `monitor.rs`), so with the system default config
  the first switch created `~/.config/alacritty/current-theme.toml` and open windows never reloaded. `aurora-theme-switch --init` (autostart entry
  `/etc/xdg/autostart/aurora-theme-init.desktop`, not in the login screen session, skipped when the user has their own `alacritty.toml`) creates it at
  login and keeps it matching GNOME's scheme. After upgrading, restart open Alacritty windows once.
- **aurora-bootstrap-apps:** installs the dotfiles' `[tools]` (25, incl. rust) with `mise use -g` for the current user into `$HOME`
  (`/usr/share/aurora/mise-tools.toml`); retries tool by tool if the combined install fails. Verified for real as a normal user (rust included).
  It also ACTIVATES mise in the user's shells (the first version did not, so the tools were installed but not on the PATH in a new terminal):
  `~/.bashrc.d/50-aurora-mise.sh` (Fedora's skel `.bashrc` sources `~/.bashrc.d/*`; appended to `.bashrc` if it has no such hook) and a line in
  `~/.zshrc` if it exists without `mise activate`. Idempotent; verified with a real before/after check in a fresh interactive bash.
  Never put PATH changes in `/etc/environment.d` (see the black-screen notes).

## Tool defaults and the user-space one-shot (build 12, not booted yet)

The maintainer's dotfiles are now the image defaults, recolored for Aurora; the dotfiles repo keeps only user-specific changes.

| Tool | Where it lives in the image | Notes |
|------|----------------------------|-------|
| tmux | `/etc/tmux.conf`, `/usr/libexec/aurora/tmux-{mode-init,netbird-status}`, `aurora-tmux-attach` | keybindings identical to the dotfiles (34 bind lines diffed); variable renamed `@aurora_mode`; dark only for GNOME `prefer-dark` |
| Neovim | `/etc/xdg/nvim` (LazyVim + `aurora` colorscheme module, `colors/aurora-{dark,light}.lua`) | `lazy.lua` sets `performance.rtp.paths = stdpath("config_dirs")`, without it lazy.nvim drops the system config and falls back to tokyonight (found in a real headless run) |
| starship | `/etc/aurora/starship.toml`, selected by `/etc/aurora/zshrc` only when `~/.config/starship.toml` is absent | ANSI slots, follows the terminal theme; hostname magenta, directory and prompt char green |
| zsh | `/etc/aurora/zshrc` + `zsh-aliases.zsh`, sourced from a line build.sh appends to `/etc/zshrc` | user `~/.zshrc` runs after and can override; incus/work aliases left out; Alacritty starts `/usr/bin/zsh` |
| btop | `/usr/share/btop/themes/aurora-{dark,light}.theme` | same 48 keys as the nebula themes |
| k9s | skins + config + aliases in `/usr/share/aurora/user-defaults/k9s` | seeded into `~/.config/k9s` by aurora-user-setup |
| atuin | `/usr/share/aurora/user-defaults/atuin/config.toml` | seeded the same way |

Alacritty also got `opacity = 0.96` (maintainer changed it from 0.85) and `blur = true` (blur is documented as macOS/KDE Wayland only, GNOME ignores it; opacity works).
Palettes were checked programmatically: every text color is at least 4.5:1 against its background in both modes.

`aurora-user-setup` (XDG autostart, 20 s delay, not in the greeter, flock, log `~/.local/state/aurora/user-setup.log`, marks in `.../user-setup/`):
seeds k9s/atuin/btop files only if absent (never overwrites, skips symlinked dirs owned by dotfiles, refreshes the image-owned k9s skins),
runs `aurora-bootstrap-apps` once (postponed on battery, retried at next login if it fails), then warms up Neovim (`Lazy! sync`). `--force` redoes the install and warm-up.
`aurora-theme-switch` now also flips tmux `@aurora_mode`, btop `aurora-$mode` and the k9s skin; its tmux step tolerates a missing tmux.conf.

Verified in containers: real tmux loading `/etc/tmux.conf` in both GNOME modes, real starship, interactive zsh smoke (all hooks present), real headless Neovim 0.12.7 (32 plugins, colors dark/light match the palette, live switch through `/tmp/theme_switcher.mode` in an interactive instance), 10 user-setup scenarios with stubs, the switcher end to end.
Not verified: anything on a display (how the themes actually look, Alacritty opacity), SELinux labels, the first-login autostart on a real boot.
tmux status bar shows `TG - NB` (Twingate via `tmux-twingate-status`, `twingate status` == online; NetBird via `tmux-netbird-status`): green when connected, orange when not (dark #ffa348, light #c64600). Format logic tested with substituted helper output (no attached client in the sandbox, so `#()` could not run).
Archive: see `output/ublue-workstation-aurora.oci.tar.sha256` (superseded 0e7d998f, which still showed connected/disconnected).

**Alacritty runs tmux (build 14).** `[terminal.shell] program = /usr/bin/aurora-tmux-attach`. First terminal creates (or re-attaches to) the tmux session `main`; a terminal opened while another is attached gets a grouped session plus its own window, both removed when that terminal closes; if tmux cannot start it falls back to `zsh -l`. Tested with real ptys (3 terminals open/close/reopen). Gotcha found: `destroy-unattached` set on a detached session destroys it at once, so it is chained onto the attach command. `alacritty -e CMD` bypasses all this.

**Built into `ublue-workstation-aurora-db4d5df8.oci.tar` (sha256 9a77b3f6…c22a1c6, 2026-12-09, not booted yet):** `build.sh` appends an empty `zsh-newuser-install` function to `/etc/zshenv`, which switches off zsh's first-run wizard for homes without zsh startup files (it has to be in zshenv: the check runs before `/etc/zshrc`, verified with a real pty). Output folder was cleaned to the current archive only (`…6cd9acc8`, no zsh fix) plus its plain-name link and checksum; old podman images pruned.

**Also built into db4d5df8:** (1) starship hostname was never colored: starship has no color named `magenta` (ANSI slot 5 is `purple`), and an unknown name silently drops the whole style; now `bold purple`. (2) tmux shows the battery only on machines that have one (`tmux-battery-status` prints ` - NN%` for a power_supply of type Battery, nothing otherwise; the old `BAT0 ... || echo -` printed `-%` on VMs/desktops). (3) default hostname `quarkos`: `build.sh` rewrites `DEFAULT_HOSTNAME` in `/usr/lib/os-release` (Fedora ships "fedora"); a machine that already has `/etc/hostname` keeps it, change with `sudo hostnamectl set-hostname quarkos`.

**Also built into db4d5df8:** (1) mise tool list: trufflehog and kubescape removed, `npm:@mondoohq/xgrep` and `github:mondoohq/cnspec` added (xgrep is an npm package; cnspec has no mise registry entry and `aqua:mondoohq/cnspec` does not resolve, `github:` works; both installed and run for real in a container). `aurora-user-setup` now stores a hash of the tool list in its `tools` stamp, so a changed list re-runs the install once. Tools already installed are not removed automatically: `mise unuse -g trufflehog "aqua:kubescape/kubescape"`. (2) k9s crumbs: one fgColor serves both the active (green) and inactive crumbs, so the skins use dark text on green + a gray inactive chip in dark mode (white on deep green + darker gray in light); nebula's active crumb was a dark blue, which is why white text worked there. (3) btop: the theme itself loads (real btop on a pty, bg #1d1d20 + green accent in the escape stream); the user's `btop.conf` was the problem, btop writes `color_theme = "Default"` on its first run and the "seed only if absent" rule then never applies. `aurora-user-setup` now replaces a factory `Default` once (stamp `btop-theme`), any other theme is kept; `aurora-theme-switch` also rewrites the line whenever it runs.

## Building

`mise run build` needs podman. The home disk is small, so the author built with podman's storage
on an ext4 loopback file under `/mnt/host`. `bootc-image-builder` fails on this base (its CentOS 9
runner cannot read Fedora 45 RPMs), so there is no ISO; use the Silverblue-then-switch route.

