---
title: "quarkos-control"
description: "One terminal interface for the dashboard, Wi-Fi, Bluetooth, sound, displays and power, the control center of the machine."
sidebar:
  order: 25
---

`quarkos-control` (**Super+n**, or `qctl`, or `quarkos-control [section]`) is a terminal program for the things a computer needs to look at and change.
It opens as a floating kitty window (`app_id quarkos-control`). It is written in Go with Bubble Tea and lives in `control/` in the repository.

:::note
**All 16 sections are built.** Dashboard, Wi-Fi, Bluetooth, Network, Firewall, Traffic, Sound, Displays, Power, Security, SELinux, Logs, Hardware, Updates, Backup, Trash.
Verified in a virtual machine on the image: Power's `run0` flow, the Firewall (add, pause, remove, a refused rule) and the Traffic collector. The rest is tested by unit tests and by running the program against sample or fake input; **nothing has been tried on the laptop itself.**
:::

## The screen

There is no list of sections on the screen: the **dashboard is home**. A tile opens its section, `:` goes to any section by name, and <kbd>Esc</kbd> from a page comes back to the dashboard, to the tile you came from.

**The top line.** Left: where you are. On the dashboard it is the host, the user and the uptime. On a page it is the way here (`Dashboard › Backup › Jobs › Home folder`), followed by what needs looking at in the other sections
(`▲ Logs 2 fatal  SELinux 6  Security 1 bad`; the page you are on does not repeat its own count). Right, aligned to the edge: `● live` and the program name.

**The page** is in rounded panels with the title in the border. Only the panel that has the focus has a **clay border**; the others are grey. Colours are the terminal's own palette, so the dark and light theme switch recolours it.

**The key line** has two zones. Left: the keys of this page, most used first. When the window is too narrow the last ones go and `? more` takes their place. Right, the same on every page: `esc dashboard  ? keys  : go to  q quit`.

The window that **Super+n** and the gear in the bar open is 88 % of the screen, and the dashboard follows the size: 1 to 4 columns of tiles by width, **full tiles** when every one fits, **one-line tiles** when they only fit that way
(all of them stay visible on a 1366 x 768 screen), and a page that scrolls, with a line that says so, when even that is too much.

| Key | What it means, on every page |
|---|---|
| <kbd>Esc</kbd> | one level up: it closes a popup or a form first, then goes from a page to the dashboard. It never changes or deletes anything |
| <kbd>Tab</kbd> <kbd>Shift</kbd> <kbd>Tab</kbd> | the next and the previous panel of the page (a tile on the dashboard). Never another section |
| <kbd>←</kbd> <kbd>→</kbd> | the panel to the left or right. From the left-most panel <kbd>←</kbd> does nothing. Pages that need the arrows themselves (Sound, Power, Firewall, Network) keep them, and only <kbd>Esc</kbd> leaves |
| <kbd>↑</kbd> <kbd>↓</kbd> (or <kbd>j</kbd> <kbd>k</kbd>) | move in the list or form that has the focus |
| <kbd>Enter</kbd> | the main thing for the selected row: connect, open, change a value. On the dashboard it opens the tile's section |
| <kbd>m</kbd> | the **actions list** of the selected row (Wi-Fi, Firewall, Backup jobs and snapshots, Trash, Security, Traffic, Updates, Hardware): every action with its letter, deleting ones in red. The letters work without opening it. Displays uses <kbd>m</kbd> for the resolution, so its list opens with <kbd>Enter</kbd> |
| <kbd>:</kbd> | go to: type a few letters of a section (`pow`, `bt`, `wifi`), <kbd>Enter</kbd> goes there. The list shows every section in its group with its word of state (`2 fatal`, `6`, `90%`, `jsh`) |
| <kbd>[</kbd> <kbd>]</kbd> | previous or next section, from anywhere |
| <kbd>!</kbd> | the next section that has something to look at (Logs, SELinux, Security, Backup, Updates, Hardware, Firewall) |
| <kbd>?</kbd> | all the keys of this page, and the ones that mean the same everywhere |
| <kbd>q</kbd>, <kbd>Ctrl</kbd> <kbd>c</kbd> | quit |

A dialog, a text box or a form takes every key until it closes, so <kbd>q</kbd> is a letter there, not quit. The mouse wheel moves the selection.

## The sections

It **wraps the tools the system already has** and adds no daemon, so what it shows and what a script does can never disagree.

| Section | Wraps | What you can do |
|---|---|---|
| Dashboard | `/proc`, `/sys`, and the other sections' tools | processor with a history graph, memory, disks, battery and profile, Wi-Fi, network traffic, and a Devices line: Bluetooth, sound, displays, profile, what Hardware has found (firmware updates, USB devices waiting) and the Trash count. <kbd>Enter</kbd> on a tile opens its section |
| Wi-Fi | `nmcli` (NetworkManager, with iwd underneath) | an **active connection** panel (address, gateway, band and channel, speed, signal history, DNS), the networks in range, and the **saved networks** with auto-connect and priority. <kbd>Enter</kbd> connect, <kbd>r</kbd> rescan, <kbd>d</kbd> disconnect, <kbd>f</kbd> forget, <kbd>h</kbd> hidden network, <kbd>p</kbd> radio; on a saved network <kbd>a</kbd> auto-connect, <kbd>+</kbd> <kbd>-</kbd> priority |
| Bluetooth | `bluetoothctl` (BlueZ) | the adapter, **paired** devices and **nearby** ones. <kbd>Enter</kbd> connect, disconnect or pair, <kbd>s</kbd> scan, <kbd>f</kbd> forget, <kbd>p</kbd> power |
| Network | `nmcli`, `quarkos-dns`, `chrony`, `hostnamectl` | see below |
| Firewall | `nft` (through files) | see below |
| Traffic | `ss`, `resolvectl monitor` (through the collector) | the connections with program, host name, speed and total; by program; what is listening; the DNS questions. See below |
| Security | `/sys`, `systemctl`, `quarkos-audit`, `quarkos-etc-drift`, the MOTD scans | this machine right now (Secure Boot, SELinux, disk, firewall, USB guard, `/etc` against the install, services), the audit, the vulnerability scan (grype) and the secrets scan (betterleaks). <kbd>c</kbd> runs the audit, <kbd>s</kbd> the two scans, <kbd>a</kbd> accepts the changes in `/etc` (asks for your password) |
| SELinux | the journal | every denial, grouped, in plain words, read only. Denials that quarkos' own policy causes on purpose (a sandbox asking for a user namespace, AF_ALG sockets) are marked **expected**, counted separately ("86 denials, 62 expected") and never shown as not reviewed. <kbd>i</kbd> marks another group reviewed, <kbd>t</kbd> changes the range |
| Logs | the journal | warnings and worse from services, the kernel and your session, grouped: the same message is one problem, however often it repeats (the count is the column `n`). A message that repeats 100 times or more is flagged as a **flood**, in red, with how often it came per minute: something is failing in a loop and it hides the rest. The dashboard tile counts different problems, not repeats, and names the worst flood. <kbd>/</kbd> filter, <kbd>v</kbd> severity, <kbd>w</kbd> where from, <kbd>x</kbd> mute a pattern |
| Backup | `restic`, systemd user timers | see below |
| Trash | `trash-it` | the size of your trash and of **root's**, the items with where they came from. <kbd>r</kbd> restore, <kbd>x</kbd> delete one for good, <kbd>e</kbd> empty (each asks), <kbd>a</kbd> your trash or root's. Root's trash starts locked: <kbd>u</kbd> asks for your password (`run0`). See [The trash](/guide/using/trash/) |
| Sound | `wpctl` (WirePlumber) | **Output** and **Input** panels. <kbd>Enter</kbd> use as default, <kbd>←</kbd> <kbd>→</kbd> or <kbd>-</kbd> <kbd>+</kbd> volume, <kbd>m</kbd> mute |
| Displays | `swaymsg`, `brightnessctl`, DDC/CI, `wl-mirror` | the **arrangement drawn to scale**, the screens, and the brightness of the selected one. <kbd>e</kbd> on or off, <kbd>m</kbd> resolution, <kbd>s</kbd> **scale**: a list from 100 % to 300 % (125, 150, 175 and so on) with the room each leaves on the desktop, <kbd>l</kbd> **layout**: extend (right of, left of, above, below another screen), **mirror** one screen on another, or use one screen alone, <kbd>t</kbd> rotate, <kbd>+</kbd> <kbd>-</kbd> brightness, <kbd>f</kbd> forget. Brightness is the backlight on the laptop panel and **DDC/CI** on an external monitor (set over the monitor's cable; a monitor that does not answer says so and keeps its own buttons). A mirror you keep comes back at the next session |
| Power | `powerprofilesctl`, `/sys/class/power_supply`, logind | the profile (`power-saver`, `balanced`, `performance`: the daemon's own names), the battery (charge, draw, health, cycles, the charge limit), and **when to turn things off** (below) |
| Hardware | `/proc`, `lspci`, `lsblk`, `fwupdmgr`, `usbguard` | what the computer is made of, the **firmware** fwupd knows (and the vendor's newer versions), and the **USB devices** USBGuard blocked or allowed. <kbd>u</kbd> install firmware updates, <kbd>c</kbd> refresh the vendors' list, <kbd>a</kbd> allow a USB device always, <kbd>o</kbd> once |
| Updates | `quarkos-os-status`, `bootc`, `mise` | the **quarkos image** (checked daily as root, downloaded and staged by itself, shown here) and the **mise tools** that are behind. <kbd>c</kbd> check, <kbd>u</kbd> download and stage now, <kbd>R</kbd> restart, <kbd>B</kbd> roll back; for the tools <kbd>l</kbd> (`quarkos-mise lock --bump`) and <kbd>i</kbd> (`mise install`) |

### Network

Four panels (<kbd>Tab</kbd> moves between them): the **connections** NetworkManager has (cable and Wi-Fi), a form to **edit** the selected one, **DNS**, **Time**, and the **host name**.

- **IPv4 and IPv6 of a connection:** automatic (DHCP) or manual (address with its prefix, gateway), IPv6 automatic or off. <kbd>A</kbd> checks the numbers (the gateway must be inside the network), applies them,
  and then asks you to **keep** them: <kbd>y</kbd> keeps, <kbd>n</kbd> or no answer for 15 seconds puts the old settings back, so a wrong address never strands you. A connection that is not in use is only saved.
  No administrator is needed for this.
- **DNS:** the mode of `quarkos-dns` (strict, opportunistic, off) and the servers (the image's Cloudflare-then-Quad9 servers, Cloudflare, Quad9: the installer's presets). Changes are staged and applied with <kbd>A</kbd> through `run0`.
- **Time:** the NTS servers of `/etc/chrony.conf` (<kbd>d</kbd> restores the image's three), NTS or plain NTP, and the time zone. Whether the clock is synchronised comes from `timedatectl`.
- **Host:** the name, checked as an RFC 1123 label, applied with `hostnamectl`.

### Firewall

The base rules of the image (`/etc/nftables/quarkos.nft`) are shown **in words** next to the rules you add, with the policy: incoming blocked unless allowed, outgoing never filtered. <kbd>a</kbd> opens a form:
a name, tcp, udp or both, a port or a range, and where from (the local network, anywhere, or one address or network), with the nftables lines it will make shown live and a warning for "anywhere".

- Every rule is **one file** in `/etc/nftables/user.d/`, which the input chain includes; a comment on the first line holds what you chose. <kbd>Space</kbd> pauses a rule (its lines are commented out, the file stays),
  <kbd>d</kbd> removes it, <kbd>e</kbd> changes it. Files that were not made here are listed and left alone.
- Each change shows the file and the lines, then runs through `run0` **after `nft -c` accepted the whole configuration**; if nft refuses, the file is put back and nothing is loaded. Loading replaces only the `quarkos` table.
- The **Listening** panel lists the programs waiting for connections from the network and whether the firewall lets anyone in.
- Not built yet: temporary rules and the "blocked in the last hour" list (it needs a rate-limited log rule at the end of the base rules).

### Traffic

Four views (<kbd>1</kbd> to <kbd>4</kbd>): **Connections** (direction, program, protocol, addresses, a host name when a DNS answer gave one, speed down and up, total), **Applications** (the same added up per program),
**Listening** (what waits for connections, and whether it is reachable from the network) and **DNS** (every question systemd-resolved was asked and what came back). <kbd>/</kbd> filters with one syntax for all views:
words match any column, `a|b` is "either", `!x` is "not", `app:brave`, `host:`, `port:443`, `proto:udp`, `dir:in`, `state:` and `rate>100K` or `total>1G`. <kbd>S</kbd> sorts, <kbd>Space</kbd> pauses.

- **Without the collector** it runs `ss` as you: your own programs' connections have names and byte counters, root-owned programs show "-".
- **With the collector** (<kbd>s</kbd> starts `quarkos-traffic.service`, <kbd>E</kbd> makes it start at boot; both ask through `run0`) a root service writes every program's connections every 2 seconds and the DNS questions to `/run/quarkos-traffic/`
  (memory, readable by every local user, gone after a restart). It runs with only the capabilities it needs and the unit is sandboxed. **It is off by default.**
- **It is not eBPF.** Nothing is captured from the wire: the numbers are the kernel's own per-connection counters, so UDP has no speed, and a connection shorter than 2 seconds can be missed. DNS questions have **no program name**
  (resolved does not tell who asked). An eBPF collector would fix both and is a larger piece of work: it needs a compiler in the build and its own SELinux domain.
- Host names come only from DNS answers the machine has already seen: nothing is looked up to fill the column, so viewing traffic sends nothing anywhere.

### Backup

restic to an S3 bucket, nothing else (AWS, or any S3-compatible service). A **job** is the folders to back up, what to leave out, the endpoint, bucket and prefix, a daily time, "only on mains power", and how many daily, weekly and monthly snapshots to keep.
Three panels: the jobs, a form for the selected one, and its snapshots (the list the last backup made).

- **Saving** a job writes `~/.config/quarkos/backup/jobs.json`, and, after the administrator popup, a **system timer** and **system service** (`quarkos-backup-<job>.timer` and `.service` in `/etc/systemd/system`, daily, `Persistent=true`, a random delay up to 10 minutes). The service runs as **you** and its command is `quarkos-control backup run <job>`.
  <kbd>R</kbd> starts the same service and shows its log. A paused job has its timer disabled (<kbd>Space</kbd>). The backup runs also when nobody is logged in.
- **What a run does:** creates the repository if the bucket has none, `restic backup` (tag `quarkos-control`, one file system), then `restic forget` with your retention, and `--prune` on Sundays, then keeps the list of snapshots for this screen. Check (<kbd>c</kbd>), prune (<kbd>p</kbd>) and the refresh of the list (<kbd>S</kbd>) start the same kind of service.
- **The keys are encrypted, not hidden in a file.** The access key, the secret key and the repository password (the encryption key of the backup) are typed once, and then encrypted with `systemd-creds` and this machine's own key (also sealed to the TPM where there is a TPM 2.0) into `/var/lib/quarkos/backup/<job>.cred`, readable by root only. Nothing is written in plain text: while you save, the keys pass through one file of
  your runtime folder (memory, mode 0600) that the administrator step removes at once. The service has `LoadCredentialEncrypted=`, so systemd decrypts the file **for that service alone**, in memory, and `backup run` hands the values to restic in its environment, never on a command line. A program of your own account cannot read or decrypt the file;
  a copy of your home folder holds no key. The price: the interface cannot read the keys back, so changing one means typing all three again.
- **The recovery card.** Right after the keys are encrypted a card shows the repository, the keys and the **repository password** once, with the command that restores on any machine that has restic. **Put it in your password manager now.** The encrypted file is useless on another machine, and without the
  repository password nobody can open the backups. A new job may leave the password empty: a strong one (40 characters) is made and shown on the card.
- **A job from an earlier version** has its keys in a plain 0600 file; the list says "keys in a plain file" and <kbd>m</kbd> moves them into the encrypted store, installs the system timer in the place of the old user timer, removes the plain file and shows the card.
- **Restore** (<kbd>R</kbd> on a snapshot) restores into a **new** folder `~/Restored/<id>`, never over your files; <kbd>Enter</kbd> lists the files of a snapshot; <kbd>d</kbd> deletes one snapshot and frees its space, after asking. Restore, listing, check and prune start a service with the keys, so each asks for your administrator password.
- After `bootc rollback` the older deployment's `/etc` has no backup units, but the job (your home) and the encrypted keys (`/var`) are still there: <kbd>Space</kbd> writes the units again.

### Power: when to turn things off

A table with one value for the battery and one for mains power: dim the screen after, lock the screen after, turn the display off after, suspend after (all with "never"), what closing the lid does, what it does with a monitor
connected, and what the power button does. <kbd>↑</kbd> <kbd>↓</kbd> pick a row, <kbd>←</kbd> <kbd>→</kbd> pick the column, <kbd>Enter</kbd> changes the value.

- **Dimming saves the most.** On the battery the screen goes down to 30 % brightness after 30 seconds without a key or a touch, and comes back at the first one; on mains power it never dims. The panel at full
  brightness is the largest single use of power in a laptop (about 6 W of 14 W on a ThinkPad X220, measured). Dimming does not lock the screen and does not touch a brightness you set by hand while you work.
- **Dim, lock, display and suspend timeouts are yours.** They are written to `~/.config/quarkos/idle.conf` at once, and `quarkos-idle` (the session's `swayidle`) starts again with the new times within five seconds.
  It also switches by itself when you plug in or unplug the charger. Without the file: dim after 30 seconds on the battery, lock after 5 minutes, display off after 10, never suspend.
- **Lid, power button and charge limit are system settings.** Changing them only marks them `*`; <kbd>A</kbd> opens a popup that names every file it will write and what goes in, and only <kbd>Enter</kbd> there
  asks for your password (through `run0`, once for all changes). The files: `/etc/systemd/logind.conf.d/50-quarkos-power.conf` (then logind gets a hangup, nothing restarts), and for the charge limit
  `/etc/tmpfiles.d/50-quarkos-battery.conf` (so it holds after a restart) plus the same value written to the battery now. The limit is only offered on laptops whose firmware has the threshold (ThinkPads do).
- In a virtual machine the display is never switched off, as before. Without a battery only the mains column is shown.

## Things worth knowing

- **Pairing** a Bluetooth device runs an interactive session with an agent, so "do these codes match?" and PIN requests become dialogs (<kbd>y</kbd> or <kbd>n</kbd>, or type the PIN).
- **A screen change reverts by itself.** After you apply a resolution, scale, rotation or position it asks you to keep it: <kbd>y</kbd> keeps it, <kbd>n</kbd> reverts at once, and it reverts on its own after 10 seconds.
- **Hidden networks** are supported (<kbd>h</kbd>). Enterprise Wi-Fi is refused with a hint to use `nmtui`.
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
| The screen layout per monitor (by make, model and serial), and the power profile | `~/.local/state/quarkos/control/state.json` |

`quarkos-control apply` puts back the power profile and sound devices it remembers; sway runs it a few seconds after login. `quarkos-control dump <area>` prints what the backend parsed as JSON, for debugging.

## Tests

`mise run control-test` runs gofmt, vet and the unit tests (parsers, the files it renders, state, key handling, what every section draws at every window size, the palette, the sidebar click).
`mise run control-walk` drives the whole interface in a private tmux server against fake `nmcli`, `bluetoothctl`, `swaymsg`, `powerprofilesctl`, `wpctl` and `run0` programs.
Real Wi-Fi association, real Bluetooth pairing, a real battery and the real `run0` prompt have **not** been tried on hardware yet.
