---
title: "Recipes: software outside the image"
description: "VPN clients and password manager command lines are installed on the machine with quarkos-recipes: where each one comes from, how it is checked, the Brave extension, updates, and how to add your own."
---

Some software must not wait for an image build and must not be baked into the image: a **VPN client** that a service refuses when it is a version behind, and a **password manager command line** that receives security updates often and holds your credentials.
`quarkos-recipes` installs them on the machine, from small **recipes** that say where the software comes from and how the download is checked. Six recipes ship with the image: **NetBird**, **Twingate** and **Tailscale** (VPN clients), and the **1Password CLI** (`op`), the **Bitwarden CLI** (`bw`) and the **Proton Pass CLI** (`pass-cli`). The installer offers them at the end of the installation ([Install](/start/install/#optional-software)); this page covers everything after that.

## What belongs here, and what does not

A recipe is for **software that only some people need and that is highly sensitive**: a VPN client or a password manager command line. Nobody uses the same ones, so none of them is in the image, and **you choose** which to install (and can add your own recipe, see below).
Such a program comes **straight from the developer** and is checked the way the developer allows (a signature, a checksum). It does not come through mise: for several of these tools mise's registry points to a plugin written by a third party, and a plugin of that kind sits between you and the developer.
Everything else is one of two kinds: the **command-line tools** that every machine gets are in the image, from Fedora's packages or from their developers at build time ([Command-line tools](/build/tools/)), and the **developer tools** you install yourself come from mise, pinned and with a waiting period ([mise tools and provenance](/security/developer-tools/)).

## Everyday use

Installing, updating and removing change the system, so they need root: `run0`. Looking does not. What a recipe stores under `/var/lib/quarkos/recipes` is readable by everyone (the tool sets its own umask, because the one of a `run0` session is 027): the bar reads the state of your VPN client from there, and you run its command from there.

```bash
quarkos-recipes list                       # the recipes, what is installed, the newest release, how each is checked
run0 quarkos-recipes install bitwarden-cli # download, check, install (a service is started too)
quarkos-recipes verify                     # are the installed files still the ones that were installed?
quarkos-recipes status                     # what is installed (and what the VPN services are doing)
run0 quarkos-recipes update                # the newest release of everything installed
run0 quarkos-recipes remove NAME           # remove (--purge also removes a service's settings and state)
```

`install NAME --version V` takes a release other than the newest (the Proton Pass CLI is the exception: only its newest release can be installed, see below). A failed download or a failed check changes nothing, and a failed first install leaves nothing behind.

The commands (`op`, `bw`, `pass-cli`, `netbird`, `tailscale`, `twingate`) are on your `PATH` (`/var/lib/quarkos/recipes/bin`, added by `/etc/profile.d/quarkos-recipes.sh`). After installing, the tool prints the vendor's own next step; it is the login:

| Recipe | Next step |
|---|---|
| `1password-cli` | `op account add`, or a service account token in `OP_SERVICE_ACCOUNT_TOKEN` |
| `bitwarden-cli` | `bw login`, then `export BW_SESSION="$(bw unlock --raw)"` |
| `proton-pass-cli` | `pass-cli login` |
| `netbird` | `run0 netbird up` (it prints the login link) |
| `tailscale` | `run0 tailscale up` (it prints the login link) |
| `twingate` | `run0 twingate setup` (the service exits until the account is set up) |

## Where each one comes from, and what is checked

Every recipe is shown by `quarkos-recipes list` with one of three levels, and every install records which one applied:

| Level | Meaning |
|---|---|
| **signed** | the vendor's GPG signature on the repository index **and** on the package, against a key whose **fingerprint is written in the recipe**. The key is downloaded, refused unless it has that fingerprint, and only then used |
| **checksum** | a SHA-256 that the vendor (or GitHub) publishes for the release, and no signature |
| **index** | a hash chain from the repository's index, which is itself unsigned: the trust rests on HTTPS to the vendor |

| Recipe | Source | Level | What stops a tampered download |
|---|---|---|---|
| `1password-cli` | 1Password's own RPM repository (`downloads.1password.com/linux/rpm`) | **signed** | the signature of `repomd.xml`, the hash chain to the package, and the package signature, all against the fingerprint `3FEF9748469ADBE15DA7CA80AC2D62742012EA22`, which 1Password publishes for its Linux packages. Any step failing installs nothing. Only `op` is taken from the package |
| `tailscale` | Tailscale's own RPM repository (`pkgs.tailscale.com/stable/fedora`), not Fedora's package, which is several releases behind | **signed** | the same three steps, against the fingerprint `2596A99EAAB33821893C0A79458CA832957F5868` ("Tailscale Inc. (Package repository signing key)"), the key in the vendor's `tailscale.repo` |
| `netbird` | the release of `github.com/netbirdio/netbird` | **checksum** | the SHA-256 of the tarball against the checksum list of the same release; NetBird publishes no signature |
| `bitwarden-cli` | the release assets of `github.com/bitwarden/clients` (tags `cli-v...`) | **checksum** | the SHA-256 that GitHub records next to the release file (the value Bitwarden's own FAQ tells you to compare) must match the download, and Bitwarden's own download link must lead to the same release. **Bitwarden publishes no signature, no separate checksum file and no build attestation for the binary**, so this catches a corrupted or swapped download but does not prove who built the file |
| `proton-pass-cli` | Proton's own download site: the manifest `proton.me/download/pass-cli/versions.json` names the newest version, the download and its SHA-256 | **checksum** | the download must match the hash in the manifest, which is taken over HTTPS from `proton.me`. **There is no signature, no separate checksum file and no build attestation, and the hash comes from the same site as the program**: this catches a corrupted or swapped download, not a compromised site. Only the newest release has a hash in the manifest, so only the newest release can be installed |
| `twingate` | Twingate's RPM repository (`packages.twingate.com/rpm`) | **index** | the SHA-256 chain from the repository index to the package; the repository is unsigned. This is the weakest check of the six |

Choose the stricter source yourself if you want one: the recipe is a plain text file, see [Adding or changing a recipe](#adding-or-changing-a-recipe).

### After the install: `quarkos-recipes verify`

Every install stores a SHA-256 of each installed file next to it. `verify` compares the files on disk with them and says `all N file(s) are as installed` or names what is `CHANGED` or missing, with a non-zero exit status. It also prints how the install was checked. It catches corruption and any change made without root; whoever has root can change the record as well, which no file on the same machine can prevent.
The programs live in `/var/lib/quarkos/recipes/<name>/versions/<version>`, owned by root: your own user cannot write there. `quarkos-audit` runs `verify` too.

## The Brave extension of a password manager

The three password manager recipes can also install the **official extension in Brave**: 1Password (`aeblfdkhhhdcdjpifhhbdiojplfjncoa`), Bitwarden (`nngceckbapebfimnlniiiahkandclblb`) and Proton Pass (`ghmbeldphafepmbegfdlkpapadhbakde`), from the Chrome Web Store. The VPN clients have none. The image itself force-installs no password manager extension, so this is a choice of yours.

- `run0 quarkos-recipes install bitwarden-cli` asks at a terminal: *Install the official Bitwarden extension in Brave?* The default is **no**.
- `--extension` and `--no-extension` decide without asking. With no terminal (a script) and no flag, the answer is no.
- `run0 quarkos-recipes extension NAME on` or `off` changes it later, for an installed recipe. `list` shows `+ Brave extension` for a recipe that has one and `(extension on)` for one that is switched on.

The extension is a Brave **managed policy**, the same mechanism as the [other policies of the browser](/security/browser/): one file for all the extensions you chose, `/etc/brave/policies/managed/50-quarkos-extensions.json`, with an `ExtensionInstallForcelist`. It is written by root and rewritten whenever you switch an extension on or off, install or remove a recipe; with no extension chosen, the file does not exist. Brave installs the extension within seconds, and **an extension installed by policy cannot be removed from inside Brave**: `run0 quarkos-recipes extension NAME off` (or `remove NAME`) removes it. `brave://policy` shows whether Brave took the policy.

## Updates

These tools change often, so the update path is short:

- `quarkos-recipes-update.timer` looks for new releases 5 minutes after boot and then daily, and records what it finds. It **only looks**, unless you switched automatic updating on for a recipe.
- A newer release shows in three places: `quarkos-recipes list` (the **newest** column), the status box (`recipes  2 installed · 1 update(s)`, with the command that updates, see [Updates](/use/updates/)) and **one notification** per list of updates ("Software update available").
- `run0 quarkos-recipes update` installs the newest release of everything installed, with the same checks as the first install. `run0 quarkos-recipes update netbird` does one. `quarkos-recipes update --check` only looks and needs no root.
- `run0 quarkos-recipes auto NAME on` lets the daily timer install new releases of that one by itself. The default is **off**.
- The running version and the previous one stay on disk. `run0 quarkos-recipes rollback NAME` goes back, and switches automatic updating off for it, so a bad release is not installed again on the next run.
- A failed download or check changes nothing; it is recorded and shown in the list and in the bar's tooltip.
- Settings and state live outside the version folders, so an update or a rollback keeps your logins.

The 7-day waiting rule that mise applies to developer tools does **not** apply here, on purpose: a password manager command line or a VPN client has to be current.

## The bar (VPN clients)

The VPN clients (the recipes with a `[status]`) share one button in the bar: a shield and the number of clients that are connected, in the colour of the state. With none installed, nothing shows. Hover for each client by name and its state; a click opens the VPN section of [`quarkos-control`](/use/control/), where you connect, disconnect and update each client. `quarkos-recipes status` says the same in words.

| State of the button | Shield | Count | Colour |
|---|---|---|---|
| every installed client is connected | checked | the number of clients | the accent colour |
| some are connected | half | connected of installed, such as `1/2` | the normal text colour |
| none is connected | crossed, outline | `0/2` | muted |
| one needs attention: log in again, session expired, or (Tailscale) waiting for the admin to approve the machine | warning sign | connected of installed | yellow |
| a service is not running: `run0 systemctl status <name>.service` shows why | crossed | connected of installed | red |

When a newer release of a client is available the tooltip says so. Commands without a service (`op`, `bw`, `pass-cli`) are not counted.

## Where things live

| What | Where |
|---|---|
| Programs and versions | `/var/lib/quarkos/recipes/<name>/versions/<version>`, with `current` pointing at the running one, and `manifest.sha256` (the hashes `verify` uses) |
| Commands | links in `/var/lib/quarkos/recipes/bin`, which is on your `PATH` |
| Unit files (services) | stored in `/var/lib/quarkos/recipes/<name>/unit`; a systemd generator (`/usr/lib/systemd/system-generators/quarkos-recipes-generator`) turns them into units at every boot and every `daemon-reload` |
| Recipes | `/usr/share/quarkos/recipes` (the image's) and `/etc/quarkos/recipes.d` (yours; the same name replaces the image's) |
| The Brave extension policy | `/etc/brave/policies/managed/50-quarkos-extensions.json` |
| Settings of the software itself | its usual places: `~/.config/op`, `~/.config/Bitwarden CLI`, `/etc/twingate`, `/var/lib/netbird`, `/var/lib/tailscale` |

`/etc` belongs to one image deployment: after `bootc rollback` you get the older deployment's `/etc`. So nothing about the units is kept in `/etc`: the generator builds them from `/var`, which survives image updates and rollbacks. A service also puts back its default settings in `/etc` before every start (`quarkos-recipes sync`), if a rollback took them away; it never overwrites a file that is there.
`/var/lib/quarkos/recipes` carries the SELinux label of programs (`bin_t`), so the root services can run from it. They never run from your home folder, which your own user could write.

`remove NAME` stops the service and removes the program and its record, and keeps the software's own settings and state; `--purge` removes those too (for example `/var/lib/netbird` and `/etc/netbird`). It also takes the Brave extension away.

The Twingate daemon needs a few libraries (libnl3, json-c, cryptsetup-libs, dbus-libs and libstdc++), which the image keeps for it. The recipe refuses to install if one of them is missing.

## Adding or changing a recipe

Copy a file from `/usr/share/quarkos/recipes` to `/etc/quarkos/recipes.d/<name>.toml` (as root) and change it. **A recipe with the same name as one of the image's replaces it**, so this is also how you pin a different source for a shipped one. A file that does not parse is ignored with a message.

At the top:

| Key | Meaning |
|---|---|
| `name` | lower case letters, digits and `-`, at most 31 characters; the file name without `.toml` when left out |
| `title` | the name shown in lists and the bar's tooltip |
| `short` | two letters that name the client where a short name is needed (`quarkos-recipes status --waybar N`), for a recipe with a `[status]` |
| `after_install` | the line printed after the install: the next step |
| `purge` | absolute paths that `remove --purge` deletes |

The tables:

- **`[source]`** says where the release comes from and how it is checked. `type` is one of:
  - `github`: a release tarball and the checksum list of the same release. `repo`, `asset` and `checksums` (both with `{version}`), and `tag_prefix` when the tags do not start with `v`.
  - `github-digest`: a release asset whose SHA-256 GitHub records, for projects that publish no checksum file. `repo`, `tag_prefix`, `asset`, and optionally `crosscheck`, a vendor download link that must lead to the same release tag.
  - `rpm-repo`: an RPM repository. `base` and `package`. Add `gpg_key` (a URL) and `gpg_fingerprint` to have the index and the package signature checked: **a recipe that names a key must name its fingerprint**, and the key is refused unless it has it. Without a key the level is `index`.
  - `manifest`: a JSON file on the vendor's site that names the newest version, the download and its SHA-256. `url`, and three dotted paths into the JSON: `version`, `asset_url` (an `https://` address) and `asset_hash`. The download is a single program, called `download` in the `[files]` table. Only the newest release can be installed.
- **`[files]`** maps a path inside the download to where it goes under the version folder (`"netbird" = "bin/netbird"`). Every file listed must exist, or nothing is installed.
- **`[links]`** maps a command name to a file of the version folder; it goes on your `PATH`.
- **`[seed]`** maps files of the package to default settings copied into `/etc` when missing, never overwritten.
- **`[unit]`**, only for a service: `name`, and the unit either written out in `text` or taken from the vendor's package with `from_package` and rewritten with `replace` (pairs of old and new text). `{current}` stands for the folder of the running version. `dropin` adds a drop-in file.
- **`[status]`**, only for a service that should have a bar entry: `driver = "netbird"`, `"tailscale"`, `"twingate"` or `"systemd"` (is the service active).
- **`[extension]`**, only for a password manager: `name` and `id`, the 32 letters (a to p) of its Chrome Web Store id. `quarkos-recipes install` then offers the Brave extension, as above.

`quarkos-audit` checks that the shipped recipes parse, that a recipe with a key has its fingerprint, and that extension ids have the shape Brave takes. The installer offers only the six recipes of the image, not yours.

## Caveats

- A fresh install has none of these until you choose them in the installer or run `quarkos-recipes install`, which needs a network. Wi-Fi works without it.
- You own updating them; the list, the status box and the notification tell you when one is behind.
- The 1Password CLI is installed without the desktop-app integration (the package's setgid group is not set up, the image has no setgid file): sign in with `op account add` or a service account token.
- The vendors can release when they like: unlike the image, a recipe's release is not tested by quarkos.
