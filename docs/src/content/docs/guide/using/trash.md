---
title: "The trash (rm)"
description: "rm moves things to a trash folder instead of deleting them: ~/.trash for you, /root/.trash for root, how to restore and empty, and where the size shows."
sidebar:
  order: 28
---

In zsh, `rm` is an alias for **`trash-it`** (`alias rm="trash-it"` in `/etc/quarkos/zsh-aliases.zsh`), for your account and for root. Nothing is deleted: it is moved to a trash folder, with a note of where it came from, so a mistake costs nothing.

| Account | Trash folder | How |
|---|---|---|
| you | `~/.trash` | `rm file` |
| root | `/root/.trash` | `run0 -i` and then `rm file`, or `run0 trash-it file` |

`\rm file` or `command rm file` is the real `rm`, for a full disk or a secret that has to be destroyed. **Only zsh has the alias**: the bash of the emergency shell keeps the real `rm`, so a full disk can always be cleaned. Scripts, `mise`, `podman` and other programs call the real `rm` too; the alias is only for what you type.

## Using it

```
rm FILE...                           move to the trash (the flags of rm are accepted: -r -R -d do nothing, a folder is moved whole;
                                     -f is silent about a missing file; -v prints each move; -i asks first)
trash-it --list                      what is in the trash, newest first, with the original path
trash-it --restore NAME              move NAME (as --list shows it) back where it came from; it refuses to overwrite
trash-it --purge NAME                delete one item for good
trash-it --empty [--older-than 30]   delete everything, or what is older than 30 days, for good (asks; -y skips the question)
trash-it --size                      "12 items, 2.3MB in /home/ha/.trash"
```

An item is named `NAME_YYYYMMDD_HHMMSS` (a counter is added when two land in the same second). A small file in `~/.trash/.info` keeps its original path and time, and `~/.trash/.stat` keeps the total, so that the status box never has to walk the folder.

**What it refuses to move**, with a message: `/`, `.`, `..`, your home folder, the top level system folders (`/etc`, `/usr`, `/var` ...), the trash itself and what is already in it (use `--purge` or `--empty`), and names with a line break in them (use `\rm`). `--no-preserve-root` is not accepted. Moving to another file system copies and then removes, which is slow for something big.

## Where the size shows

- **The status box** of a new shell has a `trash` row: the number of items and the size, yellow from 1 GiB, with the command to empty it. It reads two numbers from `~/.trash/.stat`, so nothing is scanned.
- **quarkos-control** has a **Trash** section (`qctl trash`, or `:trash`), and your trash size is also a line of the Disk tile on the dashboard and a badge in the sidebar from 1 GiB. The list shows each item with its original path; <kbd>r</kbd> restores, <kbd>x</kbd> deletes one for good, <kbd>e</kbd> empties (each asks first).
- **Root's trash** is in `/root`, which your account cannot read, so it starts **locked**. Press <kbd>u</kbd> in the Trash section: the interface steps aside for the system's own password prompt (`run0`), one elevated command writes root's list to a file in your runtime folder, and the section shows it. <kbd>a</kbd> switches between the two lists. Nothing else is unlocked, and every action on root's trash asks `run0` again (the system may remember your password for a few minutes). You do not have to start `qctl` with `run0`.

## Tests

`trash-it` was tried in a scratch folder: files, folders, spaces, a symlink, `-rf`, a missing file with and without `-f`, two items in the same second, every refusal above, restore, restore onto an existing file, purge, `--empty` without a terminal, names that look like options, and root using `/root/.trash` whatever `$HOME` says. The section and the backend have unit tests. **Not yet tried on the image:** the alias in a real zsh, root's unlock prompt inside `qctl`.
