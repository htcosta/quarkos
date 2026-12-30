---
title: "Recipes: software outside the image"
description: "VPN clients, password managers and extra fonts are installed on the machine with quarkos recipes: where each one comes from, how it is checked, the Brave extensions of the password managers, updates, and how to add your own."
---

Some software must not wait for an image build and must not be baked into the image: a **VPN client** that a service refuses when it is a version behind, and a **password manager** (the app or its command line) that receives security updates often and holds your credentials (and its extension in Brave).
`quarkos recipes` installs them on the machine, from small **recipes** that say where the software comes from and how the download is checked. Twelve recipes ship with the image: **NetBird**, **Twingate** and **Tailscale** (VPN clients), the [**1Password app**](#the-1password-app), the **1Password CLI** (`op`), the **Bitwarden CLI** (`bw`) and the **Proton Pass CLI** (`pass-cli`), the **Proton Drive CLI** (`proton-drive`), the [**browser extensions**](#the-brave-extension-of-a-password-manager) of 1Password, Bitwarden and Proton Pass, and [**Extra fonts**](#extra-fonts). The installer offers them at the end of the installation ([Install](/start/install/#optional-software)); this page covers everything after that.

## What belongs here, and what does not

A recipe is for **software that only some people need and that is highly sensitive**: a VPN client, a password manager or a client for your cloud files. Nobody uses the same ones, so none of them is in the image, and **you choose** which to install (and can add your own recipe, see below). The one exception is [**Extra fonts**](#extra-fonts): not sensitive, but only needed by those who read other scripts.
Such a program comes **straight from the developer** and is checked the way the developer allows (a signature, a checksum). It does not come through mise: for several of these tools mise's registry points to a plugin written by a third party, and a plugin of that kind sits between you and the developer.
Everything else is one of two kinds: the **command-line tools** that every machine gets are in the image, from Fedora's packages or from their developers at build time ([Command-line tools](/build/tools/)), and the **developer tools** you install yourself come from mise, pinned and with a waiting period ([mise tools and provenance](/security/developer-tools/)).

## Everyday use

You never type `run0`. A verb that changes the system (install, update, remove, login and the others below) says so in one line, asks for the administrator password once and goes on; a typo in the arguments is refused before it asks. Looking never asks: `list`, `info`, `status`, `verify` and `update --check`. What a recipe stores under `/var/lib/quarkos/recipes` is readable by everyone (the tool sets its own umask, because the one of a `run0` session is 027): the bar reads the state of your VPN client from there, and you run its command from there.

```bash
quarkos recipes list                       # the recipes, which are installed, how each is checked
quarkos recipes info netbird               # what it is, where it comes from, how it is checked
quarkos recipes install bitwarden-cli      # download, check, install (a service is started too)
quarkos recipes login netbird              # the login of a VPN client, with its link
quarkos recipes connect netbird            # turn a VPN client on (disconnect turns it off)
quarkos recipes verify                     # are the installed files still the ones that were installed?
quarkos recipes status                     # what is installed, in words (and what the VPN services are doing)
quarkos recipes update                     # the newest release of everything installed
quarkos recipes remove NAME                # remove (--purge also removes a service's settings and state)
```

`quarkos recipes --help` lists every verb. `sync` is not for you to run: a service runs it before the others to put the settings and the commands of what is installed back in place after an image update, and it starts nothing.

`install NAME --version V` takes a release other than the newest (the Proton Pass CLI is the exception: only its newest release can be installed, see below). A failed download or a failed check changes nothing, and a failed first install leaves nothing behind.

### `list`

One record per recipe: a glyph, the name, the state, the version and how the download was checked (for the installed ones), and the description. When the records do not all fit on one line (a narrow window, 64 columns) the description is the muted second line of each record, so nothing wraps in the middle of a word; from about 100 columns up it is one row per recipe. A newer release shows as a `!` and `update 0.86.0` in the state.

```text
quarkos recipes                               3 of 12 installed

 · 1password              not installed
   1Password app
 ✓ 1password-cli          installed      2.44.0  signed
   1Password CLI
 ✓ 1password-extension    installed
   1Password browser extension
 · bitwarden-cli          not installed
   Bitwarden CLI
 · bitwarden-extension    not installed
   Bitwarden browser extension
 · extra-fonts            not installed
   Extra fonts
 ✓ netbird                installed      0.85.2  checksum
   NetBird, VPN client
 · proton-drive-cli       not installed
   Proton Drive CLI
 · proton-pass-cli        not installed
   Proton Pass CLI
 · proton-pass-extension  not installed
   Proton Pass browser extension
 · tailscale              not installed
   Tailscale, VPN client
 · twingate               not installed
   Twingate, VPN client

next
  quarkos recipes info NAME    what it is, where it comes from
  quarkos recipes install NAME    download, check, install
```

### `info NAME`

What the recipe is, where the software comes from, how the download is checked, and, when it is installed, the version, how this install was checked, whether the daily timer updates it, the files and settings and the recipe's file. It ends with the next step. It works for a recipe that is not installed, so you can read how it is checked before you install it.

### `status`

One line per installed recipe, in the words of the bar's tooltip, and the command that fixes what needs one. `status --json`, `--bar` and `--waybar N` are the machine forms that the bar and `quarkos control` read.

```text
quarkos recipes                                    2 installed

✓ 1password-cli installed, a command · 2.44.0
! netbird       needs a login · 0.85.2

next
  quarkos recipes login netbird    log in again
```

### `install NAME`

Prints what was done, then what comes next:

```text
quarkos recipes                                    install netbird

✓ downloaded    netbird 0.85.2
✓ checked       SHA-256 from the release's checksum file (same GitHub
                release; no signature published)
✓ installed     service netbird.service started

next
  quarkos recipes login netbird    opens the login link
  The shield in the top bar is there now: grey until you are logged
  in, green when connected.
```

A download that is only protected by the repository's unsigned index (the level `index`) shows its `checked` line as a `!`.

### Logging in

The commands (`1password`, `op-ssh-sign`, `op`, `bw`, `pass-cli`, `proton-drive`, `netbird`, `tailscale`, `twingate`) are on your `PATH` (`/var/lib/quarkos/recipes/bin`, added by `/etc/profile.d/quarkos-recipes.sh`). The `next` block after installing is the login:

| Recipe | Next step |
|---|---|
| `netbird` | `quarkos recipes login netbird` (it prints the login link) |
| `tailscale` | `quarkos recipes login tailscale` (it prints the login link) |
| `twingate` | `quarkos recipes login twingate` (the service exits until the account is set up) |
| `1password` | `1password` opens the app; see [The 1Password app](#the-1password-app) |
| `1password-cli` | `op account add`, or a service account token in `OP_SERVICE_ACCOUNT_TOKEN` |
| `bitwarden-cli` | `bw login`, then `export BW_SESSION="$(bw unlock --raw)"` |
| `proton-pass-cli` | `pass-cli login` |
| `proton-drive-cli` | `proton-drive auth login`, with [a setting first](#signing-in-to-the-proton-drive-cli) |

**`login NAME`** is for the VPN clients. The vendor's login (`netbird up`, `tailscale up`, `twingate setup`, the `login` entry of the recipe's `[commands]`) has to talk to the client's service, which only root can reach, so `quarkos recipes login` runs it as root, with the program of the recipe, and keeps your terminal: the login link and its questions appear as they do for the vendor's own command. It ends with `quarkos recipes status` as the next step. A password manager logs in as **you**, because it keeps your session in your own folder: `login` refuses it and names the vendor command to run.

#### Signing in to the Proton Drive CLI

`proton-drive` keeps its login in the desktop keyring, and **quarkos has no keyring**, so `proton-drive auth login` alone stops with an error about secrets. Its setting `PROTON_DRIVE_CREDENTIALS_STORE` has two other places for the login:

- `unsafe_file`: a plain file in your home folder. Simple, and what it says: the login is **not encrypted** beyond the disk encryption, and every program that runs as you can read it.
- `pass`: the `pass` password store with a GPG key, which [Proton suggests](https://proton.me/blog/offsite-backup) for machines without a keyring. `pass` is not in the image, so you would have to install it yourself.

quarkos sets neither for you. To use the plain file:

```bash
export PROTON_DRIVE_CREDENTIALS_STORE=unsafe_file    # in ~/.zshrc: every proton-drive command needs it
proton-drive auth login                              # prints a link; sign in in the browser
```

`proton-drive auth logout` ends the session.

**Twingate** signs you in through a small program of its own that runs in your session. It starts with every graphical session (`quarkos recipes login twingate` starts it too, so nothing else is needed after an install), and a notification with the sign-in link appears when Twingate needs one: click it. `twingate-notifier console` prints the link in the terminal instead.

**Twingate and DNS.** On its own, Twingate answers every name lookup while it is connected, and passes public names on in plain DNS, so the network you are on can read them. quarkos narrows it to your resources (`quarkos-twingate-dns.service`, started with `twingate.service`): it reads `twingate resources --all` and gives Twingate only those names and aliases, so every other name uses the system's DNS over TLS. A wildcard such as `db*.example.com` gives Twingate all of `example.com`. When the list holds something it cannot read, such as `*` alone, Twingate keeps every name. If your Twingate admin relies on its Secure DNS or DNS filtering, turn this off: `run0 systemctl mask --now quarkos-twingate-dns.service`, then restart Twingate.

**Twingate and the firewall.** A Twingate admin can require a firewall on the device. The client only knows firewalld, ufw and iptables, so it cannot see quarkos's nftables rules by itself. Inside `twingate.service`, and nowhere else, `firewall-cmd --state` is a quarkos script that answers from the loaded rules: `running` when the `inet quarkos` input chain drops by default and no rule in it accepts everything, `not running` otherwise. The client's own log calls this firewalld.

**Tailscale and its own updates.** Tailscale can replace its own programs, and its admin console can switch that on for your machine. That would go around the recipe: the version quarkos records, the way back to the previous one and your choice about automatic updates. So the image forbids it in `/etc/tailscale/syspolicy.json`; `quarkos recipes update tailscale` is the way. Do not run `tailscale update` by hand: that command does not read the file.

**Tailscale and its logs.** Tailscale's service sends its own logs to Tailscale. To stop that, add the line `TS_NO_LOGS_NO_SUPPORT=true` to `/etc/default/tailscaled` and restart `tailscaled.service`. Tailscale then gives no support for the machine.

## Extra fonts

The image has fonts for Latin, Greek and Cyrillic text and for emoji. A page or a document in another script shows empty boxes until you add them:

```bash
quarkos recipes install extra-fonts
```

It downloads about 17 MB and uses about 37 MB. Then **restart the programs that are open** (Brave too). It adds [Noto](https://fonts.google.com/noto), one sans family for each of:

- Chinese (simplified and traditional), Japanese and Korean
- Arabic (also Persian and Urdu), Hebrew
- Thai, Lao, Khmer, Myanmar
- Devanagari (Hindi, Marathi, Nepali), Bengali, Gurmukhi, Gujarati, Oriya, Tamil, Telugu, Kannada, Malayalam, Sinhala
- Armenian, Georgian, Ethiopic, Tibetan (serif: there is no sans)
- mathematics and other symbols

No serif or monospace faces for these scripts, to keep it small. The fonts are in `/var/lib/quarkos/recipes/extra-fonts`, so they survive image updates and rollbacks, and `quarkos recipes remove extra-fonts` takes them away. They come from **Fedora's own packages** (the release the image is built on). Fedora signs each package but not its repository index, so the recipe names all 24 packages with their **SHA-256** and each package's **signature** is checked against Fedora's key too. The set changes only with a new image, after which `quarkos recipes update` installs it.

## Where each one comes from, and what is checked

Every recipe is shown by `quarkos recipes list` with one of three levels, and every install records which one applied:

| Level | Meaning |
|---|---|
| **signed** | the vendor's GPG signature on the repository index **and** on the package, against a key whose **fingerprint is written in the recipe**. The key is downloaded (or shipped with the recipe), refused unless it has that fingerprint, and only then used. For `extra-fonts`, which names its packages, the recipe's SHA-256 of each stands in for the signed index |
| **checksum** | a SHA-256 that the vendor (or GitHub) publishes for the release, and no signature |
| **index** | a hash chain from the repository's index, which is itself unsigned: the trust rests on HTTPS to the vendor |

| Recipe | Source | Level | What stops a tampered download |
|---|---|---|---|
| `1password-cli` | 1Password's own RPM repository (`downloads.1password.com/linux/rpm`) | **signed** | the signature of `repomd.xml`, the hash chain to the package, and the package signature, all against the fingerprint `3FEF9748469ADBE15DA7CA80AC2D62742012EA22`, which 1Password publishes for its Linux packages. Any step failing installs nothing. Only `op` is taken from the package |
| `1password` | the same repository as `1password-cli` | **signed** | the same checks against the same fingerprint |
| `tailscale` | Tailscale's own RPM repository (`pkgs.tailscale.com/stable/fedora`), not Fedora's package, which is several releases behind | **signed** | the same three steps, against the fingerprint `2596A99EAAB33821893C0A79458CA832957F5868` ("Tailscale Inc. (Package repository signing key)"), the key in the vendor's `tailscale.repo` |
| `extra-fonts` | Fedora's release repository (`dl.fedoraproject.org`) | **signed** | the SHA-256 of each package as the recipe writes it, and each package's signature against the fingerprint `4F50A6114CD5C6976A7F1179655A4B02F577861E` of Fedora 45's signing key, which is shipped next to the recipe |
| `netbird` | the release of `github.com/netbirdio/netbird` | **checksum** | the SHA-256 of the tarball against the checksum list of the same release; NetBird publishes no signature |
| `bitwarden-cli` | the release assets of `github.com/bitwarden/clients` (tags `cli-v...`) | **checksum** | the SHA-256 that GitHub records next to the release file (the value Bitwarden's own FAQ tells you to compare) must match the download, and Bitwarden's own download link must lead to the same release. **Bitwarden publishes no signature, no separate checksum file and no build attestation for the binary**, so this catches a corrupted or swapped download but does not prove who built the file |
| `proton-pass-cli` | Proton's own download site: the manifest `proton.me/download/pass-cli/versions.json` names the newest version, the download and its SHA-256 | **checksum** | the download must match the hash in the manifest, which is taken over HTTPS from `proton.me`. **There is no signature, no separate checksum file and no build attestation, and the hash comes from the same site as the program**: this catches a corrupted or swapped download, not a compromised site. Only the newest release has a hash in the manifest, so only the newest release can be installed |
| `proton-drive-cli` | Proton's own download site: the manifest `proton.me/download/drive/cli/version.json` names the newest version, the download and its SHA-512 | **checksum** | as for `proton-pass-cli`: the download must match the hash in the manifest, and **there is no signature, and the hash comes from the same site as the program**. Only the newest release can be installed |
| `twingate` | Twingate's RPM repository (`packages.twingate.com/rpm`) | **index** | the SHA-256 chain from the repository index to the package; the repository is unsigned. This is the weakest check of them |

Choose the stricter source yourself if you want one: the recipe is a plain text file, see [Adding or changing a recipe](#adding-or-changing-a-recipe).

### What else is checked on the way in

A hash says the download is what the vendor published; it does not say the version number or the archive are harmless, and this program runs as root, so it checks both:

- **The version** is a plain version number (letters, digits, `.`, `_`, `+`, `~`, `-`, at most 64 characters, starting with a letter or digit), whether it comes from the vendor's manifest, from GitHub, from a repository index or from `--version`. Anything else (`../../etc`, a space, a control character) is refused before anything is downloaded or made. A recipe name is checked the same way before it becomes a folder.
- **The archive** is unpacked with Python's `data` filter: no file outside the folder, no device file, no setuid bit. A link that points outside the folder (`bin/netbird -> /etc/shadow`) is left out, and the recipe then says the package does not contain that file. An rpm's absolute links are dropped for the same reason.
- **The download** is https only, also through a redirect (a redirect to plain http is refused), and no more than 300 MB are read. A page that is not there (404) is asked once; only a busy or broken server (429, 408, 5xx) or a network error is asked again, three times.
- **The libraries** a program needs are listed with the loader's `--list`, which does not run the program (`ldd` does on some systems).

### After the install: `quarkos recipes verify`

Every install stores a SHA-256 of each installed file next to it. `verify` compares the files on disk with them and says `all N file(s) are as installed` or names what is `CHANGED` or missing, with a non-zero exit status. It also prints how the install was checked. It catches corruption and any change made without root; whoever has root can change the record as well, which no file on the same machine can prevent.
The programs live in `/var/lib/quarkos/recipes/<name>/versions/<version>`, owned by root: your own user cannot write there. `quarkos check audit` runs `verify` too.

## The 1Password app

`quarkos recipes install 1password` installs the desktop app, for its SSH agent: your private keys stay in 1Password, and `ssh` and `git` ask the app to sign. It takes about 550 MB per version, and two versions are kept.

- **Start it** with `1password` in a terminal. There is no launcher and no tray. To start it at login, put `exec /var/lib/quarkos/recipes/bin/1password` in a file of `~/.config/sway/config.d/`. It runs on Wayland by itself.
- **Sign in** by entering your account details. A link from the website cannot open the app. Unlocking is with your account password.
- **SSH agent:** turn it on under Settings, Developer. The app then serves it at `~/.1password/agent.sock`, while it runs. In `~/.ssh/config`, under `Host *`, add `IdentityAgent ~/.1password/agent.sock`; for programs that only read the environment, set `SSH_AUTH_SOCK` to that path.
- **Signing git commits:** with `gpg.format` set to `ssh`, set `gpg.ssh.program` to `op-ssh-sign`.

Not set up, because they need a setgid group and the image has no setgid file: the connection between the app and the Brave extension (sign in to the extension by itself), and the app's connection to the `op` command line.

**Sandbox.** The app is built like a browser and needs a user namespace for its sandbox, which your other programs [may not create](/security/selinux/). The image's SELinux policy gives the app's binary a domain of its own that may. Brave cannot connect to the app or its agent socket. A program of yours that runs that binary with arguments of its own can get a user namespace through it, as with Brave.

## The Brave extension of a password manager

The **official extension in Brave** of a password manager is a recipe of its own, installed and removed like the others. The image itself force-installs no password manager extension, and **an extension does not depend on the program**: you can have either one or both. There are three, from the Chrome Web Store:

| Recipe | Name | Chrome Web Store id |
|---|---|---|
| `1password-extension` | 1Password browser extension | `aeblfdkhhhdcdjpifhhbdiojplfjncoa` |
| `bitwarden-extension` | Bitwarden browser extension | `nngceckbapebfimnlniiiahkandclblb` |
| `proton-pass-extension` | Proton Pass browser extension | `ghmbeldphafepmbegfdlkpapadhbakde` |

```bash
quarkos recipes install bitwarden-extension    # Brave installs it within seconds
quarkos recipes remove bitwarden-extension     # and takes it out again
```

The extension is a Brave **managed policy**, the same mechanism as the [other policies of the browser](/security/browser/): one file for all the extensions you installed, `/etc/brave/policies/managed/50-quarkos-extensions.json`, with an `ExtensionInstallForcelist`. It is written by root from `/var/lib/quarkos/recipes/extensions.json` whenever you install or remove one; with no extension, the policy file does not exist. Nothing is downloaded by quarkos: Brave takes the extension from the store, checks its signature and keeps it up to date, so `update`, `rollback` and `auto` have nothing to do for it. **An extension installed by policy cannot be removed from inside Brave**: use `quarkos recipes remove`. `brave://policy` shows whether Brave took the policy.

**Coming from an earlier image**, where the extension was a setting of the password manager's recipe (`quarkos recipes extension NAME on`): an extension you turned on stays, and shows as installed under its new name.

## Updates

These tools change often, so the update path is short:

- `quarkos-recipes-update.timer` looks for new releases 5 minutes after boot and then daily, and records what it finds. It **only looks**, unless you switched automatic updating on for a recipe.
- A newer release shows in three places: `quarkos recipes list` (a `!` and the version in the state), `quarkos recipes status`, the status box (`recipes  2 installed  ! 1 update(s)  quarkos recipes update`, see [Updates](/use/updates/)) and **one notification** per list of updates ("Software update available").
- `quarkos recipes update` installs the newest release of everything installed (the browser extensions are updated by Brave), with the same checks as the first install. `quarkos recipes update netbird` does one. `quarkos recipes update --check` only looks, says which are behind and asks for no password.
- `quarkos recipes auto NAME on` lets the daily timer install new releases of that one by itself. The default is **off**.
- The running version and the previous one stay on disk. `quarkos recipes rollback NAME` goes back, and switches automatic updating off for it, so a bad release is not installed again on the next run.
- A failed download or check changes nothing; it is recorded and shown in the list and in the bar's tooltip.
- Settings and state live outside the version folders, so an update or a rollback keeps your logins.

The 7-day waiting rule that mise applies to developer tools does **not** apply here, on purpose: a password manager command line or a VPN client has to be current.

## The bar (VPN clients)

The VPN clients (the recipes with a `[status]`) share one button in the bar: a shield and the number of clients that are connected, in the colour of the state. With none installed, nothing shows. Hover for each client by name and its state; a click opens the VPN section of [`quarkos-control`](/use/control/), where you connect, disconnect and update each client. `quarkos recipes status` says the same in words, one line per installed recipe: `✓` connected, `!` needs a login or is connecting, `✗` the service is not running, `·` not connected, with the command that fixes it in the `next` block.

| State of the button | Shield | Count | Colour |
|---|---|---|---|
| every installed client is connected | checked | the number of clients | the accent colour |
| some are connected | half | connected of installed, such as `1/2` | the normal text colour |
| none is connected | crossed, outline | `0/2` | muted |
| one needs attention: log in again, session expired, or (Tailscale) waiting for the admin to approve the machine | warning sign | connected of installed | yellow |
| a service is not running: `run0 systemctl status <name>.service` shows why | crossed | connected of installed | red |

The button keeps the background of the other buttons in every state; the shield and the count carry the colour. When a newer release of a client is available the tooltip says so. Commands without a service (`op`, `bw`, `pass-cli`) are not counted.

## Where things live

| What | Where |
|---|---|
| Programs and versions | `/var/lib/quarkos/recipes/<name>/versions/<version>`, with `current` pointing at the running one, and `manifest.sha256` (the hashes `verify` uses) |
| Commands | links in `/var/lib/quarkos/recipes/bin`, which is on your `PATH` |
| Unit files (services) | stored in `/var/lib/quarkos/recipes/<name>/unit`; a systemd generator (`/usr/lib/systemd/system-generators/quarkos-recipes-generator`) turns them into units at every boot and every `daemon-reload` |
| Recipes | `/usr/share/quarkos/recipes` (the image's) and `/etc/quarkos/recipes.d` (yours; the same name replaces the image's) |
| The policy of the Brave extensions | `/etc/brave/policies/managed/50-quarkos-extensions.json`, written from the installed extensions in `/var/lib/quarkos/recipes/extensions.json` |
| Settings of the software itself | its usual places: `~/.config/op`, `~/.config/Bitwarden CLI`, `~/.local/share/proton-drive-cli`, `/etc/twingate`, `/var/lib/netbird`, `/var/lib/tailscale` |

`/etc` belongs to one image deployment: after `bootc rollback` you get the older deployment's `/etc`. So nothing about the units is kept in `/etc`: the generator builds them from `/var`, which survives image updates and rollbacks. A service also puts back its default settings in `/etc` before every start (`quarkos recipes sync`), if a rollback took them away; it never overwrites a file that is there.
`/var/lib/quarkos/recipes` carries the SELinux label of programs (`bin_t`), so the root services can run from it (the folder of the extra fonts is labelled `fonts_t`, like `/usr/share/fonts`, and `/etc/fonts/local.conf` names it). They never run from your home folder, which your own user could write.

`remove NAME` stops the service and removes the program and its record, and keeps the software's own settings and state; `--purge` removes those too (for example `/var/lib/netbird` and `/etc/netbird`). Removing a password manager's program leaves its browser extension, which is a recipe of its own.

The Twingate daemon needs a few libraries (libnl3, json-c, cryptsetup-libs, dbus-libs and libstdc++), which the image keeps for it. The recipe refuses to install if one of them is missing.

## Adding or changing a recipe

Copy a file from `/usr/share/quarkos/recipes` to `/etc/quarkos/recipes.d/<name>.toml` (as root) and change it. **A recipe with the same name as one of the image's replaces it**, so this is also how you pin a different source for a shipped one. A file that does not parse is ignored with a message.

At the top:

| Key | Meaning |
|---|---|
| `name` | lower case letters, digits and `-`, at most 31 characters; the file name without `.toml` when left out |
| `title` | the name shown in lists and the bar's tooltip |
| `kind` | what `info` calls the software (`password manager`); without it, a command line |
| `short` | two letters that name the client where a short name is needed (`quarkos recipes status --waybar N`), for a recipe with a `[status]` |
| `after_install` | the next step printed after the install: a command, and after three spaces its reason in parentheses. A VPN client names `quarkos recipes login NAME`; a password manager names the vendor's own command, which you run as yourself |
| `purge` | absolute paths that `remove --purge` deletes |
| `fonts` | `true` for a set of fonts: the files are not executable, and the font cache is rebuilt after a change. Fontconfig only looks in the folder of `extra-fonts` |

The tables:

- **`[source]`** says where the release comes from and how it is checked. `type` is one of:
  - `github`: a release tarball and the checksum list of the same release. `repo`, `asset` and `checksums` (both with `{version}`), and `tag_prefix` when the tags do not start with `v`.
  - `github-digest`: a release asset whose SHA-256 GitHub records, for projects that publish no checksum file. `repo`, `tag_prefix`, `asset`, and optionally `crosscheck`, a vendor download link that must lead to the same release tag.
  - `rpm-repo`: an RPM repository. `base` and `package`. Add `gpg_key` (a URL, or a path relative to the recipe file) and `gpg_fingerprint` to have the index and the package signature checked: **a recipe that names a key must name its fingerprint**, and the key is refused unless it has it. Without a key the level is `index`.
  - `manifest`: a JSON file on the vendor's site that names the newest version, the download and its SHA-256 or SHA-512. `url`, and three dotted paths into the JSON: `version`, `asset_url` (an `https://` address) and `asset_hash`; where the JSON has a list, the step `Key=value` picks the entry with that value. The download is a single program, called `download` in the `[files]` table. Only the newest release can be installed.
  - `rpm-pinned`: the packages are named in the recipe. `base` (the folder they are in), `version` (your own number for the set: raise it when the list changes), `gpg_key`, `gpg_fingerprint`, and a `[source.packages]` table of file name and SHA-256. Every one is downloaded, checked against both, and unpacked into one tree.
- **`[files]`** maps a path inside the download to where it goes under the version folder (`"netbird" = "bin/netbird"`). Every file listed must exist, or nothing is installed.
- **`[links]`** maps a command name to a file of the version folder; it goes on your `PATH`.
- **`[seed]`** maps files of the package to default settings copied into `/etc` when missing, never overwritten.
- **`[unit]`**, only for a service: `name`, and the unit either written out in `text` or taken from the vendor's package with `from_package` and rewritten with `replace` (pairs of old and new text). `{current}` stands for the folder of the running version. `dropin` adds a drop-in file.
- **`[status]`**, only for a service that should have a bar entry: `driver = "netbird"`, `"tailscale"`, `"twingate"` or `"systemd"` (is the service active).
- **`[commands]`**, only for a VPN client: `up` and `down` (argument lists, run as root by `connect` and `disconnect`, which the VPN section of [`quarkos-control`](/use/control/) uses) and `login`, the vendor's login as one string (`"netbird up"`), run as root by `login`. The program is the one of this recipe.
- **`[extension]`**, instead of `[source]`, makes the recipe a Brave extension: `id`, the 32 letters (a to p) of its Chrome Web Store id, and optionally `was`, the recipe names under which an earlier quarkos recorded the same extension. Such a recipe has only `name`, `title` and this table.

`quarkos check audit` checks that the shipped recipes parse, that a recipe with a key has its fingerprint, and that extension ids have the shape Brave takes, in a recipe that downloads nothing. The installer offers only the recipes of the image, not yours.

## Caveats

- A fresh install has none of these until you choose them in the installer or run `quarkos recipes install`, which needs a network. Wi-Fi works without it.
- You own updating them; `list`, the status box and the notification tell you when one is behind.
- The 1Password CLI is installed without the desktop-app integration (the package's setgid group is not set up, the image has no setgid file), also next to the app: sign in with `op account add` or a service account token.
- The vendors can release when they like. quarkos tests every recipe each Friday, before the Monday release: it installs them all, with the checks above, on a clean machine, verifies the files and runs each program once (the `recipes-watch` workflow, [Pipeline](/build/pipeline/#workflows-that-watch)). That finds a vendor that renamed a file or changed a key. It also scans what it installed for known vulnerabilities and reports them, which the scan of the image cannot do because the software is not in the image. It does not test that a new release of the program works.
- Some recipes ask the GitHub API for the newest release. Without a token GitHub allows 60 of those an hour to one address, so behind a shared one (an office, a hotspot) an install can fail with `HTTP Error 403: rate limit exceeded`: wait, or try on another network. If `GITHUB_TOKEN` is set, the command sends it to `api.github.com` and to no other host.
