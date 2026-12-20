---
title: "Files, trash and the home folder"
description: "The home folder layout (downloads and data), and rm moving files to a trash instead of deleting them."
---

## The home folder

A home folder follows one rule: `downloads` for what arrives and `data` for what you keep. Nothing in the system creates the usual desktop folders (Desktop, Documents, Music, Pictures, Videos, Templates, Public). One layout means the screenshot tool, the browser and your own scripts agree on where things are, with no choice to make.

```text
~/
├── downloads/
│   └── screenshots/
└── data/
```

- A new account gets the layout from `/etc/skel`. `~/.config/user-dirs.dirs` says where `XDG_DOWNLOAD_DIR` (`~/downloads`) and `XDG_DOCUMENTS_DIR` (`~/data`) are; every other directory is "not set".
- `xdg-user-dirs` is switched off: `/etc/xdg/user-dirs.conf` has `enabled=False`, and the sway session does not call `xdg-user-dirs-update`.
- Screenshots are saved to `~/downloads/screenshots`.
- **Brave may use only `~/downloads` and its own profile.** It runs in its own SELinux domain (see [SELinux](/security/selinux/)). Files you want to upload go into `~/downloads`.
- The files you get from `/etc/skel` are yours from then on: the system never rewrites them. The colours of the desktop and the terminal are not among them: they are links into the image ([Look](/use/look/)).

### Dot files you may see

- **No bash dot files.** The shell is zsh (`.zshrc`, `.zprofile`), so a new account has no `.bashrc`, `.bash_profile`, `.bash_logout` or `.bashrc.d`. A login bash still gets mise and the eza `ls` from `/etc/profile.d`.
- **`~/.local/share/flatpak/db` is not Flatpak.** There is no Flatpak in the image. The folder is where the desktop portals' permission store (`xdg-permission-store`) keeps its database: the path is fixed inside the program, and the file chooser and screen sharing portals start it. It is normally empty.

### An account that already exists

```bash
quarkos-home status     # what differs from the layout
quarkos-home apply      # move to the layout
```

`apply` replaces `~/.config/user-dirs.dirs` with the one from `/etc/skel` (the old one is kept as `user-dirs.dirs.bak`), renames `~/Downloads` to `~/downloads` (merged when both exist) and moves `~/Pictures/Screenshots` into `~/downloads/screenshots`. The old folders are removed only when they are empty; a folder with files in it is left alone and listed, so you move the files to `~/data` yourself.

## Browsing files: Yazi

`y` opens **Yazi**, the file manager of the terminal, and leaves you in the folder you were in when you quit it (`q`; `Q` quits and stays where you started). It has **two columns**: the current folder on the left and, on the right, what is under the cursor: the preview of a file or the content of a folder. The parent folder is one key away (`h` or the left arrow goes up, `l` or the right arrow goes in), so you move through the tree like a trail of columns.

| Key | What it does |
|---|---|
| `j` `k`, arrows | move |
| `h` `l`, arrows | up one folder, into a folder or open a file |
| `Space`, `v` | select a file, select a range |
| `y` `x` `p` | copy, cut, paste |
| `d` `D` | `d` moves to the desktop trash (`~/.local/share/Trash`, not the `~/.trash` that `rm` uses) and `D` deletes for good; both ask first |
| `a` `r` | new file or folder (end the name with `/`), rename |
| `/` `f` | search, filter |
| `~` | all the keys |
| `q` | quit |

The colours are the theme's and follow the dark and light switch; the borders, the selection and the dialogs are square like the rest. The layout is in `~/.config/yazi/yazi.toml`, copied from `/etc/skel` when the account was made: `ratio = [1, 4, 3]` there brings back Yazi's three columns, with the parent folder (an account that already exists gets the file with `cp -rn /etc/skel/. ~`). Images are not previewed: Alacritty cannot show pictures in the terminal. Yazi comes from its developer and is checked at build time ([Command-line tools](/build/tools/)).

## The trash

In zsh, `rm` is an alias for **`trash-it`** (`alias rm="trash-it"` in `/etc/quarkos/zsh-aliases.zsh`), for your account and for root. Nothing is deleted: it is moved to a trash folder, with a note of where it came from, so a mistake costs nothing.

| Account | Trash folder | How |
|---|---|---|
| you | `~/.trash` | `rm file` |
| root | `/root/.trash` | `run0 -i` and then `rm file`, or `run0 trash-it file` |

`\rm file` or `command rm file` is the real `rm`, for a full disk or a secret that has to be destroyed. **Only zsh has the alias**: the bash of the emergency shell keeps the real `rm`, so a full disk can always be cleaned. Scripts, `mise`, `podman` and other programs call the real `rm` too; the alias is only for what you type.

### Using it

```text
rm FILE...                           move to the trash (the flags of rm are accepted: -r -R -d do nothing, a folder is moved whole;
                                     -f is silent about a missing file; -v prints each move; -i asks first)
trash-it --list                      what is in the trash, newest first, with the original path
trash-it --restore NAME              move NAME (as --list shows it) back where it came from; it refuses to overwrite
trash-it --purge NAME                delete one item for good
trash-it --empty [--older-than 30]   delete everything, or what is older than 30 days, for good (asks; -y skips the question)
trash-it --size                      "12 items, 2.3MB in /home/alice/.trash"
```

An item is named `NAME_YYYYMMDD_HHMMSS` (a counter is added when two land in the same second). A small file in `~/.trash/.info` keeps its original path and time, and `~/.trash/.stat` keeps the total, so that the status box never has to walk the folder.

**What it refuses to move**, with a message: `/`, `.`, `..`, your home folder, the top level system folders (`/etc`, `/usr`, `/var` and so on), the trash itself and what is already in it (use `--purge` or `--empty`), and names with a line break in them (use `\rm`). `--no-preserve-root` is not accepted. Moving to another file system copies and then removes, which is slow for something big.

### Where the size shows

- **The status box** of a new shell has a `trash` row: the number of items and the size, yellow from 1 GiB, with the command to empty it. It reads two numbers from `~/.trash/.stat`, so nothing is scanned.
- **quarkos-control** has a **Trash** section (`qctl trash`, or `:trash`); your trash size is also a line of the Disk tile on the dashboard. The list shows each item with its original path; <kbd>r</kbd> restores, <kbd>x</kbd> deletes one for good, <kbd>e</kbd> empties (each asks first).
- **Root's trash** is in `/root`, which your account cannot read, so it starts **locked**. Press <kbd>u</kbd> in the Trash section: the interface steps aside for the system's own password prompt (`run0`), one elevated command writes root's list to a file in your runtime folder, and the section shows it. <kbd>a</kbd> switches between the two lists. Every action on root's trash asks `run0` again (the system may remember your password for a few minutes). You do not have to start `qctl` with `run0`.
