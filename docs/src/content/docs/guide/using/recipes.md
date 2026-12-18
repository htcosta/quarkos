---
title: "Recipes: software outside the image"
description: "VPN clients and password manager CLIs are installed on the machine with quarkos-recipes: where each one comes from, how it is checked, and how it is updated."
sidebar:
  order: 27
---

Some software must not wait for an image build and must not be baked into the image: a **VPN client** that a service refuses when it is a version behind, and a **password manager CLI** that receives security updates often and holds your credentials.
`quarkos-recipes` installs them on the machine, from small **recipes** that say where the software comes from and how the download is checked. Today: **NetBird**, **Twingate**, **Tailscale**, the **1Password CLI** (`op`) and the **Bitwarden CLI** (`bw`).

## What belongs here, and what does not

A recipe is for **software that only some people need and that is highly sensitive**: a VPN client or a password manager CLI. Nobody uses the same ones, so none of them is in the image, and **you choose** which to install (and can add your own recipe, see below).
Such a program comes **straight from the developer** and is checked the way the developer allows (signature, checksum). It does not come through mise: for these tools mise's registry points to a plugin written by a third party (the 1Password CLI's first backend is a community `vfox` plugin, Bitwarden's an `asdf` plugin), and a plugin of that kind sits between you and the developer. Tailscale, NetBird and Twingate are not in mise's registry at all.
Everything else is one of two kinds: the **command-line tools** that every machine gets are in the image, from Fedora's packages (nine) or from their developers at build time (five) ([Command-line tools](/admin/build/tools/)), and the **developer tools** you install yourself come from mise, pinned and with a waiting period.

## Everyday use

```bash
quarkos-recipes list                       # the recipes, what is installed, the newest release, and how each is checked
run0 quarkos-recipes install 1password-cli # download, check, install (a service is started too)
run0 quarkos-recipes install bitwarden-cli
quarkos-recipes verify                     # are the installed files still the ones that were installed?
quarkos-recipes status                     # what is installed (and what the VPN services are doing)
run0 quarkos-recipes update                # the newest release of everything installed
run0 quarkos-recipes remove NAME           # remove (--purge also removes a service's settings and state)
```

The commands (`op`, `bw`, `netbird`, `tailscale`, `twingate`) are on your `PATH` (`/var/lib/quarkos/recipes/bin`). After installing, finish the vendor's own login: `op account add`, `bw login`, `netbird up`, `run0 tailscale up` or `twingate setup`.

## Where each one comes from, and what is checked

Every recipe is shown by `quarkos-recipes list` with one of three levels, and every install records which one applied:

| Level | Meaning |
|---|---|
| **signed** | the vendor's GPG signature on the repository index **and** on the package, against a key whose **fingerprint is written in the recipe**. The key is downloaded, refused unless it has that fingerprint, and only then used |
| **checksum** | a SHA-256 that the vendor (or GitHub) publishes for the release, and no signature |
| **index** | a hash chain from the repository's index, which is itself unsigned: the trust rests on HTTPS to the vendor |

| Recipe | Source | Level | What stops a tampered download |
|---|---|---|---|
| `1password-cli` | 1Password's own RPM repository (`downloads.1password.com/linux/rpm`) | **signed** | the signature of `repomd.xml`, the hash chain to the package, and the package signature, all against the fingerprint `3FEF9748469ADBE15DA7CA80AC2D62742012EA22`, which 1Password publishes for its Linux packages. Any step failing installs nothing |
| `bitwarden-cli` | the release assets of `github.com/bitwarden/clients` (tags `cli-v…`) | **checksum** | the SHA-256 that GitHub shows next to the release file (the checksum Bitwarden's own FAQ tells you to compare) must match the download, and Bitwarden's own download link must lead to the same release. **Bitwarden publishes no signature, no separate checksum file and no build attestation for the binary**, so this catches a corrupted or swapped download but does not prove who built the file |
| `netbird` | the release of `github.com/netbirdio/netbird` | **checksum** | SHA-256 of the tarball against the checksum file of the same release; no signature is published |
| `tailscale` | Tailscale's own RPM repository (`pkgs.tailscale.com/stable/fedora`), not Fedora's package, which is several releases behind | **signed** | the signature of `repomd.xml`, the hash chain to the package, and the package signature, all against the fingerprint `2596A99EAAB33821893C0A79458CA832957F5868` ("Tailscale Inc. (Package repository signing key)"), the key in the vendor's `tailscale.repo`. Any step failing installs nothing |
| `twingate` | Twingate's RPM repository | **index** | SHA-256 against the repository index; the repository is unsigned |

For the Bitwarden CLI the choice is yours: the recipe is a plain text file (see below), and a stricter source can replace it.

### After the install: `quarkos-recipes verify`

Every install stores a SHA-256 of each installed file next to it. `verify` compares the files on disk with them and says `all 1 file(s) are as installed` or names what is `CHANGED` or missing, with a non-zero exit status. It also prints how the install was checked. It catches corruption and any change made without root; whoever has root can change the record as well, which no file on the same machine can prevent.
The programs live in `/var/lib/quarkos/recipes/<name>/versions/<version>`, owned by root: your own user cannot write there.

## Updates

These tools change often, so the update path is short:

- `quarkos-recipes-update.timer` looks for new releases 5 minutes after boot and daily, and records them. It **only looks** unless you switched automatic updating on.
- A newer release shows in three places: `quarkos-recipes list` (the **newest** column), the status box (`recipes  2 installed · 1 update(s)`, with the command that updates) and **one notification** per list of updates ("Software update available").
- `run0 quarkos-recipes update` installs the newest release of everything, with the same checks as the first install. `run0 quarkos-recipes update op` does one. `--check` only looks.
- `run0 quarkos-recipes auto 1password-cli on` lets the daily timer install new releases of that one by itself. The default is **off**.
- The last two versions stay on disk. `run0 quarkos-recipes rollback NAME` goes back, and switches automatic updating off for it, so a bad release is not installed again on the next run.
- A failed download or a failed check changes nothing; it is recorded and shown.

The 7-day waiting rule that mise applies to developer tools does **not** apply here, on purpose: a password manager CLI or a VPN client has to be current.

## The bar (VPN clients)

A recipe with a `[status]` (the VPN clients) gets one short entry in the bar (`NB`, `TG`, ...), a button like the battery, the letters in the colour of its state, so two VPNs at once are two entries. With none installed, nothing shows. Hover for the version and details.

| Colour | Meaning |
|---|---|
| green | connected |
| blue | connecting |
| yellow | needs attention: log in again, session expired |
| muted | installed, not connected |
| red | the service is not running: `run0 systemctl status <name>.service` shows why, `run0 systemctl daemon-reload` makes systemd re-read the units |
| underlined | a newer release is available |

There are three slots. Commands without a service (`op`, `bw`) have no bar entry.

## Where things live

| What | Where |
|---|---|
| Programs and versions | `/var/lib/quarkos/recipes/<name>/versions/<version>`, with `current` pointing at the running one, and `manifest.sha256` (the hashes `verify` uses) |
| Unit files (services) | stored in `/var/lib/quarkos/recipes/<name>/unit`; a systemd generator (`/usr/lib/systemd/system-generators/quarkos-recipes-generator`) turns them into units at every boot and every `daemon-reload` |
| Recipes | `/usr/share/quarkos/recipes` (the image's) and `/etc/quarkos/recipes.d` (yours; the same name replaces the image's) |
| Settings of the software itself | its usual places: `~/.config/op`, `~/.config/Bitwarden CLI`, `/etc/twingate`, `/var/lib/netbird`, `/var/lib/tailscale` |

`/etc` belongs to one image deployment: after `bootc rollback` you get the older deployment's `/etc`. So nothing about the units is kept in `/etc`: the generator builds them from `/var`, which survives image updates and rollbacks. `/var/lib/quarkos/recipes` carries the SELinux label of programs (`bin_t`),
so the root services can run from it. They never run from your home folder, which your own user could write.
Systems that had VPN clients under `/var/lib/quarkos/vpn` (the earlier name of this tool, `quarkos-vpn`) are moved to the new folder at the first `quarkos-recipes` run as root.

## Adding or changing a recipe

Copy a file from `/usr/share/quarkos/recipes` to `/etc/quarkos/recipes.d/<name>.toml` and change it:

- `[source]`: `type = "github"` (a release tarball and its checksum file), `"github-digest"` (a release asset whose SHA-256 GitHub records, for projects with no checksum file), or `"rpm-repo"` (an RPM repository; add `gpg_key` and `gpg_fingerprint` to have the index and the package signature checked, **a recipe that names a key must name its fingerprint**),
- `[files]`: which files of the archive go where, and `[links]`: which commands go on your `PATH`,
- `[unit]`: only for a service: the systemd unit (written out, or taken from the vendor's package with the paths rewritten),
- `[status]`: only for a service that should have a bar entry: `driver = "netbird"`, `"tailscale"`, `"twingate"` or `"systemd"`.

`quarkos-audit` checks the shipped recipes parse, and that a recipe with a key has its fingerprint.

## Caveats

- A fresh install has none of these until you run `quarkos-recipes install`, which needs network. Wi-Fi works without it.
- You own updating them; the list, the status box and the notification tell you when one is behind.
- The 1Password CLI is installed without the desktop-app integration (the package's setgid group is not set up): sign in with `op account add` or a service account token.
- Tried on the ThinkPad X220 in a scratch folder: the full 1Password signature chain and install, the Bitwarden download with its digest check, `verify` after a changed file, the list. Not yet tried: an install system-wide with `run0`, and a real login to a vault. NetBird and Twingate are unchanged from the earlier tool, which was tested in the virtual machine. Tailscale: the install was run for real against Tailscale's repository in a scratch folder (key fingerprint, index signature, package signature, `verify`, the unit with the daemon path rewritten, `remove --purge`); not yet tried with systemd and a login on a machine.
