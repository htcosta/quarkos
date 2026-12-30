# quarkos

A hardened Linux desktop on Fedora bootc: one tool for each job, the whole system built as one
image.

quarkos is a personal operating system for a laptop or desktop. It is a
[bootc](https://containers.github.io/bootc/) image: the whole system, from the kernel to the theme
of the terminal, is built from this repository into one container image, installed onto the disk and
updated as a unit. There is no package manager on the running system and nothing to repeat by hand
after an install.

It starts from `quay.io/fedora/fedora-bootc:45`, removes what a personal computer does not need and
adds a small tiling desktop, a browser, a terminal and the hardware support a laptop or desktop
requires. It is a rolling release: a version is `YYYYMMDD.N`, and machines follow the tag `stable`.

Documentation: <https://quarkos.org>

## Who it is for

quarkos is built for one person, a personal build with the choices already made. It
picks one tool for each job, configures it and removes the others, so the system is the same on
every machine, small enough to read and hard to misconfigure.

If you want to choose your own tools, quarkos is the wrong base. That is a fair answer. What you
give up is choice: not in the list means not in the image, and a change goes through the build,
the audit and a test before it is released.

## What you get

- **A tiling desktop without a desktop environment.** [sway](https://swaywm.org) with waybar, mako
  and a lock screen, started through a login screen of its own. Wayland only, no Xwayland.
- **One look.** One palette, carried through the login, the desktop, the terminal and the editor, in
  a dark and a light variant with one switch.
- **A hardened base.** An encrypted btrfs disk (LUKS2) that unlocks with a passphrase, the TPM, or
  the TPM and a PIN; Secure Boot; SELinux enforcing; an nftables firewall; DNS over TLS;
  authenticated time (NTS); USBGuard; setuid removed (one helper excepted); `run0` instead of
  sudo; and Brave confined in its own SELinux domain.
- **A control center in the terminal.** `quarkos-control` drives Wi-Fi, Bluetooth, network, VPN
  clients, firewall, sound, displays, power, SELinux, logs, updates and backups.
- **Command-line tools included.** From Fedora: atuin, btop, eza, fd, fzf, helix, lazygit, ripgrep.
  From their developers, verified at build time: grype, betterleaks, age, starship, restic.
- **VPN and passwords, if you want them.** Not in the image: NetBird, Twingate and Tailscale, and
  the 1Password app, the 1Password, Bitwarden and Proton Pass command lines and browser extensions, and the
  Proton Drive command line, are installed on the machine by `quarkos recipes`, from the developer and checked.
- **Developer tools per user.** Languages and project tools come from mise, installed from a lock
  file that records where each tool came from. The starting set is kubectl, sofka, fnox and yq.
- **Its own installer.** `quarkos-install` runs from a live ISO: UEFI, encrypted btrfs, one account.
- **Updates as a unit.** `bootc` stages the next image next to the running one. The machine never
  reboots by itself, and the previous image stays as the rollback. A machine follows `stable`, the
  release, or `testing`, the candidate of the next release.

## Layout

| Path | What it holds |
|---|---|
| `Containerfile`, `build_files/` | the image build |
| `system_files/` | everything copied onto `/` in the image |
| `design/` | the design system as code and the generators of every theme file |
| `scripts/` | helpers for working on the repository: the module blacklist generator, the comment wrapper the generators use |
| `control/` | `quarkos-control`, the terminal control center (Go) |
| `installer/` | `quarkos-install`, the installer, its live environment and the ISO build (Go) |
| `docs/` | the documentation site |
| `tests/` | the tests of the scripts and tools |
| `ci/` | the pipeline: one script for each stage (`ci/stages/`), the policies the stages check (`ci/policy/`), the virtual machine tests (`ci/vm/`), `ci/local.sh`, which runs a stage in the pipeline's own container, and the release helpers (the promotion, the release report) |
| `.github/` | the workflows that order the stages, the weekly watches, and Dependabot |
| `mise.toml`, `mise.lock` | the pipeline's tools and tasks, with their checksums |
| `SECURITY.md`, `AGENTS.md` | how to report a vulnerability, and the rules for working on the repository |

## Licence

MIT, see [LICENSE](LICENSE). It covers the quarkos code, configuration and documentation in this
repository. The software the image installs keeps its own licences (they are in
`/usr/share/licenses` on the installed system).
