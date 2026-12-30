---
title: "Commands"
description: "Reference for the quarkos command and the other commands in the image, and administration without sudo."
---

These are the commands quarkos adds to Fedora's own. Each is the one tool for its job (see [What is quarkos](/start/what-is-quarkos/)); for everything else the standard tools are there. The image puts only `quarkos` (short: `q`), `quarkos-control` (short: `qctl`) and `trash-it` in your path. Every other program is a script or program in `/usr/libexec/quarkos`, written to be read: each starts with a comment that says what it does.

## One command: `quarkos`

Everything you configure or check is one command with areas, so help, errors, colours and the password work the same in all of them: `quarkos theme`, `quarkos recipes`, `quarkos tools`, `quarkos status`, `quarkos check audit|etc`, `quarkos system dns|disk|key|home`, `quarkos control` and the desktop commands `quarkos lock|screenshot|view|workspace`. `q` is short for `quarkos` (`q status`). `quarkos --help` lists the areas, `quarkos AREA --help` the verbs, and zsh completes both. A command that changes the system asks for the administrator password by itself, once, with a line that says why: you never type `run0` in front of a `quarkos` command. The words that tell you what happened are the same everywhere: a green tick for what was done, `!` for what needs a look, a red cross for what failed (with the command that fixes it), and a `next` block for what to type next. The colours are the terminal's own, so they follow the theme, and `NO_COLOR` or a pipe gives plain text.

| Command | What it does |
|---|---|
| [`quarkos-control`](/use/control/) `[section]` (short: `qctl`; also `quarkos control`) | the terminal interface for the whole machine. `quarkos-control session` opens the session menu. `quarkos-control headset toggle` switches a Bluetooth headset between music and call mode (<kbd>Super</kbd> <kbd>m</kbd>). `quarkos-control apply` puts back the power profile and sound devices it remembers (run at login). `quarkos-control backup run JOB` runs a backup job (the timer runs the same). `quarkos-control dump wifi\|bluetooth\|screens\|vpn\|power\|sound\|state\|logs` prints what the backend sees as JSON, for debugging |
| [`quarkos theme`](/use/look/) | the theme of the machine and its variant: `list`, `current`, `set NAME [--variant dark\|light]` (iris, signal or one you added; asks for the administrator password), `--variant dark\|light\|toggle` (dark or light for GTK, sway, waybar, mako, the lock screen, Alacritty, Helix, btop, Atuin, sofka, the prompt, fzf, eza and the wallpaper; Super+Shift+t toggles it; it asks for the administrator password to switch the login screen and Brave's theme), `sync` (the login screen and Brave follow the variant, asks again), `check FILE`, `add FILE`, `remove NAME` and `path [NAME]` for a theme of your own ([Your own theme](/use/your-own-theme/)). `init` makes the links of your home match the current scheme and theme (run at login). Each command prints a line for every step, and asks for the administrator password itself (once, after one muted line) only when it changes the system. `quarkos theme --help` lists the verbs |
| [`quarkos workspace`](/use/windows/#naming-a-workspace) `[NAME]` | names the focused sway workspace (`3: mail`; **Super+Shift+r** runs it). With no name it asks, in a small floating window when started from a key; `""` takes the name away. The number stays in front, so the number keys still find the workspace |
| [`quarkos theme wallpaper`](/use/look/) | `list`, `current`, `set NAME`: the one wallpaper of the desktop, the lock screen and the login screen, drawn in the colours of the theme in use (`set` asks for the administrator password itself). It is a verb of `quarkos theme` |
| `quarkos screenshot [area\|screen\|window]` | saves a PNG to `~/inbox/screenshots`, copies it to the clipboard and notifies: `area` lets you drag a rectangle (Print), `screen` is the whole screen (Shift+Print), `window` is the focused window (Super+Print) |
| [`quarkos view`](/use/files/#viewing-images-videos-and-pdfs) `[FILE...]` (short: `view`) | shows images, videos, audio and PDFs in a small window with the arrow keys to go from one file to the next; nothing given shows `~/inbox` |
| `quarkos lock` | locks the screen: `quarkos-lock`, one square card (user name, password field, time and date) over the wallpaper, in the colours of the current theme (Super+Ctrl+l, the idle handler, before suspend) |
| [`quarkos system home`](/use/files/) `[status\|apply]` | brings an **existing** home folder to the quarkos layout. A new account already has it. It works on your own home folder and never asks for the administrator |
| [`trash-it`](/use/files/) | what `rm` is in zsh: moves to `~/.trash` (`/root/.trash` for root) instead of deleting. `--list`, `--restore NAME`, `--purge NAME`, `--empty`, `--size`. `\rm` is the real one |
| `quarkos tools lock [--bump]`, `audit [DIR]`, `policy` | the gate between your mise tool list and its lock file: one line per tool (tick, `!` for an exception of your policy, cross for a tool that is too weak), exit status 1 when one is. See [mise tools and provenance](/security/developer-tools/) |
| `quarkos system dns [strict\|opportunistic\|off]` | shows or changes how names are resolved: DNS over TLS (strict, the default), TLS when possible, or the network's own DNS (for a captive portal). `current` prints the mode word only. A change asks for the administrator password itself |
| `quarkos system disk` | how the disk unlocks and how to change it: `status`, `enroll [--pin]`, `remove` (every verb asks for the administrator password itself, once). See [Disk unlock](/security/disk-unlock/) |
| [`quarkos system key`](/use/security-key/) `[status\|enroll\|remove\|usbguard allow\|forget\|lock on\|off\|report]` | a security key for the login screen, the lock screen and run0 (its PIN and a touch, the password stays), USBGuard for that key only, and a lock when it is unplugged. Nothing is on until you enroll a key. `enroll` and `remove` ask for the administrator password for the write only |
| `quarkos check audit [--all] [--root] [--static]` | read-only check that the hardening is in effect: a count and what failed, with its fix; `--all` lists every check, `--root` asks for the administrator password for the checks that need root. It runs in the image build too (`--static`) and on the running system |
| [`quarkos check etc`](/security/etc-drift/) `[status\|accept\|scan]` | the files of `/etc` that changed since the install, and the ones in places that matter; `accept` takes the present state as the new baseline and `scan` compares now (both ask for the administrator password themselves) |
| `quarkos status` | the status box of a new shell, also on demand (see [Updates](/use/updates/)): one row each for disk, trash, image, rpm, `/etc`, tools, recipes and the two scans, the state of the whole machine at the right of the title, the command that fixes a row at the end of its line. It reads local files and never waits for the network. The newer tool releases and the scans come from `quarkos-motd-gather` (a user timer), and whether a newer image exists from `quarkos-os-status` (a root timer that asks bootc) |
| [`quarkos recipes`](/use/recipes/) `list\|info\|install\|login\|connect\|disconnect\|boot\|sync\|status\|verify\|update\|auto\|rollback\|extension\|remove` | installs, checks, updates and removes the software that is not in the image: the VPN clients NetBird, Twingate and Tailscale, the 1Password app, and the 1Password, Bitwarden and Proton Pass command lines. `list` shows what is installed, `info NAME` what a recipe is and how it is checked, `login NAME` runs the login of a VPN client as root, `boot NAME on\|off` chooses whether a VPN client starts with the computer; what changes the system asks for the administrator password itself. `status` says in words what the bar's VPN entries (NB, TG, TS) show; `extension NAME on\|off` installs or removes the official Brave extension of a password manager |

Every `quarkos` program takes its command line the same way:

- `help`, `-h` and `--help` print the help (usage, the words it takes, examples) and end with status 0.
- A word the program does not know (a verb, a mode or an option) prints `quarkos AREA has no verb 'WORD'` with the command that shows its help, and ends with status 2. A verb that takes no more words refuses the ones that are left, the same way.
- Status 2 is a wrong command line. Status 1 is a command that was understood and could not do what it was asked (a missing file, no TPM, a failed download).
- The first line of every screen is the name of the command as you type it.
- The programs that report on a machine (`check audit`, `check etc`, `status`, `system disk`) do not stop at the first problem: a failed check is a line of the report and the rest still run.

## Programs the session starts

These are not commands to type: sway, greetd and the key bindings start them, and they live in `/usr/libexec/quarkos`, out of your path.

| Program | What it does |
|---|---|
| `sway-session` | the session command greetd starts after login: sets the environment, points the theme links at the current look, runs sway |
| `idle` | the session's idle handling: dim after 30 seconds on battery, lock after 5 minutes and before suspend, display off after 10 minutes, suspend after 15 minutes on battery. The times are set in the Power section of quarkos-control |
| `osd` | the volume, microphone and brightness keys, with a notification that shows the result: `volume up\|down\|mute`, `mic mute`, `brightness up\|down` |
| `sway-lid` | with an external screen, turns the laptop panel off when the lid closes and on when it opens |
| `sway-scale` | picks a starting scale for the panel at login from its pixel width (2 for 2800 px or more, 1.5 for 2000 px or more) |

## Shell aliases

In zsh these aliases come from `/etc/quarkos/zsh-aliases.zsh`; put your own in `~/.config/zsh/aliases.zsh`, which is read after it.

| Alias | Is |
|---|---|
| `view` | `quarkos view` |
| `rm` | `trash-it`; `\rm` is the real one |
| `sudo`, `run0` | `run0 --background=` (run0 without the red terminal background) |
| `du` | with no argument, the folders of the present one by size, biggest first; with arguments it is the real `du` (`du -sh dir`) |
| `ls`, `ll` | `eza --group-directories-first -l`; `lsa` adds hidden files |
| `cat` | `bat` with highlighting only: no frame, line numbers or pager. Into a pipe or a file it writes what `cat` writes; `\cat` is the plain one (zsh and bash) |
| `mv`, `ln`, `mkdir` | `mv -iv`, `ln -ivs`, `mkdir -p` |
| `k`, `kns` | `kubectl`, and `kubectl config set-context --current --namespace` |
| `gta` `gtc` `gto` `gtl` `gtd` | git add, commit, push origin, log, diff |
| `df`, `grep`, `ip` | `df -H`, `grep --color=auto`, `ip -c` |
| `p`, `c`, `cl`, `hg` | `pwd`, `cd`, `clear`, `history \| grep` |
| `as` `asp` `asv` `asg`, `tf` `tfp` `tfa` `tfaa` `tfd` | `ansible`, `ansible-playbook`, `ansible-vault`, `ansible-galaxy`, and `tofu` with `plan`, `apply`, `apply --auto-approve`, `destroy`: they work when you install those tools with mise, none is in the image |

`bat` uses the quarkos theme, which is made of the terminal's colour numbers, so it follows `quarkos theme`, also for what is already on the screen. A `--theme` line in your bat config or `BAT_THEME` wins. Themes of your own go in `~/.config/bat/themes`; after `bat cache --build` bat reads your cache instead of the one of the image, and the quarkos theme is in it only if you copy `bat.tmTheme` from `~/.config/quarkos/theme` there as `quarkos.tmTheme` first.

## Administration without sudo

`sudo`, `su`, `pkexec`, `chsh` and `chfn` are removed. Use `run0`, which asks for your password in the terminal. In zsh, `sudo` is an alias for `run0`. `passwd` is not setuid either, so changing a password is `run0 passwd <user>`.

The `quarkos` commands that need the administrator ask for it themselves, through `run0`, in a unit named after the command and a number of its own (`quarkos-run-theme-1a2b3c4d`): the number is new each time, so a key that starts one while another still waits for its password does not meet "unit already exists".

```bash
quarkos system dns off             # captive portal: use the network's DNS for a while (asks for the password itself)
run0 bootc upgrade          # fetch the next OS image
```

## USB devices

[USBGuard](/security/usbguard/) blocks a new USB device unless it is built in, mass storage, or was connected at the first start. A notification names the command:

```bash
usbguard list-devices -b          # what is blocked
usbguard allow-device 12          # allow once
usbguard allow-device 12 -p       # allow and remember
```
