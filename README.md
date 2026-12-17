# quarkos

A small, hardened Linux workstation with a tiling desktop (sway), built as one [bootc](https://containers.github.io/bootc/) image on Fedora and updated as one unit. quarkos is opinionated: **one tool for each job**, chosen for you, with the rest removed. You get one good tool instead of ten.

- **Secure by default:** an encrypted disk (unlocked by a passphrase, or by the TPM with a PIN), Secure Boot, SELinux enforcing, a firewall, DNS over TLS, a confined browser. None of it is a setting to turn on.
- **One look:** a warm palette carried through the login screen, the desktop, the terminal and the editor, with a dark and a light theme.
- **Nothing to repeat after an install:** no package manager on the running system; developer tools come per user from a lock file.

## Status

Pre-release. The image installs and boots in a virtual machine (QEMU/KVM, with Secure Boot firmware and a software TPM) and has run on one older laptop. There is no image registry or signing key yet, so images are built from this repository. What still needs real hardware is listed in the hardware checklist of the Admin guide.

## Documentation

The documentation is a static site in `docs/` (`mise run docs-build`, or `mise run docs-dev` to read it with live reload), in two parts:

- **User guide:** what quarkos is and why, how to install it, how to use it, what protects you, what hardware it supports.
- **Admin guide:** how the image is built, verified and tested, the records of decisions and test results, the design system, the project history.

## Build it

```bash
sudo podman build -t localhost/quarkos:latest -f Containerfile .    # the image; the build runs the audit and fails if a promised setting is missing
installer/build-iso.sh <image archive>                            # the installer ISO (see the Admin guide: Operational procedures)
```

## Layout

| Path | What it holds |
|---|---|
| `Containerfile`, `build_files/` | the image build |
| `system_files/` | everything copied onto `/` in the image |
| `design/` | the design system as code and the generators of every theme file |
| `control/` | `quarkos-control`, the terminal control center (Go) |
| `installer/` | `quarkos-install`, the installer, its live environment and the ISO build (Go) |
| `docs/` | the documentation site |

## Licence

MIT, see [LICENSE](LICENSE). It covers the quarkos code, configuration and documentation in this repository. The software the image installs keeps its own licences (they are in `/usr/share/licenses` on the installed system).
