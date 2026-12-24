# quarkos

quarkos is my personal custom Fedora build: a hardened workstation with a tiling desktop (sway),
built as one [bootc](https://containers.github.io/bootc/) image on Fedora 45 and updated as one
unit. It is made for my own needs and is opinionated: **one tool for each job**, chosen for me,
with the rest removed.

Documentation: <https://quarkos.org>

## Features

- **One image, updated as a unit.** No package manager on the running system: `bootc` stages the
  next image and the machine never reboots by itself. A rolling release, versioned `YYYYMMDD.N`,
  built, scanned and signed by a GitHub Actions pipeline.
- **Secure by default.** An encrypted btrfs disk (LUKS2) unlocked by a passphrase, by the TPM, or by
  the TPM and a PIN; Secure Boot; SELinux enforcing; an nftables firewall; DNS over TLS; time over
  NTS; USBGuard; setuid removed (one helper excepted); hardened kernel arguments and a module
  blacklist; `run0` instead of sudo.
- **A small sway desktop.** Wayland only (no Xwayland), waybar, mako, Alacritty, zsh and Helix, a
  login screen and lock screen of its own, and Brave confined in its own SELinux domain. There is
  no program launcher.
- **One look.** One palette in code, carried through the boot screen, the login, the desktop, the
  terminal and the editor, with a dark and a light theme and one switch for both.
- **A control center in the terminal.** `quarkos-control` drives Wi-Fi, Bluetooth, network, the
  firewall, sound, displays, power, SELinux, logs, updates and backups.
- **Its own installer.** `quarkos-install` runs from a live ISO: UEFI, Secure Boot, encrypted
  btrfs, one account.
- **Command-line tools included.** From Fedora: atuin, btop, eza, fd, fzf, Helix, lazygit, ripgrep.
  From their developers, verified before the build: grype, betterleaks, age, starship, restic. yq is
  a mise tool, installed on request at its newest release.
- **VPN and passwords, by choice.** Not in the image: NetBird, Twingate and Tailscale (an entry each in the
  bar) and the 1Password, Bitwarden and Proton Pass command lines are installed on the machine by
  `quarkos recipes`, from the developer and checked.
- **Developer tools per user.** Languages and project tools come from mise, pinned in a lock file
  and checked against a provenance policy.
- **Audit and status.** `quarkos check audit` checks every promised setting, and a status box at login
  shows updates, vulnerabilities (grype) and secrets left in the home folder (betterleaks).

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
| `ci/` | the pipeline: one script for each stage (`ci/stages/`), the policies the stages check (`ci/policy/`), the virtual machine tests (`ci/vm/`) and `ci/local.sh`, which runs a stage in the pipeline's own container |
| `.github/` | the workflows that order the stages, the weekly watches, and Dependabot |
| `mise.toml`, `mise.lock` | the pipeline's tools and tasks, with their checksums |

## Licence

MIT, see [LICENSE](LICENSE). It covers the quarkos code, configuration and documentation in this repository. The software the image installs keeps its own licences (they are in `/usr/share/licenses` on the installed system).
