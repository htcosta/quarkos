---
title: "mise tools and provenance"
description: "How the tools in your home folder are installed from a lock file and checked against a provenance policy."
---

Languages and cloud tools are not in the image. They are installed per user by [mise](https://mise.jdx.dev), and that is a supply-chain risk: a tool downloaded from the internet is only as trustworthy as the way it is verified. quarkos makes that verification something you can read, enforce and audit.

The command-line tools of the image (ripgrep, fzf, restic, starship and the others, see [Command-line tools](/build/tools/)) are not mise tools. They are part of the image and are verified when it is built.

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
| `mise.lock` (and `locks/` once a Python or npm tool is added) | `quarkos tools lock` | exact versions, checksums, download URLs and how each was verified; `locks/` holds the pinned dependency graphs of the npm and Python tools |
| `provenance.toml` | you | the policy: the minimum verification each tool must have |

A new account gets all three from `/etc/skel`, with a lock for the **four starting tools**: `kubectl`, `sofka`, `fnox` and `yq`. `mise install` works at once.

## What is global and what belongs to a project

The global list is small on purpose (`quarkos check audit` fails above eight tools): the tools you use in every folder, whatever the project, and that bring no language runtime with them. **Language runtimes** (`go`, `node`, `python`, `uv`), **linters, formatters and type checkers** (`ruff`, `ty`, `taplo`), **Ansible**, **language servers** (`gopls`, `yaml-language-server`, `tofu-ls`, ...) and tools that one project needs (`cnspec`) go in that project's own `mise.toml`:

```toml
[tools]
go = "1.27"
python = "3.15"
uv = "latest"
ruff = "latest"
```

A project file needs `mise trust` once, waits for the same 7 day rule and gets its own `mise.lock` (`mise lock`). Installing a tool in a project does not put it on the PATH of other folders, and two projects can use different versions. Helix finds a language server only in a folder where the project's tools are active, so open the project folder. `quarkos check audit` fails if one of these tools is added to the global list of an image.

## Provenance levels

mise records, for each locked tool, how its download was verified. `quarkos tools` maps that to three levels:

| Level | Meaning | Starting tools |
|---|---|---|
| **signed** | a signature or attestation that mise verified (cosign, minisign, SLSA, GitHub attestations, or a release manifest that the publisher signed, through packslip) | `sofka` (GitHub attestation), `fnox` (packslip) |
| **checksum** | a SHA-256 in the lock, from the release or computed when it was locked | `kubectl` |
| **none** | no check on the download itself; the ecosystem's own dependency graph is pinned by hash | none of the starting tools (`ansible`, `gopls` and the npm language servers are of this kind, in a project) |

The default of the shipped policy is **signed**. Every tool that is weaker has an entry with a reason:

```toml
[tools]
"kubectl" = { min = "checksum", why = "dl.k8s.io publishes SHA-256 hashes, mise did not record the signature" }
```

One of the four starting tools (`kubectl`) is not signed. Remove its entry from `provenance.toml` to refuse it.

## Day to day

```bash
mise install                       # install what the lock holds
quarkos tools lock --bump           # move "latest" to the newest version that is at least 7 days old
quarkos tools audit                 # show every tool, its level and whether the policy accepts it
quarkos tools policy                # show the policy
```

`quarkos tools lock` writes the lock and then audits it. **If any tool is weaker than the policy allows, the old lock is put back exactly as it was** and the command fails, naming the tool. To add a tool: add it to `config.toml`, add an entry to `provenance.toml` if it is not signed, run `quarkos tools lock`, then `mise install`.

The old lock is also put back when the command is stopped before the audit has run: Ctrl+C, a closed terminal, `kill`, or an error. The new lock file is in place while `mise lock` works and is written whole or not at all, so nothing can see half a file. If the process is killed in a way nothing can catch (`kill -9`, the power going), the unchecked lock file stays and a note of the old one stays next to it (`~/.config/mise/mise.lock.quarkos-pending`): `quarkos tools audit` then fails and says so, and the next `quarkos tools lock` puts the saved file back before it starts.

The audit prints one line per tool: a tick when the policy accepts it at the level it asks for, a `!` when it is accepted only because your `provenance.toml` makes an exception (with the reason you wrote under it), a cross when it is weaker than the policy allows. A name too long for the line takes a line of its own. Then one line counts them:

```text
quarkos tools audit                          provenance policy

 policy        ~/.config/mise/provenance.toml, default signed

✓ sofka         0.4.0  signed (github-attestations)
! kubectl       1.36.3  checksum, accepted by your policy
    dl.k8s.io publishes SHA-256 hashes, mise did not record the
    signature
✗ npm:yaml-language-server-with-a-long-name-here
  1.2.3  none, needs signed

✗ 1 of 3 are weaker than the policy allows
```

`quarkos tools audit` exits with status 1 when any tool is weaker than the policy allows, and `0` otherwise (a `!` is not a failure). The image build runs it on a copy of `/etc/skel`, so a starting lock that the starting policy refuses fails the build. When `quarkos tools lock` refuses a lock, its last lines say `not accepted: the lock file is back as it was` and name `quarkos tools policy`, which shows the file, the default level and every exception. None of the `quarkos tools` verbs asks for a password: they write only inside your home folder.

:::caution
The gate is `quarkos tools lock`. Plain `mise lock --global` bypasses the policy check, but `mise install` still installs only what the lock holds and `quarkos tools audit` shows the result.
Project configs (a `mise.toml` in a repository) are not locked or audited unless you run `quarkos tools audit DIR`.
:::

The image build checks that the shipped lock, tool list and policy agree, and `quarkos check audit` checks the files and the `locked` settings.

## Toolchains and the temporary folder

`/tmp` and `/var/tmp` allow no programs ([G20](/security/hardening/)): a file copied there cannot be run from there, and a library there cannot be mapped as code. A tool that builds something and runs it from the temporary folder fails with "permission denied". What was tried on the image:

| Tool | Result |
|---|---|
| Go | `go run` and `go test` run what they build from the temporary folder. `/etc/mise/config.toml` sets `GOTMPDIR` to `~/.cache/go-tmp` (on disk, because a big build writes gigabytes), so they work through mise: in the shell, the shims, tasks and the language server. A `go` that is not started by mise needs `export GOTMPDIR=~/.cache/go-tmp` |
| Rust | `rustup-init` refuses to run. Make a folder and install with `TMPDIR=~/.cache/tmp mise install`. The image has no C compiler, so `cargo` cannot link anything until you add one (in a container, for example) |
| Node | works: `npm install` runs its scripts from `node_modules`, and `npx` keeps its files in `~/.npm` |
| Python | works: `python3 -m venv` in `/tmp` runs the interpreter it links to |

A script is not affected: `bash /tmp/x.sh` runs, `/tmp/x.sh` does not. To run a program that sits in a temporary folder once, copy it to your home folder first.
