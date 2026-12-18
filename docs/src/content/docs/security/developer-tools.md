---
title: "mise tools and provenance"
description: "How the tools in your home folder are installed from a lock file and checked against a provenance policy."
---

Languages and cloud tools are not in the image. They are installed per user by [mise](https://mise.jdx.dev), and that is a supply-chain risk: a tool downloaded from the internet is only as trustworthy as the way it is verified. quarkos makes that verification something you can read, enforce and audit.

The command-line tools of the image (ripgrep, fzf, restic, starship, Yazi and the others, see [Command-line tools](/build/tools/)) are not mise tools. They are part of the image and are verified when it is built.

## The rules of the image

`/etc/mise/config.toml` applies to every user:

| Setting | Effect |
|---|---|
| `paranoid = true` | every project config needs `mise trust`, bound to the file content (an edit asks again); provenance is re-verified on every install |
| `disable_backends = ["asdf", "vfox"]` | the two backends that run a fetched plugin script are off |
| `auto_install`, `exec_auto_install`, `not_found_auto_install` = false | nothing downloads by surprise: a missing tool is an error that says `mise install` |
| `minimum_release_age = "7d"` | versions younger than a week are held back |
| `lockfile = true`, `lockfile_platforms = ["linux-x64"]` | exact versions, checksums and download URLs are kept in lock files, for this platform only |
| `locked = true`, `locked_scopes = ["global"]` | **your global tools install only from the lock file**; a tool that is not in it is refused ("is not in the lockfile"). Projects are not affected. |

Your own `~/.config/mise/config.toml` can override any of these lines; a project cannot override `paranoid`.

## The three files in `~/.config/mise/`

| File | Who writes it | What it is |
|---|---|---|
| `config.toml` | you | the tool list (`kubectl = "latest"`, ...) |
| `mise.lock` (and `locks/` once a Python or npm tool is added) | `quarkos-mise lock` | exact versions, checksums, download URLs and how each was verified; `locks/` holds the pinned dependency graphs of the npm and Python tools |
| `provenance.toml` | you | the policy: the minimum verification each tool must have |

A new account gets all three from `/etc/skel`, with a lock for the **five starting tools**: `kubectl`, `sofka`, `fnox`, `talosctl` and `openbao`. `mise install` works at once.

## What is global and what belongs to a project

The global list is small on purpose (`quarkos-audit` fails above eight tools): the tools you use in every folder, whatever the project, and that bring no language runtime with them. **Language runtimes** (`go`, `node`, `python`, `uv`), **linters, formatters and type checkers** (`ruff`, `ty`, `taplo`), **Ansible**, **language servers** (`gopls`, `yaml-language-server`, `tofu-ls`, ...) and tools that one project needs (`cnspec`) go in that project's own `mise.toml`:

```toml
[tools]
go = "1.27"
python = "3.15"
uv = "latest"
ruff = "latest"
```

A project file needs `mise trust` once, waits for the same 7 day rule and gets its own `mise.lock` (`mise lock`). Installing a tool in a project does not put it on the PATH of other folders, and two projects can use different versions. Helix finds a language server only in a folder where the project's tools are active, so open the project folder. `quarkos-audit` fails if one of these tools is added to the global list of an image.

## Provenance levels

mise records, for each locked tool, how its download was verified. `quarkos-mise` maps that to three levels:

| Level | Meaning | Starting tools |
|---|---|---|
| **signed** | a signature or attestation that mise verified (cosign, minisign, SLSA, GitHub attestations, or a release manifest that the publisher signed, through packslip) | `sofka` (GitHub attestation), `fnox` (packslip), `talosctl` and `openbao` (cosign) |
| **checksum** | a SHA-256 in the lock, from the release or computed when it was locked | `kubectl` |
| **none** | no check on the download itself; the ecosystem's own dependency graph is pinned by hash | none of the starting tools (`ansible`, `gopls` and the npm language servers are of this kind, in a project) |

The default of the shipped policy is **signed**. Every tool that is weaker has an entry with a reason:

```toml
[tools]
"kubectl" = { min = "checksum", why = "dl.k8s.io publishes SHA-256 hashes, mise did not record the signature" }
```

One of the five starting tools (`kubectl`) is not signed. Remove its entry from `provenance.toml` to refuse it.

## Day to day

```bash
mise install                       # install what the lock holds
quarkos-mise lock --bump           # move "latest" to the newest version that is at least 7 days old
quarkos-mise audit                 # show every tool, its level and whether the policy accepts it
quarkos-mise policy                # show the policy
```

`quarkos-mise lock` writes the lock and then audits it. **If any tool is weaker than the policy allows, the old lock is put back exactly as it was** and the command fails, naming the tool. To add a tool: add it to `config.toml`, add an entry to `provenance.toml` if it is not signed, run `quarkos-mise lock`, then `mise install`.

:::caution
The gate is `quarkos-mise lock`. Plain `mise lock --global` bypasses the policy check, but `mise install` still installs only what the lock holds and `quarkos-mise audit` shows the result.
Project configs (a `mise.toml` in a repository) are not locked or audited unless you run `quarkos-mise audit DIR`.
:::

The image build checks that the shipped lock, tool list and policy agree, and `quarkos-audit` checks the files and the `locked` settings.
