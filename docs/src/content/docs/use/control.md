---
title: "quarkos-control"
description: "The terminal control center: a dashboard and seventeen sections for Wi-Fi, network, VPN, firewall, sound, displays, power, security, updates, backup and more."
---

`quarkos-control` (**Super+n**, the gear in the bar, `qctl`, or `quarkos-control [section]`; the key and the gear **toggle**: pressing again closes the window, and `quarkos control toggle [section]` does the same from a terminal) is a terminal program for the things a computer needs to look at and change. It opens as a floating Alacritty window (`app_id quarkos-control`, 88 % of the screen). It is written in Go with Bubble Tea and lives in `control/` in the repository.

It **wraps the tools the system already has** and adds no daemon, so what it shows and what a script does cannot disagree. The seventeen sections are Dashboard, Wi-Fi, Bluetooth, Network, VPN, Firewall, Traffic, Sound, Displays, Power, Security, SELinux, Logs, Hardware, Updates, Backup and Trash.

## The screen

There is no list of sections on the screen: the **dashboard is home**. A tile opens its section, `:` goes to any section by name, and <kbd>Esc</kbd> from a page comes back to the dashboard, to the tile you came from.

**The top line** reads like the title of any `quarkos` command. Left: `quarkos-control` in the accent, then where you are: on the dashboard the host, the user and the uptime, on a page the way here (`Dashboard › Backup › Jobs › Home folder`). Right: on a page, what needs looking at in the other sections (`! Logs 2 fatal  SELinux 6  Security 1 bad`; the page you are on does not repeat its own count), and `live`.

**The look** is the one of [the commands](/use/commands/): `✓` ok, `!` warning, `✗` bad and a muted `·` note are the only state marks, keys and commands you can type are bold, what they do is muted, and a question starts with an accent `?`. The accent is otherwise kept for the program name, section titles and whatever has the focus.

**The page** is in square panels with the title in the border. Only the panel that has the focus has an accent-coloured border (iris in the iris theme); the others are grey. The text and status colours are the terminal's own palette and the accent comes from the theme in use, so the dark and light switch and `quarkos theme set` recolour it.

**The key line** has two zones. Left: the keys of this page, most used first; when the window is too narrow the last ones go and `? more` takes their place. Right, the same on every page: `esc dashboard  ? keys  : go to  q quit`.

The dashboard follows the window size: 1 to 4 columns of tiles by width, full tiles when every one fits, one-line tiles when they only fit that way, and a page that scrolls, with a line that says so, when even that is too much.

| Key | What it means, on every page |
|---|---|
| <kbd>Esc</kbd> | one level up: it closes a popup or a form first, then goes from a page to the dashboard. It never changes or deletes anything |
| <kbd>Tab</kbd> <kbd>Shift</kbd> <kbd>Tab</kbd> | the next and the previous panel of the page (a tile on the dashboard). Never another section |
| <kbd>←</kbd> <kbd>→</kbd> | the panel to the left or right. Pages that need the arrows themselves (Sound, Power, Firewall, Network) keep them, and only <kbd>Esc</kbd> leaves |
| <kbd>↑</kbd> <kbd>↓</kbd> (or <kbd>j</kbd> <kbd>k</kbd>) | move in the list or form that has the focus |
| <kbd>Enter</kbd> | the main thing for the selected row: connect, open, change a value. On the dashboard it opens the tile's section |
| <kbd>m</kbd> | the **actions list** of the selected row (Wi-Fi, VPN, Firewall, Backup jobs and snapshots, Trash, Security, Traffic, Updates, Hardware): every action with its letter, deleting ones in red. The letters work without opening it. Displays uses <kbd>m</kbd> for the resolution, so its list opens with <kbd>Enter</kbd> |
| <kbd>:</kbd> | go to: type a few letters of a section (`pow`, `bt`, `wifi`), <kbd>Enter</kbd> goes there. The list shows every section in its group with its word of state (`2 fatal`, `6`, `90%`) |
| <kbd>[</kbd> <kbd>]</kbd> | previous or next section, from anywhere |
| <kbd>!</kbd> | the next section that has something to look at (Logs, SELinux, Security, Backup, Updates, Hardware, Firewall) |
| <kbd>?</kbd> | all the keys of this page, and the ones that mean the same everywhere |
| <kbd>q</kbd>, <kbd>Ctrl</kbd> <kbd>c</kbd> | quit |

A dialog, a text box or a form takes every key until it closes, so <kbd>q</kbd> is a letter there, not quit. The mouse wheel moves the selection.

## The sections

| Section | Wraps | What you can do |
|---|---|---|
| Dashboard | `/proc`, `/sys`, and the other sections' tools | processor with a history graph, memory, disks, battery and profile, Wi-Fi, the **VPN** clients (a tile that is there only when a client is installed), network traffic, and a Devices line: Bluetooth, sound, displays, profile, what Hardware has found (firmware updates, USB devices waiting) and the Trash count. <kbd>Enter</kbd> on a tile opens its section |
| Wi-Fi | `nmcli` (NetworkManager, with iwd underneath) | an **active connection** panel (address, gateway, band and channel, speed, signal history, DNS), the networks in range, and the **saved networks** with auto-connect and priority. <kbd>Enter</kbd> connect, <kbd>r</kbd> rescan, <kbd>d</kbd> disconnect, <kbd>f</kbd> forget, <kbd>h</kbd> hidden network, <kbd>p</kbd> radio; on a saved network <kbd>a</kbd> auto-connect, <kbd>+</kbd> <kbd>-</kbd> priority |
| Bluetooth | `bluetoothctl` (BlueZ) | the adapter, **paired** devices and **nearby** ones. <kbd>Enter</kbd> connect, disconnect or pair, <kbd>s</kbd> scan, <kbd>f</kbd> forget, <kbd>p</kbd> power |
| Network | `nmcli`, `quarkos system dns`, `chrony`, `hostnamectl` | see [Network](#network) |
| VPN | `quarkos recipes` | the VPN clients you installed (NetBird, Twingate, Tailscale), what each one is doing, and the keys to turn it on or off, log in and update. See [VPN](#vpn) |
| Firewall | `nft` (through files) | see [Firewall](#firewall) |
| Traffic | `ss`, `resolvectl monitor` (through the collector) | the connections with program, host name, speed and total; by program; what is listening; the DNS questions. See [Traffic](#traffic) |
| Sound | `wpctl` (WirePlumber) | **Output** and **Input** panels. <kbd>Enter</kbd> use as default, <kbd>←</kbd> <kbd>→</kbd> or <kbd>-</kbd> <kbd>+</kbd> volume, <kbd>m</kbd> mute. With a Bluetooth headset connected, <kbd>c</kbd> switches it between **music mode** (stereo, its microphone off) and **call mode** (its microphone on, mono sound). The headset stays in that mode, also after reconnecting, until you switch back |
| Displays | `swaymsg`, `brightnessctl`, DDC/CI, `wl-mirror` | the **arrangement drawn to scale**, the screens, and the brightness of the selected one. <kbd>e</kbd> on or off, <kbd>m</kbd> resolution, <kbd>s</kbd> **scale** (a list from 100 % to 300 % with the room each leaves on the desktop), <kbd>l</kbd> **position** (put a screen right of, left of, above or below another one, **mirror** one screen on another, or use one screen alone; a screen standing there moves along, and the others close up so none is cut off, also after <kbd>e</kbd>), <kbd>t</kbd> rotate, <kbd>+</kbd> <kbd>-</kbd> brightness, <kbd>f</kbd> forget. Brightness is the backlight on a laptop panel and **DDC/CI** on an external monitor (a monitor that does not answer says so and keeps its own buttons). A mirror you keep comes back at the next session |
| Power | `powerprofilesctl`, `/sys/class/power_supply`, logind | the profile (`power-saver`, `balanced`, `performance`), the battery (charge, draw, health, cycles, the charge limit), and **when to turn things off**. See [Power](#power-when-to-turn-things-off) |
| Security | `/sys`, `systemctl`, `quarkos check audit`, `quarkos check etc`, the status box scans | this machine right now (Secure Boot, SELinux, disk, firewall, USBGuard, `/etc` against the install, services), the audit, the vulnerability scan (grype) and the secrets scan (betterleaks). <kbd>c</kbd> runs the audit, <kbd>s</kbd> the two scans, <kbd>a</kbd> accepts the changes in `/etc` (asks for your password) |
| SELinux | the journal | every denial, grouped, in plain words, read only. Denials that quarkos' own policy causes on purpose (a sandbox asking for a user namespace, AF_ALG sockets) are marked **expected**, counted separately and never shown as not reviewed. <kbd>i</kbd> marks another group reviewed, <kbd>t</kbd> changes the range |
| Logs | the journal | warnings and worse from services, the kernel and your session, with a short explanation for common ones, grouped: the same message is one problem, however often it repeats (the count is the column `n`). A message that repeats 100 times or more is flagged as a **flood**, in red, with how often it came per minute: something is failing in a loop and it hides the rest. <kbd>/</kbd> filter, <kbd>v</kbd> severity, <kbd>w</kbd> where from, <kbd>x</kbd> mute a pattern |
| Hardware | `/proc`, `lspci`, `lsblk`, `fwupdmgr`, `usbguard` | what the computer is made of, the **firmware** fwupd knows (and the vendor's newer versions), and the **USB devices** USBGuard blocked or allowed. <kbd>u</kbd> install firmware updates, <kbd>c</kbd> refresh the vendors' list, <kbd>a</kbd> allow a USB device always, <kbd>o</kbd> once |
| Updates | `quarkos-os-status`, `bootc`, `mise` | the **quarkos image** (checked daily as root, downloaded and staged by itself, shown here) and the **mise tools** that are behind. <kbd>c</kbd> check, <kbd>u</kbd> download and stage now, <kbd>R</kbd> restart, <kbd>B</kbd> roll back; for the tools <kbd>l</kbd> (`quarkos tools lock --bump`) and <kbd>i</kbd> (`mise install`) |
| Backup | `restic`, systemd timers | see [Backup](#backup) |
| Trash | `trash-it` | the size of your trash and of **root's**, the items with where they came from. <kbd>r</kbd> restore, <kbd>x</kbd> delete one for good, <kbd>e</kbd> empty (each asks), <kbd>a</kbd> your trash or root's. Root's trash starts locked: <kbd>u</kbd> asks for your password (`run0`). See [Files](/use/files/) |

### Network

Four panels (<kbd>Tab</kbd> moves between them): the **connections** NetworkManager has (cable and Wi-Fi) with a form to edit the selected one, **DNS**, **Time**, and the **host name**.

- **IPv4 and IPv6 of a connection:** automatic (DHCP) or manual (address with its prefix, gateway), IPv6 automatic or off. <kbd>A</kbd> checks the numbers (the gateway must be inside the network), applies them, and then asks you to **keep** them: <kbd>y</kbd> keeps, <kbd>n</kbd> or no answer for 15 seconds puts the old settings back, so a wrong address never strands you. A connection that is not in use is only saved. No administrator is needed for this.
- **DNS:** the mode of `quarkos system dns` (strict, opportunistic, off) and the servers: the image's default (Cloudflare's family servers, then Quad9), Cloudflare, or Quad9, the same presets as the installer. Changes are staged and applied with <kbd>A</kbd> through `run0`.
- **Time:** the NTS servers of `/etc/chrony.conf` (<kbd>d</kbd> restores the image's three), NTS or plain NTP, and the time zone. Whether the clock is synchronised comes from `timedatectl`.
- **Host:** the name, checked as an RFC 1123 label, applied with `hostnamectl`.

### VPN

The VPN clients are not in the image: you install them with `quarkos recipes` (see [Recipes](/use/recipes/)), and this section drives the ones that are installed. A client that is not installed does not show. With none installed, the section says so and names the command that installs one (`quarkos recipes install netbird`, `twingate` or `tailscale`).

- **Clients** (left) lists each client with its state and version: `✓` connected, `·` not connected, `!` needs a login (or, for Tailscale, the admin has to approve the machine) or still connecting, `✗` the service is not running. The note says how many are installed. The panel on the right is the selected client: the service, the version (with **update available** in yellow when `quarkos recipes` has seen a newer release), how the download was checked, whether the daily timer updates it by itself, and the command to log in. Below 90 columns only the list shows, and <kbd>Tab</kbd> shows the details.
- <kbd>Enter</kbd> turns the selected client **off** when it is connected, and **on** when it is not connected or needs a login. <kbd>l</kbd> runs the client's login command in the terminal (it prints a link or asks a question) and comes back when you press <kbd>Enter</kbd>; Tailscale needs `quarkos recipes login tailscale` for that, as [the recipes page](/use/recipes/) says. <kbd>u</kbd> updates the client, <kbd>a</kbd> switches its automatic updates on or off, <kbd>r</kbd> refreshes, <kbd>m</kbd> lists these actions.
- **Turning on or off, updating and the automatic-update switch change the system, so they ask for the administrator.** The popup names the command it will run (`quarkos recipes connect netbird`), and only <kbd>Enter</kbd> there asks for your password (through `run0`). Esc cancels and nothing runs.
- The list refreshes when the section opens, every 5 seconds while it is shown, and after every action. It is the same answer the VPN button in the bar shows.
- A connected client that takes **every** name lookup, so that the system's encrypted DNS is not used, has an open lock on its row and on the dashboard tile. The details say which names it is asked for (`lookups`).
- The **dashboard tile** has one line per client (`✓ NetBird connected`, `· Tailscale off`, `! Twingate needs a login`) and the number of connected clients of the installed ones (`2 of 3`) in its border. It appears only when at least one VPN client is installed, and <kbd>Enter</kbd> on it opens this section.

### Firewall

The base rules of the image (`/etc/nftables/quarkos.nft`) are shown **in words** next to the rules you add, with the policy: incoming blocked unless allowed, outgoing never filtered. <kbd>a</kbd> opens a form: a name, tcp, udp or both, a port or a range, and where from (the local network, anywhere, or one address or network), with the nftables lines it will make shown live and a warning for "anywhere".

- Every rule is **one file** in `/etc/nftables/user.d/`, which the input chain includes; a comment on the first line holds what you chose. <kbd>Space</kbd> pauses a rule (its lines are commented out, the file stays), <kbd>d</kbd> removes it, <kbd>e</kbd> changes it. Files that were not made here are listed and left alone.
- Each change shows the file and the lines, then runs through `run0` **after `nft -c` accepted the whole configuration**; if nft refuses, the file is put back and nothing is loaded. Loading replaces only the `quarkos` table.
- The **Listening** panel lists the programs waiting for connections from the network and whether the firewall lets anyone in.

### Traffic

Four views (<kbd>1</kbd> to <kbd>4</kbd>): **Connections** (direction, program, protocol, addresses, a host name when a DNS answer gave one, speed down and up, total), **Applications** (the same added up per program), **Listening** (what waits for connections, and whether it is reachable from the network) and **DNS** (every question systemd-resolved was asked and what came back). <kbd>/</kbd> filters with one syntax for all views: words match any column, `a|b` is "either", `!x` is "not", `app:brave`, `host:`, `port:443`, `proto:udp`, `dir:in`, `state:` and `rate>100K` or `total>1G`. <kbd>S</kbd> sorts, <kbd>Space</kbd> pauses, <kbd>c</kbd> clears the filter.

- **Without the collector** it runs `ss` as you: your own programs' connections have names and byte counters, root-owned programs show "-".
- **With the collector** (<kbd>s</kbd> starts `quarkos-traffic.service`, <kbd>E</kbd> makes it start at boot; both ask through `run0`) a root service writes every program's connections every 2 seconds and the DNS questions to `/run/quarkos-traffic/` (memory, readable by every local user, gone after a restart). It runs with only the capabilities it needs and the unit is sandboxed. **It is off by default.**
- **It is not a packet capture.** The numbers are the kernel's own per-connection counters, so UDP has no speed and a connection shorter than 2 seconds can be missed. DNS questions have no program name, because resolved does not tell who asked.
- Host names come only from DNS answers the machine has already seen: nothing is looked up to fill the column, so viewing traffic sends nothing anywhere.

### Backup

restic to an S3 bucket, nothing else (AWS, or any S3-compatible service). A **job** is the folders to back up, what to leave out, the endpoint, bucket and prefix, a daily time, "only on mains power", and how many daily, weekly and monthly snapshots to keep. Three panels: the jobs, a form for the selected one, and its snapshots.

- **Saving** a job writes `~/.config/quarkos/backup/jobs.json` and, after the administrator popup, a **system timer** and **system service** (`quarkos-backup-<job>.timer` and `.service` in `/etc/systemd/system`, daily, `Persistent=true`, a random delay up to 10 minutes). The service runs as **you** and its command is `quarkos-control backup run <job>`, so the backup runs also when nobody is logged in. <kbd>R</kbd> starts the same service and shows its log. <kbd>Space</kbd> pauses or resumes the schedule.
- **What a run does:** creates the repository if the bucket has none, `restic backup` (tag `quarkos-control`, one file system), then `restic forget` with your retention, and `--prune` on Sundays, then keeps the list of snapshots for this screen. Check (<kbd>c</kbd>), prune (<kbd>p</kbd>) and the refresh of the list (<kbd>S</kbd>) start the same kind of service.
- **The keys are encrypted, not hidden in a file.** The access key, the secret key and the repository password (the encryption key of the backup) are typed once, then encrypted with `systemd-creds` and this machine's own key (also sealed to the TPM where there is a TPM 2.0) into `/var/lib/quarkos/backup/<job>.cred`, readable by root only. While you save, the keys pass through one file of your runtime folder (memory, mode 0600) that the administrator step removes at once. The service has `LoadCredentialEncrypted=`, so systemd decrypts the file for that service alone, in memory, and `backup run` hands the values to restic in its environment, never on a command line. A program of your own account cannot read the file, and a copy of your home folder holds no key. The price: the interface cannot read the keys back, so changing one means typing all three again.
- **The recovery card.** Right after the keys are encrypted a card shows the repository, the keys and the **repository password** once, with the command that restores on any machine that has restic. **Put it in your password manager now.** The encrypted file is useless on another machine, and without the repository password nobody can open the backups. A new job may leave the password empty: a strong one (40 characters) is made and shown on the card.
- **Restore** (<kbd>R</kbd> on a snapshot) restores into a **new** folder `~/Restored/<id>`, never over your files; <kbd>Enter</kbd> lists the files of a snapshot; <kbd>d</kbd> deletes one snapshot and frees its space, after asking. Restore, listing, check and prune start a service with the keys, so each asks for your administrator password.
- After `bootc rollback` the older deployment's `/etc` has no backup units, but the job (your home) and the encrypted keys (`/var`) are still there: <kbd>Space</kbd> writes the units again.

### Power: when to turn things off

A table with one value for the battery and one for mains power: dim the screen after, lock the screen after, turn the display off after, suspend after (all with "never"), what closing the lid does, what it does with a monitor connected, and what the power button does. <kbd>↑</kbd> <kbd>↓</kbd> pick a row, <kbd>←</kbd> <kbd>→</kbd> pick the column, <kbd>Enter</kbd> changes the value.

- **Dimming saves the most.** On battery the screen goes down to 30 % brightness after 30 seconds without a key or a touch, and comes back at the first one; on mains power it never dims. The panel at full brightness is the largest single use of power in a laptop. Dimming does not lock the screen and does not touch a brightness you set by hand while you work.
- **Dim, lock, display and suspend times are yours.** They are written to `~/.config/quarkos/idle.conf` at once, and `/usr/libexec/quarkos/idle` (the session's `swayidle`) starts again with the new times within five seconds. It also switches by itself when you plug in or unplug the charger. Without the file: dim after 30 seconds on battery, lock after 5 minutes, display off after 10, suspend after 15 minutes on battery and never on mains power. A video that asks to keep the screen awake also holds the suspend back.
- **Lid, power button and charge limit are system settings.** Changing them only marks them `*`; <kbd>A</kbd> opens a popup that names every file it will write and what goes in, and only <kbd>Enter</kbd> there asks for your password (through `run0`, once for all changes). The files: `/etc/systemd/logind.conf.d/50-quarkos-power.conf` (then logind gets a hangup, nothing restarts), and for the charge limit `/etc/tmpfiles.d/50-quarkos-battery.conf` (so it holds after a restart) plus the same value written to the battery now. The charge limit is offered only on laptops whose firmware has the threshold.
- On a virtual machine the display is never switched off. Without a battery only the mains column is shown.

## Things worth knowing

- **Pairing** a Bluetooth device runs an interactive session with an agent, so "do these codes match?" and PIN requests become dialogs (<kbd>y</kbd> or <kbd>n</kbd>, or type the PIN).
- **A screen change reverts by itself.** After you apply a resolution, scale, rotation or position it asks you to keep it: <kbd>y</kbd> keeps it, <kbd>n</kbd> reverts at once, and it reverts on its own after 10 seconds.
- **Hidden networks** are supported (<kbd>h</kbd>). Enterprise Wi-Fi is refused with a hint to use `nmcli`.
- **No Bluetooth adapter** (or `bluetooth.service` not running) gives a clear message after 5 seconds, not a timeout.

## What is remembered, and where

| Thing | Kept by |
|---|---|
| Wi-Fi profiles | NetworkManager |
| Bluetooth pairings (paired and trusted, so they reconnect) | BlueZ |
| Default sound devices | WirePlumber |
| Lock, display and suspend times | `~/.config/quarkos/idle.conf` |
| Lid, power button | `/etc/systemd/logind.conf.d/50-quarkos-power.conf` |
| Charge limit | `/etc/tmpfiles.d/50-quarkos-battery.conf` |
| Backup jobs | `~/.config/quarkos/backup/jobs.json`, the keys in `/var/lib/quarkos/backup/` |
| The screen layout per monitor (by make, model and serial), and the power profile | `~/.local/state/quarkos/control/state.json`; sway applies the screens from `~/.config/sway/config.d/50-quarkos-outputs.conf` |

`quarkos-control apply` puts back the power profile and sound devices it remembers; sway runs it eight seconds after login. `quarkos-control --help` and its errors look like those of the other `quarkos` commands: a word it does not know is an error with exit status 2, not a silent jump to the dashboard. Tests of the program are described on [Testing](/build/testing/).
