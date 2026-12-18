---
title: "Building the image"
description: "How the image is built from this repository, and the tasks that run it."
sidebar:
  order: 10
---

quarkos is built, not assembled: the whole system is one container image made from this repository, and the same build runs the audit that proves the hardening. There is one way to build it and one way to install it.

## The build

`Containerfile` starts from `quay.io/fedora/fedora-bootc:45` and runs `build_files/build.sh` once, in a single step, with the repository's `system_files/` and `control/` mounted from a build stage so they never
end up in a layer of their own. The last line is `bootc container lint`.

`build.sh`, in order:

1. removes what a workstation does not need from the base (the trimming runs first so a removal cannot take a package installed later with it);
2. installs the packages, including the hardware block a laptop needs (firmware, audio, Wi-Fi, Bluetooth, camera, Thunderbolt);
3. adds the vendor repositories (Brave and mise; the VPN clients and the 1Password CLI come with the other tools from their vendors, see [Command-line tools](/admin/build/tools/));
4. builds `quarkos-control` with a Go toolchain that is installed and removed again in the same step;
5. copies `system_files/` onto `/`, renders the wallpaper PNGs, the greeter wordmark and the Plymouth pictures from the generated SVGs;
6. compiles and loads the SELinux modules (and removes the compiler packages);
7. applies the hardening: setuid removal, masked units, crypto policy, and rebuilds the initramfs (Plymouth, the TPM libraries and token plugin, the Intel graphics drivers), checking that the pieces are in it;
8. runs `quarkos-audit --static`, which fails the build when a promised setting is missing.

## Tasks

The repository's `mise.toml` has the tasks:

| Task | What it does |
|---|---|
| `mise run lint` | shellcheck over `build_files/*.sh` |
| `mise run build` | `podman build` of the image |
| `mise run control-test` | gofmt, vet and unit tests of `quarkos-control` |
| `mise run control-build` | builds the `quarkos-control` binary |
| `mise run control-walk` | drives the TUI in a private tmux server against fake `nmcli`, `bluetoothctl` and friends |
| `mise run installer-test`, `installer-build`, `installer-demo` | the installer: tests, the binary, and the interface with fake disks |
| `mise run installer-iso -- <archive>` | the installer ISO from an image archive |
| `mise run docs-dev`, `docs-build` | this site |

Regenerate the theme files after changing a design token: `python3 design/gen-theme.py`, `python3 design/gen-gtk.py` and `python3 design/gen-sway.py`. The Plymouth theme (`quarkos.script`) is written by hand; its pictures come from `build_files/render-plymouth.py` at build time.

## Output

Image archives are exported as `quarkos-<version>.oci.tar` with a `.sha256` next to it. The installer ISO is built from such an archive, see [Install](/guide/install/).

:::note
Building needs podman and a lot of disk (the layers, the Go cache, the previous image). Clean the Go cache and unused images before a build; a full disk during a build is the usual failure.
:::
