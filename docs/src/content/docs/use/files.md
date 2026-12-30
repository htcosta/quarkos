---
title: "Files, trash and the home folder"
description: "The home folder layout (inbox and data), and rm moving files to a trash instead of deleting them."
---

## The home folder

A home folder follows one rule: `inbox` for what arrives and `data` for what you keep. Nothing in the system creates the usual desktop folders (Desktop, Documents, Music, Pictures, Videos, Templates, Public). One layout means the screenshot tool, the browser and your own scripts agree on where things are, with no choice to make.

```text
~/
├── inbox/
│   └── screenshots/
└── data/
```

- A new account gets the layout from `/etc/skel`. `~/.config/user-dirs.dirs` says where `XDG_DOWNLOAD_DIR` (`~/inbox`) and `XDG_DOCUMENTS_DIR` (`~/data`) are; every other directory is "not set".
- `xdg-user-dirs` is switched off: `/etc/xdg/user-dirs.conf` has `enabled=False`, and the sway session does not call `xdg-user-dirs-update`.
- Screenshots are saved to `~/inbox/screenshots`, named by the second they were taken; a second shot in the same second gets `-2`, `-3`. Esc while dragging the rectangle takes nothing and says nothing.
- **Nothing runs from `~/inbox`.** A program or a script made executable there fails with "Permission denied" (an SELinux rule, [SELinux](/security/selinux/#nothing-runs-from-inbox)); copy it out first. `sh file.sh` still works.
- **Brave may use only `~/inbox` and its own profile.** It runs in its own SELinux domain (see [SELinux](/security/selinux/)). Files you want to upload go into `~/inbox`. The file dialog opens there and refuses a pick from elsewhere in your home folder, such as `~/data`, for opening and for saving (the dialog serves every program that asks the desktop for a file, so this holds for them too). Folders outside your home, such as a USB stick, can still be browsed.
- The files you get from `/etc/skel` are yours from then on: the system never rewrites them. The colours of the desktop and the terminal are not among them: they are links into the image ([Look](/use/look/)).

### Dot files you may see

- **No bash dot files.** The shell is zsh (`.zshrc`, `.zprofile`), so a new account has no `.bashrc`, `.bash_profile`, `.bash_logout` or `.bashrc.d`. A bash still gets mise, the eza `ls` and the bat `cat` from `/etc/profile.d`.
- **`~/.local/share/flatpak/db` is not Flatpak.** There is no Flatpak in the image. The folder is where the desktop portals' permission store (`xdg-permission-store`) keeps its database: the path is fixed inside the program, and the file chooser and screen sharing portals start it. It is normally empty.

### An account that already exists

```bash
quarkos system home status     # what differs from the layout
quarkos system home apply      # move to the layout
```

```text
quarkos system home             the layout of your home folder

! ~/Music                  has 1 file(s): move to ~/data
! ~/Downloads              has 1 file(s), goes to ~/inbox
! ~/inbox                  missing, apply makes it
! ~/inbox/screenshots      missing, apply makes it
! ~/data                   missing, apply makes it
! ~/.config/user-dirs.dirs differs from /etc/skel

next
  quarkos system home apply    move to the layout
```

Both verbs work on your own home folder and never ask for the administrator. `apply` prints one line for each thing it did (a tick), a `!` for each old folder it kept, and says so when the folder was already in the layout. It replaces `~/.config/user-dirs.dirs` with the one from `/etc/skel` (the old one is kept as `user-dirs.dirs.bak`), renames `~/downloads` and `~/Downloads`, the folders of earlier layouts, to `~/inbox` (merged when both exist) and moves `~/Pictures/Screenshots` into `~/inbox/screenshots`. The old folders are removed only when they are empty; a folder with files in it is left alone and listed, so you move the files to `~/data` yourself.

## Viewing images, videos and PDFs

`quarkos view` (the `view` of the shell) shows images, videos, audio and PDFs in a small window in the middle of the screen, one file after the other. There is no program to name: it is the same engine as the browser, set up for this one job, and it is what "open" means for these files everywhere (`/etc/xdg/mimeapps.list`).

```bash
view                  # everything viewable in ~/inbox, newest first
view photo.png        # that file; the other files of its folder follow with the arrow keys
view a.pdf b.mp4      # exactly these
view ~/inbox/trip     # the files of a folder
```

| Key | What it does |
|---|---|
| <kbd>→</kbd> <kbd>l</kbd> / <kbd>←</kbd> <kbd>h</kbd> | next file / previous file |
| <kbd>Home</kbd> <kbd>End</kbd> | first file, last file |
| <kbd>Space</kbd> | play or pause a video |
| <kbd>Shift</kbd> <kbd>→</kbd> / <kbd>←</kbd> | seek 5 seconds in a video |
| <kbd>f</kbd> | full screen |
| <kbd>Esc</kbd> <kbd>q</kbd> | close |

A click on a picture shows it at its real size and back; the arrows at the edges of the window do what the keys do. A PDF has its own controls: click in it to scroll and turn its pages with the arrow keys, and click outside it (or use the arrows at the edge of the window) to go to the next file.

- **Nothing of your own is touched.** The window uses a profile that is made for it and deleted when it closes: no extensions, no sync, no history, no saved settings. It has **no network at all**: it runs in its own SELinux domain, `quarkos_viewer_t`, which cannot create a network socket, so a PDF or an SVG that asks for a remote picture gets nothing, and `~/inbox` is read only for it ([SELinux](/security/selinux/#the-viewer)).
- **The browser can only read `~/inbox`** ([SELinux](/security/selinux/)). A file from anywhere else is copied into `~/inbox/.viewing-…` while the window is open and the copy is deleted when it closes (and a copy left by a window that was killed is swept away at the next start once it is a day old); a big video takes a moment to copy. A file that is already in `~/inbox` is shown where it is.
- **Formats.** PNG, JPEG, GIF, WebP, AVIF, BMP, SVG and ICO; MP4, M4V, WebM, MKV, MOV and OGV; MP3, FLAC, Ogg, Opus, M4A, WAV and AAC; PDF. Whatever Brave cannot play (a codec it lacks) shows an error in the window.

## The trash

In zsh, `rm` is an alias for **`trash-it`** (`alias rm="trash-it"` in `/etc/quarkos/zsh-aliases.zsh`), for your account and for root. Nothing is deleted: it is moved to a trash folder, with a note of where it came from, so a mistake costs nothing.

| Account | Trash folder | How |
|---|---|---|
| you | `~/.trash` | `rm file` |
| root | `/root/.trash` | `run0 -i` and then `rm file`, or `run0 trash-it file` |

It refuses the system folders: `/`, the top level ones (`/etc`, `/usr`, `/var`...), the ones directly under `/usr` and `/var` (`/usr/bin`, `/var/lib`) and the home folder of any account; the message says so, and `\rm` is the way when it is meant. A file on another disk (a USB stick) is moved by copying it to the trash of your home folder, and the copy stays there until you empty the trash: for a secret on a stick use `\rm`.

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

An item is named `NAME_YYYYMMDD_HHMMSS` (a counter is added when two land in the same second). A dot file or folder (`.env`, `.git`, `.ssh`) is an item like any other, named `.env_YYYYMMDD_HHMMSS`: it is listed, restored, purged and counted, and `--empty` deletes it. (Before this was fixed the listing skipped every name that began with a dot, so such items stayed on the disk, unseen by `--empty` and by the size; they show up now and can be restored or purged.) A small file in `~/.trash/.info` keeps its original path and time, and `~/.trash/.stat` keeps the total, so that the status box never has to walk the folder.

**What it refuses to move**, with a message: `/`, `.`, `..`, your home folder, the top level system folders (`/etc`, `/usr`, `/var` and so on), the trash itself and what is already in it (use `--purge` or `--empty`), and names with a line break in them (use `\rm`). `--no-preserve-root` is not accepted. Moving to another file system copies and then removes, which is slow for something big.

### Where the size shows

- **The status box** of a new shell has a `trash` row: the number of items and the size, marked `!` from 1 GiB, with `trash-it --empty` at the end of the line. It reads two numbers from `~/.trash/.stat`, so nothing is scanned.
- **quarkos-control** has a **Trash** section (`qctl trash`, or `:trash`); your trash size is also a line of the Disk tile on the dashboard. The list shows each item with its original path; <kbd>r</kbd> restores, <kbd>x</kbd> deletes one for good, <kbd>e</kbd> empties (each asks first).
- **Root's trash** is in `/root`, which your account cannot read, so it starts **locked**. Press <kbd>u</kbd> in the Trash section: the interface steps aside for the system's own password prompt (`run0`), one elevated command writes root's list to a file in your runtime folder, and the section shows it. <kbd>a</kbd> switches between the two lists. Every action on root's trash asks `run0` again (the system may remember your password for a few minutes). You do not have to start `qctl` with `run0`.
