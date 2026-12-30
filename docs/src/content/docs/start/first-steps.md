---
title: "First steps"
description: "What to do on a freshly installed quarkos: open a terminal, install your tools, check the hardening, set the look."
---

## Log in and open a terminal

Log in at the greeter. `Super+Space` opens Alacritty with zsh and the starship prompt. `Super+Return` opens the browser. There is no program launcher: you start programs from the terminal. The gear at the right end of the bar, or `Super+n`, opens [quarkos-control](/use/control/). The full list of keys is in [Key bindings](/use/keys/).

## Install your tools

The tool list is `~/.config/mise/config.toml`, copied from `/etc/skel` when your account was made. It holds kubectl, sofka, fnox and yq. One command installs exactly what the lock file next to it holds:

```bash
mise install
```

Nothing installs by surprise: auto-install is off. Language runtimes, linters and language servers go in the `mise.toml` of the project that needs them. How the lock works and how to add or update a tool is on [mise tools and provenance](/security/developer-tools/).

## Install your VPN and password manager

The VPN clients (NetBird, Twingate, Tailscale) the 1Password app and the password manager command lines and browser extensions (1Password, Bitwarden, Proton Pass) and the Proton Drive command line are not in the image. If you did not choose them in the installer, install the ones you use:

```bash
quarkos recipes list
quarkos recipes install netbird
quarkos recipes login netbird
```

`list` shows which of the recipes are installed (`1 of 12 installed`), `info NAME` says what one is and how its download is checked, and `install` asks for the administrator password itself: no `run0`. It ends with a `next` block, the next step for each: `quarkos recipes login NAME` for a VPN client (it runs the vendor's login as root and prints the login link), and the vendor's own command for a password manager, which you run as yourself (`op account add`, `bw login`, `pass-cli login`). The bar shows one VPN button while a VPN client is installed (a shield and how many of them are connected), and the VPN section of `quarkos-control` says in words what each shows. The official Brave extension of a password manager is a recipe of its own (`quarkos recipes install 1password-extension`). See [Recipes](/use/recipes/). If pages show empty boxes instead of Chinese, Arabic, Hindi or another script, `quarkos recipes install extra-fonts` adds those fonts.

## Check the hardening

```bash
quarkos check audit
```

The audit is read only. It checks that the settings the image promises are in effect on this machine (kernel arguments, sysctls, units, firewall, DNS, SELinux and more) and prints a count of checks passed, skipped and failed. Only a failure is spelled out, with why it matters and how to fix it; `quarkos check audit --all` lists every check.

## Choose the look

`Super+Shift+t` flips between dark and light: the terminal, editor, file chooser, bar, notifications and the wallpaper follow, and Brave after you type the administrator password. `quarkos theme list` shows the themes and `quarkos theme set NAME` chooses one (iris is the default, signal is the other, and you can [write your own](/use/your-own-theme/)). `quarkos theme wallpaper list` shows the wallpapers and `quarkos theme wallpaper set NAME` chooses one for the desktop, the lock screen and the login screen. See [Look](/use/look/).

## Read the status box

Every new interactive shell prints a short status box, and `quarkos status` prints it again when you want: disk, the size of your trash (`rm` moves things to `~/.trash`, see [Files](/use/files/)), whether a newer image is available, changes in `/etc`, packages, tools and the result of the vulnerability and secrets scans. The title says "all good" or "needs attention", and a row that needs a look ends with the command that fixes it. It shows the machine as it is now; only the two scans, which take minutes, are run by a timer (twice a day) and never by the shell start. See [Updates](/use/updates/).

## Devices

- **Network, Bluetooth, sound, displays, power, firewall, backup and more:** [quarkos-control](/use/control/).
- **A USB device that does not work** may have been blocked by USBGuard: a notification names the command to allow it, see [USBGuard](/security/usbguard/) and [Troubleshooting](/use/troubleshooting/).
- **There is no fingerprint login.** You log in with your password. A hardware security key (a YubiKey or any FIDO2 key) can replace typing it at the login screen, the lock screen and `run0`, once you set one up with `quarkos system key enroll`: see [Security key](/use/security-key/). Until then the password is all there is.
