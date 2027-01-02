---
title: "Addons: software outside the image"
description: "VPN clients, password managers and extra fonts are installed on the machine with quarkos addons: where each one comes from, how it is checked, the Brave extension, updates, and how to add your own."
---

Some software must not wait for an image build and must not be baked into the image: a **VPN client** that a service refuses when it is a version behind, and a **password manager** (the app or its command line) that receives security updates often and holds your credentials.
`quarkos addons` installs them on the machine, from small **addons** that say where the software comes from and how the download is checked. Eight add-ons ship with the image: **NetBird**, **Twingate** and **Tailscale** (VPN clients), the [**1Password app**](#the-1password-app), the **1Password CLI** (`op`), the **Bitwarden CLI** (`bw`) and the **Proton Pass CLI** (`pass-cli`), and [**Extra fonts**](#extra-fonts). The installer offers them at the end of the installation ([Install](/start/install/#optional-software)); this page covers everything after that.

## What belongs here, and what does not

An add-on is for **software that only some people need and that is highly sensitive**: a VPN client or a password manager. Nobody uses the same ones, so none of them is in the image, and **you choose** which to install (and can add your own add-on, see below). The one exception is [**Extra fonts**](#extra-fonts): not sensitive, but only needed by those who read other scripts.
Such a program comes **straight from the developer** and is checked the way the developer allows (a signature, a checksum). It does not come through mise: for several of these tools mise's registry points to a plugin written by a third party, and a plugin of that kind sits between you and the developer.
Everything else is one of two kinds: the **command-line tools** that every machine gets are in the image, from Fedora's packages or from their developers at build time ([Command-line tools](/build/tools/)), and the **developer tools** you install yourself come from mise, pinned and with a waiting period ([mise tools and provenance](/security/developer-tools/)).

## Everyday use

You never type `run0`. A verb that changes the system (install, update, remove, login and the others below) says so in one line, asks for the administrator password once and goes on; a typo in the arguments is refused before it asks. Looking never asks: `list`, `info`, `status`, `verify` and `update --check`. What an add-on stores under `/var/lib/quarkos/addons` is readable by everyone (the tool sets its own umask, because the one of a `run0` session is 027): the bar reads the state of your VPN client from there, and you run its command from there.

```bash
quarkos addons list                       # the addons, which are installed, how each is checked
quarkos addons info netbird               # what it is, where it comes from, how it is checked
quarkos addons install bitwarden-cli      # download, check, install (a service is started too)
quarkos addons login netbird              # the login of a VPN client, with its link
quarkos addons connect netbird            # turn a VPN client on (disconnect turns it off)
quarkos addons boot netbird on            # start it at boot (a new install does not; off goes back)
quarkos addons verify                     # are the installed files still the ones that were installed?
quarkos addons status                     # what is installed, in words (and what the VPN services are doing)
quarkos addons update                     # the newest release of everything installed
quarkos addons remove NAME                # remove (--purge also removes a service's settings and state)
```

`quarkos addons --help` lists every verb. `sync` is not for you to run: a service runs it before the others to put the settings and the commands of what is installed back in place after an image update, and it starts nothing.

`install NAME --version V` takes a release other than the newest (the Proton Pass CLI is the exception: only its newest release can be installed, see below). A failed download or a failed check changes nothing, and a failed first install leaves nothing behind.

### `list`

One record per add-on: a glyph, the name, the state, the version and how the download was checked (for the installed ones), and the description. When the records do not all fit on one line (a narrow window, 64 columns) the description is the muted second line of each record, so nothing wraps in the middle of a word; from about 100 columns up it is one row per add-on. A newer release shows as a `!` and `update 0.86.0` in the state.

```text
quarkos addons                               2 of 8 installed

 · 1password        not installed
   1Password · Brave extension
 ✓ 1password-cli    installed      2.44.0  signed
   1Password CLI · Brave extension on
 · bitwarden-cli    not installed
   Bitwarden CLI · Brave extension
 · extra-fonts      not installed
   Extra fonts
 ✓ netbird          installed      0.85.2  checksum
   NetBird, VPN client
 · proton-pass-cli  not installed
   Proton Pass CLI · Brave extension
 · tailscale        not installed
   Tailscale, VPN client
 · twingate         not installed
   Twingate, VPN client

next
  quarkos addons info NAME    what it is, where it comes from
  quarkos addons install NAME    download, check, install
```

### `info NAME`

What the add-on is, where the software comes from, how the download is checked, and, when it is installed, the version, how this install was checked, whether the daily timer updates it, the files and settings, the Brave extension and the add-on's file. It ends with the next step. It works for an add-on that is not installed, so you can read how it is checked before you install it.

### `status`

One line per installed add-on, in the words of the bar's tooltip, and the command that fixes what needs one. `status --json`, `--bar` and `--waybar N` are the machine forms that the bar and `quarkos control` read.

```text
quarkos addons                                    2 installed

✓ 1password-cli installed, a command · 2.44.0
! netbird       needs a login · 0.85.2

next
  quarkos addons login netbird    log in again
```

### `install NAME`

Prints what was done, then what comes next:

```text
quarkos addons                                    install netbird

✓ downloaded    netbird 0.85.2
✓ checked       SHA-256 from the release's checksum file (same GitHub
                release; no signature published)
✓ installed     service netbird.service started

next
  quarkos addons login netbird    opens the login link
  The shield in the top bar is there now: grey until you are logged
  in, green when connected.
```

A download that is only protected by the repository's unsigned index (the level `index`) shows its `checked` line as a `!`.

### Logging in

The commands (`1password`, `op-ssh-sign`, `op`, `bw`, `pass-cli`, `netbird`, `tailscale`, `twingate`) are on your `PATH` (`/var/lib/quarkos/addons/bin`, added by `/etc/profile.d/quarkos-addons.sh`). The `next` block after installing is the login:

| Add-on | Next step |
|---|---|
| `netbird` | `quarkos addons login netbird` (it prints the login link) |
| `tailscale` | `quarkos addons login tailscale` (it prints the login link) |
| `twingate` | `quarkos addons login twingate` (the service is not started until the account is set up) |
| `1password` | `1password` opens the app; see [The 1Password app](#the-1password-app) |
| `1password-cli` | `op account add`, or a service account token in `OP_SERVICE_ACCOUNT_TOKEN` |
| `bitwarden-cli` | `bw login`, then `export BW_SESSION="$(bw unlock --raw)"` |
| `proton-pass-cli` | `pass-cli login` |

**`login NAME`** is for the VPN clients. The vendor's login (`netbird up`, `tailscale up`, `twingate setup`, the `login` entry of the add-on's `[commands]`) has to talk to the client's service, which only root can reach, so `quarkos addons login` runs it as root, with the program of the add-on, and keeps your terminal: the login link and its questions appear as they do for the vendor's own command. It ends with `quarkos addons status` as the next step. A password manager logs in as **you**, because it keeps your session in your own folder: `login` refuses it and names the vendor command to run.

**Starting at boot.** An installed VPN client does **not** start with the computer: you turn it on with `connect` (or <kbd>Enter</kbd> in the VPN section of `quarkos-control`) when you want it. `quarkos addons boot NAME on` makes it start at boot, and `off` goes back. A client you installed before this was the default keeps the choice it had. `twingate setup` asks the same question, and `quarkos addons login twingate` applies your answer.

**Twingate** signs you in through a small program of its own that runs in your session. It starts with every graphical session (`quarkos addons login twingate` starts it too, so nothing else is needed after an install), and a notification with the sign-in link appears when Twingate needs one: click it. `twingate-notifier console` prints the link in the terminal instead.

**Twingate and DNS.** On its own, Twingate answers every name lookup while it is connected, and passes public names on in plain DNS, so the network you are on can read them. quarkos narrows it to your resources (`quarkos-twingate-dns.service`, a unit of the Twingate add-on, started with `twingate.service`): it reads `twingate resources --all` and gives Twingate only those names and aliases, so every other name uses the system's DNS over TLS. A wildcard such as `db*.example.com` gives Twingate all of `example.com`. When the list holds something it cannot read, such as `*` alone, Twingate keeps every name. If your Twingate admin relies on its Secure DNS or DNS filtering, turn this off: `run0 systemctl mask --now quarkos-twingate-dns.service`, then restart Twingate.

**Twingate and the firewall.** A Twingate admin can require a firewall on the device. The client only knows firewalld, ufw and iptables, so it cannot see quarkos's nftables rules by itself. Inside `twingate.service`, and nowhere else, `firewall-cmd --state` is a quarkos script that answers from the loaded rules: `running` when the `inet quarkos` input chain drops by default and no rule in it accepts everything, `not running` otherwise. The client's own log calls this firewalld.

**Tailscale and its own updates.** Tailscale can replace its own programs, and its admin console can switch that on for your machine. That would go around the add-on: the version quarkos records, the way back to the previous one and your choice about automatic updates. So the add-on forbids it in `/etc/tailscale/syspolicy.json`, which it writes when the file is missing; `quarkos addons update tailscale` is the way. Do not run `tailscale update` by hand: that command does not read the file.

**Tailscale and its logs.** Tailscale's service sends its own logs to Tailscale. To stop that, add the line `TS_NO_LOGS_NO_SUPPORT=true` to `/etc/default/tailscaled` and restart `tailscaled.service`. Tailscale then gives no support for the machine.

## Extra fonts

The image has fonts for Latin, Greek and Cyrillic text and for emoji. A page or a document in another script shows empty boxes until you add them:

```bash
quarkos addons install extra-fonts
```

It downloads about 17 MB and uses about 37 MB. Then **restart the programs that are open** (Brave too). It adds [Noto](https://fonts.google.com/noto), one sans family for each of:

- Chinese (simplified and traditional), Japanese and Korean
- Arabic (also Persian and Urdu), Hebrew
- Thai, Lao, Khmer, Myanmar
- Devanagari (Hindi, Marathi, Nepali), Bengali, Gurmukhi, Gujarati, Oriya, Tamil, Telugu, Kannada, Malayalam, Sinhala
- Armenian, Georgian, Ethiopic, Tibetan (serif: there is no sans)
- mathematics and other symbols

No serif or monospace faces for these scripts, to keep it small. The fonts are in `/var/lib/quarkos/addons/extra-fonts`, so they survive image updates and rollbacks, and `quarkos addons remove extra-fonts` takes them away. They come from **Fedora's own packages** (the release the image is built on). Fedora signs each package but not its repository index, so the add-on names all 24 packages with their **SHA-256** and each package's **signature** is checked against Fedora's key too. The set changes only with a new image, after which `quarkos addons update` installs it.

## Where each one comes from, and what is checked

Every add-on is shown by `quarkos addons list` with one of three levels, and every install records which one applied:

| Level | Meaning |
|---|---|
| **signed** | the vendor's GPG signature on the repository index **and** on the package, against a key whose **fingerprint is written in the add-on**. The key is downloaded (or shipped with the add-on), refused unless it has that fingerprint, and only then used. For `extra-fonts`, which names its packages, the add-on's SHA-256 of each stands in for the signed index |
| **checksum** | a SHA-256 that the vendor (or GitHub) publishes for the release, and no signature |
| **index** | a hash chain from the repository's index, which is itself unsigned: the trust rests on HTTPS to the vendor |

| Add-on | Source | Level | What stops a tampered download |
|---|---|---|---|
| `1password-cli` | 1Password's own RPM repository (`downloads.1password.com/linux/rpm`) | **signed** | the signature of `repomd.xml`, the hash chain to the package, and the package signature, all against the fingerprint `3FEF9748469ADBE15DA7CA80AC2D62742012EA22`, which 1Password publishes for its Linux packages. Any step failing installs nothing. Only `op` is taken from the package |
| `1password` | the same repository as `1password-cli` | **signed** | the same checks against the same fingerprint |
| `tailscale` | Tailscale's own RPM repository (`pkgs.tailscale.com/stable/fedora`), not Fedora's package, which is several releases behind | **signed** | the same three steps, against the fingerprint `2596A99EAAB33821893C0A79458CA832957F5868` ("Tailscale Inc. (Package repository signing key)"), the key in the vendor's `tailscale.repo` |
| `extra-fonts` | Fedora's release repository (`dl.fedoraproject.org`) | **signed** | the SHA-256 of each package as the add-on writes it, and each package's signature against the fingerprint `4F50A6114CD5C6976A7F1179655A4B02F577861E` of Fedora 45's signing key, which is shipped next to the add-on |
| `netbird` | the release of `github.com/netbirdio/netbird` | **checksum** | the SHA-256 of the tarball against the checksum list of the same release; NetBird publishes no signature |
| `bitwarden-cli` | the release assets of `github.com/bitwarden/clients` (tags `cli-v...`) | **checksum** | the SHA-256 that GitHub records next to the release file (the value Bitwarden's own FAQ tells you to compare) must match the download, and Bitwarden's own download link must lead to the same release. **Bitwarden publishes no signature, no separate checksum file and no build attestation for the binary**, so this catches a corrupted or swapped download but does not prove who built the file |
| `proton-pass-cli` | Proton's own download site: the manifest `proton.me/download/pass-cli/versions.json` names the newest version, the download and its SHA-256 | **checksum** | the download must match the hash in the manifest, which is taken over HTTPS from `proton.me`. **There is no signature, no separate checksum file and no build attestation, and the hash comes from the same site as the program**: this catches a corrupted or swapped download, not a compromised site. Only the newest release has a hash in the manifest, so only the newest release can be installed |
| `twingate` | Twingate's RPM repository (`packages.twingate.com/rpm`) | **index** | the SHA-256 chain from the repository index to the package; the repository is unsigned. This is the weakest check of them |

Choose the stricter source yourself if you want one: the add-on is a plain text file, see [Adding or changing an add-on](#adding-or-changing-a-addon).

### What else is checked on the way in

A hash says the download is what the vendor published; it does not say the version number or the archive are harmless, and this program runs as root, so it checks both:

- **The version** is a plain version number (letters, digits, `.`, `_`, `+`, `~`, `-`, at most 64 characters, starting with a letter or digit), whether it comes from the vendor's manifest, from GitHub, from a repository index or from `--version`. Anything else (`../../etc`, a space, a control character) is refused before anything is downloaded or made. An add-on name is checked the same way before it becomes a folder.
- **The archive** is unpacked with Python's `data` filter: no file outside the folder, no device file, no setuid bit. A link that points outside the folder (`bin/netbird -> /etc/shadow`) is left out, and the add-on then says the package does not contain that file. An rpm's absolute links are dropped for the same reason.
- **The download** is https only, also through a redirect (a redirect to plain http is refused), and no more than 300 MB are read. A page that is not there (404) is asked once; only a busy or broken server (429, 408, 5xx) or a network error is asked again, three times.
- **The libraries** a program needs are listed with the loader's `--list`, which does not run the program (`ldd` does on some systems).

### After the install: `quarkos addons verify`

Every install stores a SHA-256 of each installed file next to it. `verify` compares the files on disk with them and says `all N file(s) are as installed` or names what is `CHANGED` or missing, with a non-zero exit status. It also prints how the install was checked. It catches corruption and any change made without root; whoever has root can change the record as well, which no file on the same machine can prevent.
The programs live in `/var/lib/quarkos/addons/<name>/versions/<version>`, owned by root: your own user cannot write there. `quarkos check audit` runs `verify` too.

## The 1Password app

`quarkos addons install 1password` installs the desktop app, for its SSH agent: your private keys stay in 1Password, and `ssh` and `git` ask the app to sign. It takes about 550 MB.

- **Start it** with `1password` in a terminal. There is no launcher and no tray. To start it at login, put `spawn-at-startup "/var/lib/quarkos/addons/bin/1password"` in `~/.config/niri/local.kdl`. It runs on Wayland by itself.
- **Sign in** by entering your account details. A link from the website cannot open the app. Unlocking is with your account password.
- **SSH agent:** turn it on under Settings, Developer. The app then serves it at `~/.1password/agent.sock`, while it runs. In `~/.ssh/config`, under `Host *`, add `IdentityAgent ~/.1password/agent.sock`; for programs that only read the environment, set `SSH_AUTH_SOCK` to that path.
- **Signing git commits:** with `gpg.format` set to `ssh`, set `gpg.ssh.program` to `op-ssh-sign`.

Not set up, because they need a setgid group and the image has no setgid file: the connection between the app and the Brave extension (sign in to the extension by itself), and the app's connection to the `op` command line.

**Sandbox.** The app is built like a browser and needs a user namespace for its sandbox, which your other programs [may not create](/security/selinux/). The add-on asks for that for its one program (`sandbox`), and `quarkos addons` labels it for the SELinux domain of [such apps](#apps-that-need-a-user-namespace). Brave cannot connect to the app or its agent socket. A program of yours that runs that binary with arguments of its own can get a user namespace through it, as with Brave.

## Apps that need a user namespace

Some desktop apps protect their own parts with a user namespace, which your other programs [may not create](/security/selinux/). An add-on names that one program with `sandbox`, and `quarkos addons` gives the file an SELinux label of the image, so a new app needs no new image.

- Only `quarkos-addons-label.service` can set the label, in an SELinux domain that only systemd can start. Nothing else can create a file with it or relabel one to it: not a program of yours, not a container, not root by hand.
- The app starts with a clean loader: no library of yours is preloaded into it. `quarkos addons` points its programs at their own folder with `patchelf`, since the loader then ignores "next to me".
- It runs no other program inside its domain: what it starts is an ordinary program again.
- Brave cannot connect to it.

A 1Password that an older release installed is not prepared for this domain and does not start: run `quarkos addons remove 1password` and then `quarkos addons install 1password` once (your settings stay). The same applies after going back to such a release.

## The Brave extension of a password manager

The password manager add-ons also know the **official extension in Brave**: 1Password (the app and the CLI name the same one, `aeblfdkhhhdcdjpifhhbdiojplfjncoa`), Bitwarden (`nngceckbapebfimnlniiiahkandclblb`) and Proton Pass (`ghmbeldphafepmbegfdlkpapadhbakde`), from the Chrome Web Store. The VPN clients have none. The image itself force-installs no password manager extension, so this is a choice of yours, and **it does not depend on the command line program**: you can have either one or both.

- `quarkos addons extension bitwarden-cli on` turns the extension on by itself, without installing the program; `off` removes it. `list` shows `Brave extension` in the description of an add-on that has one, and `Brave extension on` for one that is switched on.
- `quarkos addons install bitwarden-cli` asks at a terminal: *Install the official Bitwarden extension in Brave?* The default is **no**.
- `--extension` and `--no-extension` of `install` decide without asking. With no terminal (a script) and no flag, the answer is no. An extension that is already on is not asked about and stays on.

The extension is a Brave **managed policy**, the same mechanism as the [other policies of the browser](/security/browser/): one file for all the extensions you chose, `/etc/brave/policies/managed/50-quarkos-extensions.json`, with an `ExtensionInstallForcelist`. It is written by root from the list of your choices (`/var/lib/quarkos/addons/extensions.json`) whenever you switch an extension on or off, install or remove an add-on; with no extension chosen, the policy file does not exist. Brave installs the extension within seconds, and **an extension installed by policy cannot be removed from inside Brave**: `quarkos addons extension NAME off` removes it; `remove NAME` removes the program and leaves the extension. `brave://policy` shows whether Brave took the policy.

## Updates

These tools change often, so the update path is short:

- `quarkos-addons-update.timer` first fetches the newest [add-ons package](#the-add-ons-package) when the system has one, then looks for new releases 5 minutes after boot and then daily, and records what it finds. It **only looks**, unless you switched automatic updating on for an add-on.
- A newer release shows in three places: `quarkos addons list` (a `!` and the version in the state), `quarkos addons status`, the status box (`addons  2 installed  ! 1 update(s)  quarkos addons update`, see [Updates](/use/updates/)) and **one notification** per list of updates ("Software update available").
- `quarkos addons update` fetches the newest add-ons package first, then installs the newest release of everything installed, with the same checks as the first install. `quarkos addons update netbird` does one. `quarkos addons update --check` only looks, says which are behind and asks for no password; it fetches nothing, and neither does `list`.
- `quarkos addons auto NAME on` lets the daily timer install new releases of that one by itself. The default is **off**.
- **Only the version in use stays on disk**, because an old release may have a known hole. There is no command to go back. When an update's service does not start, though it was running before, the update is undone at once: the version and the add-on from before are in use again, and the daily timer does not try that release again by itself. A service that is off stays off through an update. A service that had failed already before the update keeps the new release, which may be the one that fixes it.
- A failed download or check changes nothing; it is recorded and shown in the list and in the bar's tooltip.
- Settings and state live outside the version folders, so an update keeps your logins.

The 7-day waiting rule that mise applies to developer tools does **not** apply here, on purpose: a password manager command line or a VPN client has to be current.

## The add-ons package

The add-ons can come from a signed package instead of the image, so one can be added, changed or removed without a new system release. A system uses the package only when it has the public key `/etc/pki/containers/quarkos-addons-cosign.pub`. **Without that key nothing described here happens**: no download, no folders, the add-ons of the image as ever.

- The package is one OCI image with a folder per add-on, as described below, and an `index.toml` with `format` and `serial`. `skopeo` fetches it and checks its cosign signature against the public key before it takes a byte; the policy for that is written for the one call, so nothing in `/etc/containers` can weaken it. Only plain files with those names are read, with size limits; a link, another path or a file that does not parse refuses the whole package.
- The newest one is stored under `/var/lib/quarkos/addons/.package`. A package with a lower `serial` than one seen before is refused, and so is another package with the same serial. A package in a `format` this system does not know is kept out, and the add-ons you have stay (update quarkos to read it).
- **Order of the add-ons:** yours in `/etc/quarkos/addons.d`, then the fetched package, then the image's. With a package on the machine the image's own add-ons are used only for an add-on the package does not have.
- A failed fetch (no network, a bad signature, an older serial) changes nothing. `quarkos addons list` says that the last fetch failed.
- **What runs as root waits for you.** What you installed keeps the copy of its add-on that you last said yes to (`/var/lib/quarkos/addons/.approved`). When a new package changes that add-on in a way that changes what runs, as root or as you (where the software comes from, files, commands, the service, the Brave extension), the daily timer keeps the old add-on, still installs new releases of the software with it if you switched automatic updating on, and says so; `list` shows `addon changed`. `quarkos addons update NAME` takes the new add-on. Only a new `title`, `short` or `after_install` needs no yes, and neither does a new list of packages in a set of fonts.
- An add-on the package no longer has leaves its software installed and not updated, with a notice; `quarkos addons remove` takes it away.
- The installer still offers only the add-ons of the image.

### Publishing it

The add-ons are files of this repository (`system_files/usr/share/quarkos/addons`), and the workflow `addons-publish` turns those of `main` into the package: `ghcr.io/htcosta/quarkos-addons`, signed with cosign 2.5.3. A person starts it, and it waits for the approval of the environment that holds the key. The serial is the number of commits of `main`. The same commit gives the same image, and `ci/addons-package.py` refuses to build what a machine would not take. After signing, the workflow fetches the package as a machine does, with the public key of the repository.

It does nothing until this is set up, once, by the owner of the repository:

1. Make a key pair of its own with cosign 2.5.3: `cosign generate-key-pair` (with a password). Keep `cosign.key` out of the repository, with a copy that you can get back to.
2. In the repository settings, make the environment `addons`, limit it to the branch `main` and give it a required reviewer. **Do this before the next step**: GitHub makes an environment with no protection when a workflow first names one.
3. Add the secrets `COSIGN_ADDONS_PRIVATE_KEY` (the whole of `cosign.key`) and `COSIGN_ADDONS_PASSWORD` to that environment, not to the repository.
4. Commit `cosign.pub` as `system_files/etc/pki/containers/quarkos-addons-cosign.pub`. From the next image on, machines use the package.
5. After the first run, make the package `quarkos-addons` public on GitHub: machines fetch it without an account.

## The bar (VPN clients)

The VPN clients (the add-ons with a `[status]`) share one button in the bar: a shield and the number of clients that are connected, in the colour of the state. With none installed, nothing shows. Hover for each client by name and its state; a click opens the VPN section of [`quarkos-control`](/use/control/), where you connect, disconnect and update each client. `quarkos addons status` says the same in words, one line per installed add-on: `✓` connected, `!` needs a login or is connecting, `✗` the service is not running, `·` not connected, with the command that fixes it in the `next` block.

| State of the button | Shield | Count | Colour |
|---|---|---|---|
| every installed client is connected | checked | the number of clients | the accent colour |
| some are connected | half | connected of installed, such as `1/2` | the normal text colour |
| none is connected | crossed, outline | `0/2` | muted |
| one needs attention: log in again, session expired, or (Tailscale) waiting for the admin to approve the machine | warning sign | connected of installed | yellow |
| a service is not running: `run0 systemctl status <name>.service` shows why | crossed | connected of installed | red |

The button keeps the background of the other buttons in every state; the shield and the count carry the colour. When a newer release of a client is available the tooltip says so. Commands without a service (`op`, `bw`, `pass-cli`) are not counted.

**The open lock.** An open lock after the count means a connected client takes **every** name lookup, so the encrypted DNS of the system is not used while it is connected. Nothing is blocked. The tooltip names the client, and `quarkos addons status` and the VPN section of `quarkos-control` mark it too. Whether a client does this is set by the administrator of the VPN ([Network, DNS and time](/security/network/#vpn-clients-and-dns)).

## Where things live

| What | Where |
|---|---|
| Programs and versions | `/var/lib/quarkos/addons/<name>/versions/<version>`, with `current` pointing at the running one, and `manifest.sha256` (the hashes `verify` uses) |
| Commands | links in `/var/lib/quarkos/addons/bin`, which is on your `PATH` |
| Unit files (services) | stored in `/var/lib/quarkos/addons/<name>/unit` (and `units` for more units of the add-on, `user-units` for your session, and `current/support` for its scripts); a systemd generator (`/usr/lib/systemd/system-generators/quarkos-addons-generator`) turns them into units at every boot and every `daemon-reload` |
| Add-ons | `/usr/share/quarkos/addons` (the image's), the fetched package in `/var/lib/quarkos/addons/.package/current` and `/etc/quarkos/addons.d` (yours; the same name replaces the others), and the copies you approved in `/var/lib/quarkos/addons/.approved` |
| The Brave extension policy | `/etc/brave/policies/managed/50-quarkos-extensions.json`, written from your choices in `/var/lib/quarkos/addons/extensions.json` |
| Settings of the software itself | its usual places: `~/.config/op`, `~/.config/Bitwarden CLI`, `/etc/twingate`, `/var/lib/netbird`, `/var/lib/tailscale` |

`/etc` belongs to one image deployment: after `bootc rollback` you get the older deployment's `/etc`. So nothing about the units is kept in `/etc`: the generator builds them from `/var`, which survives image updates and rollbacks. A service also puts back its default settings in `/etc` before every start (`quarkos addons sync`), if a rollback took them away; it never overwrites a file that is there.
`/var/lib/quarkos/addons` carries the SELinux label of programs (`bin_t`), so the root services can run from it (the `fonts/` folder of an add-on is labelled `fonts_t`, like `/usr/share/fonts`, and `/etc/fonts/local.conf` names `.fonts/`, which links to them). They never run from your home folder, which your own user could write.

Add-ons were first called recipes. What was installed then is moved over at the first boot after the update: the data to `/var/lib/quarkos/addons` and your own files from `/etc/quarkos/recipes.d` to `addons.d`. A link stays at `/var/lib/quarkos/recipes`, so an older image that you go back to still finds it. `quarkos recipes` itself is gone.

`remove NAME` stops the service and removes the program and its record, and keeps the software's own settings and state; `--purge` removes those too (for example `/var/lib/netbird` and `/etc/netbird`). A Brave extension you turned on stays: `quarkos addons extension NAME off` removes it.

The Twingate daemon needs a few libraries (libnl3, json-c, cryptsetup-libs, dbus-libs and libstdc++), which the image keeps for it. The add-on refuses to install if one of them is missing.

## Adding or changing an add-on

An add-on is a folder: `addon.toml` says what it is, and what it brings to the machine are files next to it. Copy a folder from `/usr/share/quarkos/addons` to `/etc/quarkos/addons.d/<name>` (as root) and change it. One file, `addons.d/<name>.toml`, works too when the add-on needs nothing but `addon.toml`. **An add-on with the same name as one of the image's or of the package replaces it**, so this is also how you pin a different source for a shipped one. A file that does not parse is ignored with a message.

At the top:

| Key | Meaning |
|---|---|
| `name` | lower case letters, digits and `-`, at most 31 characters; the name of the folder (or of the file without `.toml`) when left out |
| `title` | the name shown in lists and the bar's tooltip |
| `short` | two letters that name the client where a short name is needed (`quarkos addons status --waybar N`), for an add-on with a `[status]` |
| `after_install` | the next step printed after the install: a command, and after three spaces its reason in parentheses. A VPN client names `quarkos addons login NAME`; a password manager names the vendor's own command, which you run as yourself |
| `purge` | absolute paths that `remove --purge` deletes |
| `sandbox` | for a desktop app that needs a user namespace for its own sandbox (an Electron program, say): the one file of `[files]` that may make one. The install asks you, and so does an update that changes it. See [apps that need a user namespace](#apps-that-need-a-user-namespace) |
| `needs_quarkos` | the oldest quarkos release that can run the add-on, as `YYYYMMDD.N`. An add-on may rely on the kernel, the C library and systemd of every release, and brings the rest itself; name a release here when it needs more than that. An older system refuses to install it, and keeps the add-on it has when the package changes it so |
| `fonts` | `true` for a set of fonts, which go under `fonts/` of the version folder: fontconfig finds them there, the files are not executable, and the font cache is rebuilt after a change |

The tables:

- **`[source]`** says where the release comes from and how it is checked. `type` is one of:
  - `github`: a release tarball and the checksum list of the same release. `repo`, `asset` and `checksums` (both with `{version}`), and `tag_prefix` when the tags do not start with `v`.
  - `github-digest`: a release asset whose SHA-256 GitHub records, for projects that publish no checksum file. `repo`, `tag_prefix`, `asset`, and optionally `crosscheck`, a vendor download link that must lead to the same release tag.
  - `rpm-repo`: an RPM repository. `base` and `package`. Add `gpg_key` (a URL, or a path relative to the add-on file) and `gpg_fingerprint` to have the index and the package signature checked: **an add-on that names a key must name its fingerprint**, and the key is refused unless it has it. Without a key the level is `index`.
  - `manifest`: a JSON file on the vendor's site that names the newest version, the download and its SHA-256. `url`, and three dotted paths into the JSON: `version`, `asset_url` (an `https://` address) and `asset_hash`. The download is a single program, called `download` in the `[files]` table. Only the newest release can be installed.
  - `rpm-pinned`: the packages are named in the add-on. `base` (the folder they are in), `version` (your own number for the set: raise it when the list changes), `gpg_key`, `gpg_fingerprint`, and a `[source.packages]` table of file name and SHA-256. Every one is downloaded, checked against both, and unpacked into one tree.
- **`[files]`** maps a path inside the download to where it goes under the version folder (`"netbird" = "bin/netbird"`). Every file listed must exist, or nothing is installed.
- **`[links]`** maps a command name to a file of the version folder; it goes on your `PATH`.
- **`[seed]`** maps files of the package to default settings copied into `/etc` when missing, never overwritten.
- **`[etc]`** is the same for settings the add-on brings itself: a path below `/etc` and the text of the file.
- **`[unit]`**, only for a service: `name`, and the service itself, either as the file `units/<name>` or taken from the vendor's package with `from_package` and rewritten with `replace` (pairs of old and new text). `dropin` adds text to the add-on's own drop-in.
- **`session_unit`** at the top names a unit of `user-units/` for `login` to start in your session (it loads the new units first). Twingate's sign-in notifier is one.

The files next to `addon.toml`:

| File | What it is |
|---|---|
| `units/<unit>.service` | the service that `[unit]` names |
| `units/<unit>.service.d/*.conf` | drop-ins of that service, also of the vendor's one |
| `units/<other>.service` | more units, which the first one starts (such as with `Wants=` in a drop-in); no target wants them |
| `user-units/*.service` | units of your own session, such as a notifier. A generator of the image (`/usr/lib/systemd/user-generators/quarkos-addons-user-generator`) loads them at the start of every session and wants them from `quarkos-session.target`, also for a service that does not start at boot |
| `support/` | scripts and other files of the add-on itself, not of the download. Those that start with `#!` are executable. They are written under `support/` in the version folder, so `{current}/support/helper` is their path in a unit, and `verify` checks them with the rest |
| `keys/` | vendor keys that `addon.toml` names |

In units and drop-ins, `{current}` stands for the folder of the running version. An image update that brings an installed add-on new files of these writes them on the first boot, before the services start (`quarkos-addons-boot.service`), so they are in use at once.
- **`[commands]`** `login_path` is a folder put first on the `PATH` while `login` runs; `{current}` works in it too.
- **`[status]`**, only for a service that should have a bar entry: `check = "status"` names the add-on's own script `support/status`, which prints one line: `connected`, `connecting`, `attention`, `disconnected` or `stopped`, a tab, and the words for it. It runs as whoever asks, without root, and has 5 seconds. Without `check` the entry says whether the service is active. `link` is the client's network interface.
- **`[commands]`**, only for a VPN client: `up` and `down` (argument lists, run as root by `connect` and `disconnect`, which the VPN section of [`quarkos-control`](/use/control/) uses) and `login`, the vendor's login as one string (`"netbird up"`), run as root by `login`. The program is the one of this add-on.
- **`[extension]`**, only for a password manager: `name` and `id`, the 32 letters (a to p) of its Chrome Web Store id. `quarkos addons extension NAME on` turns it on and `quarkos addons install` offers it, as above.

`quarkos check audit` checks that the shipped add-ons parse, that an add-on with a key has its fingerprint, and that extension ids have the shape Brave takes. The installer offers only the add-ons of the image, not yours and not the package's.

## Caveats

- A fresh install has none of these until you choose them in the installer or run `quarkos addons install`, which needs a network. Wi-Fi works without it.
- You own updating them; `list`, the status box and the notification tell you when one is behind.
- The 1Password CLI is installed without the desktop-app integration (the package's setgid group is not set up, the image has no setgid file), also next to the app: sign in with `op account add` or a service account token.
- The vendors can release when they like. quarkos tests every add-on each Friday, before the Monday release: it installs them all, with the checks above, on a clean machine, verifies the files and runs each program once (the `addons-watch` workflow, [Pipeline](/build/pipeline/#workflows-that-watch)). That finds a vendor that renamed a file or changed a key. It also scans what it installed for known vulnerabilities and reports them, which the scan of the image cannot do because the software is not in the image. It does not test that a new release of the program works.
- Some add-ons ask the GitHub API for the newest release. Without a token GitHub allows 60 of those an hour to one address, so behind a shared one (an office, a hotspot) an install can fail with `HTTP Error 403: rate limit exceeded`: wait, or try on another network. If `GITHUB_TOKEN` is set, the command sends it to `api.github.com` and to no other host.
