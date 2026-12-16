---
title: "Home folder layout"
description: "A quarkos home folder holds downloads and data, and nothing else is created."
sidebar:
  order: 30
---

A home folder follows one rule: `downloads` for what arrives and `data` for what you keep. Nothing in the system creates the usual desktop folders (Documents, Music, Pictures, Videos, Desktop), and `quarkos-home` removes them from an existing home. One layout means the screenshot tool, the browser and your own scripts agree on where things are, with no choice to make.

A home folder has two folders and the usual dot files:

```text
~/
├── downloads/
│   └── screenshots/
└── data/
```

There is no Desktop, Documents, Music, Pictures, Videos, Templates or Public folder, and nothing recreates them.

## Dot files you may still see

- **No bash dot files.** The shell is zsh (`.zshrc`, `.zprofile`), so a new account has no `.bashrc`, `.bash_profile`, `.bash_logout` or `.bashrc.d`. A login bash still gets mise and the eza `ls` from `/etc/profile.d`. An account made earlier keeps its old bash files; they can be deleted.
- **`~/.local/share/flatpak/db` is not Flatpak.** There is no Flatpak in the image. The folder is where the desktop portals' permission store (`xdg-permission-store`) keeps its database: the path is fixed inside the program, and the file chooser and screen sharing portals start it. It is created at the first login and is normally empty.

## How it is made

- A new account gets the layout from `/etc/skel`. `~/.config/user-dirs.dirs` says where `XDG_DOWNLOAD_DIR` (`~/downloads`) and `XDG_DOCUMENTS_DIR` (`~/data`) are; every other directory is "not set".
- `xdg-user-dirs` is switched off: `/etc/xdg/user-dirs.conf` has `enabled=False`, its autostart entry and user service are gone, and the sway session does not call `xdg-user-dirs-update`.
- Screenshots are saved to the download folder's `screenshots` directory.
- **Brave may use only `~/downloads` and its own profile.** It runs in its own SELinux domain (see [SELinux](/guide/security/selinux/)). Files you want to upload go into `~/downloads`.

## An account that already exists

```bash
quarkos-home status     # what differs from the layout
quarkos-home apply      # move to the layout
```
