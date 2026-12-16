---
title: "Design tooling and theme files"
description: "How the design tokens become theme files, what is system-wide and what comes from /etc/skel."
sidebar:
  order: 20
---

The quarkos design system, as code. Nothing here is built into the image; it generates files that are committed.

- `earth.py` the palette: grounds, clay and fig accents, earth-toned status and terminal colours, with a contrast report (`python3 earth.py`; every text pair 4.5:1 or better in both themes).
- `wordmark.json` the outlined `quarkos` wordmark (Inter Bold, tracking -0.055em) and the `q` monogram geometry.
- `gen-theme.py` writes every theme file under `system_files/` from those tokens: kitty, btop, the Helix themes, starship (dark and light), the wordmark SVGs and, through `design/wallpapers.py`, the wallpaper SVGs, the Plymouth boot splash and disk passphrase screen, and the kernel arguments that colour the text console (the fallback when Plymouth is not drawing).
  Run `python3 design/gen-theme.py` from the repo root after changing a token; the wallpaper PNGs and the greeter's wordmark are rendered from those SVGs at image build time.
- `gen-gtk.py` writes the GTK3 themes `quarkos-dark` and `quarkos-light` (`system_files/usr/share/themes`): they style the file chooser and any other GTK3 window, import GTK's built-in Adwaita for the widget structure and replace its colours with the tokens. `quarkos-theme-switch` sets the `gtk-theme` key with the colour scheme. Run `python3 design/gen-gtk.py` after changing a token.
- `starship.base.toml` the shared part of both starship configs (`@CLAY@` is replaced per mode).

The design system itself (brand book, previews) lives at https://claude.ai/artifact/QJbrcGDMQCAAedz1LLfLHb (private).

## What is system-wide and what comes from /etc/skel

A theme is system-wide (in the image, updated with it) when the tool searches a system folder: Helix (`/usr/lib64/helix/runtime/themes`), btop (`/usr/share/btop/themes`),
starship and fzf (`/etc/quarkos`, `/usr/share/quarkos/fzf`), the kitty settings (`/etc/xdg/kitty/kitty.conf`), GTK and the sway tools.
Tools that read their themes ONLY from `~/.config` get them from `/etc/skel`: useradd (and Anaconda's user screen) copies `system_files/etc/skel/` into the new user's home once, and from then on
the files are the user's (nothing in the OS rewrites them; `quarkos-theme-switch` edits only the theme-name line of an existing config):
`kitty/*-theme.auto.conf` (kitty reads them from the config dir only; a system-wide `KITTY_CONFIG_DIRECTORY` would override the user's kitty.conf), `atuin/` (config, themes),
`yazi/` (theme.toml, flavors), `helix/` (config.toml selects the theme, languages.toml), `btop/btop.conf`, `mise/config.toml` (the starting tool list; run `mise install` once) and `.bashrc.d/50-quarkos-mise.sh`.
`gen-theme.py` writes the generated ones there. An account that already exists gets none of it automatically: `cp -rn /etc/skel/. ~` copies what is missing and overwrites nothing.

### Updating the copied themes on demand

`/etc/skel` is read only when an account is created, so a theme the image changes later does not reach existing users by itself. Run
`quarkos-theme-switch --update-themes` (add `--dry-run` to only list) to copy the theme files from `/etc/skel` over the user's copies: kitty
`*-theme.auto.conf`, Atuin themes and Yazi flavors. Only files that differ are written. `config.toml`, `theme.toml`, the mise config and
themes the user added under their own names are never touched; a quarkos theme file the user edited is overwritten. Kitty is told to reload (SIGUSR1).

### mise hardening (`/etc/mise/config.toml`)

The image sets guard rails for every user in `system_files/etc/mise/config.toml`; the user's own `~/.config/mise/config.toml` (from `/etc/skel`) lists the tools
and can override any line. `paranoid = true` (every project config needs `mise trust`, bound to the file content, an edit asks again; env files and unregistered
plugins need approval; provenance is re-verified on every install; global-only, a project cannot turn it off). `disable_backends = ["asdf", "vfox"]` (the two
backends that run a fetched plugin script). `auto_install`, `exec_auto_install` and `not_found_auto_install` are off, so nothing downloads by surprise.
`minimum_release_age = "7d"` holds back versions younger than a week (and the dependencies of npm tools). `lockfile = true` makes `mise install` in a project write
`mise.lock` next to its `mise.toml`; the global list uses `mise lock --global`. npm tools install with mise's embedded aube, which runs no dependency
scripts unless a tool sets `allow_builds`. Tested with mise 2026.9.3: untrusted project refused, edit re-asks, asdf tool refused, 6 day old k9s skipped,
reinstall from lock with `MISE_LOCKED=1`. Not covered: tools from the `go:` and `pipx:` backends still run their toolchain's build on install, and an aqua/github tool with no
published checksum or attestation installs without one (`locked_verify_provenance` and `github_attestations` are on by default and verify where upstream publishes them).

## The home folder layout
A home folder has `downloads` (with `screenshots` inside) and `data`, plus dot files; there is no Desktop, Documents, Music, Pictures, Videos, Templates or Public folder. A new account gets this from `/etc/skel`
(`~/.config/user-dirs.dirs` says where `XDG_DOWNLOAD_DIR` and `XDG_DOCUMENTS_DIR` are, everything else is "not set"). `/etc/xdg/user-dirs.conf` has `enabled=False`, the autostart entry and the user service of
xdg-user-dirs are gone and the sway session does not call `xdg-user-dirs-update`, so nothing recreates the folders. Brave may only use `~/downloads` and its own profile (SELinux domain `brave_t`, see [Decisions, tests and open items](/admin/hardening/deferred/));
files to upload go into `~/downloads`. For an existing account: `quarkos-home status` and `quarkos-home apply`.

### mise tools: the lock and the provenance policy
The global tool list (`~/.config/mise/config.toml`) is installed only from `~/.config/mise/mise.lock`; a new account gets a lock for the starting tools (and `provenance.toml`) from `/etc/skel`, so `mise install` works at once.
`quarkos-mise lock [--bump]` updates the lock and refuses (and restores the old lock) when a tool is weaker than the policy allows; `quarkos-mise audit` and `quarkos-mise policy` show the state. Details and test results: [Decisions, tests and open items](/admin/hardening/deferred/).
