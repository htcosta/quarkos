---
title: "Building the image"
description: "What the image build does, in what order, and which inputs it needs."
---

The whole system is one container image made from this repository. `Containerfile` starts from `quay.io/fedora/fedora-bootc:45` and runs `build_files/build.sh` once, in a single step. The repository's `system_files/`, `control/` and `build_files/` and the tool tree `tools-out/` are bind-mounted from a build stage, so none of them is a layer of its own. The last line of the `Containerfile` is `bootc container lint`. The commands are in [Procedures](/build/procedures/).

The Fedora release is chosen in the `FROM` line. The build uses our own copy of it, `ghcr.io/htcosta/quarkos-base`, pinned by digest: the `base-watch` workflow copies a newer image and proposes the new pin as a pull request, and opens an issue when Fedora releases a newer version ([Pipeline](/build/pipeline/)). A build on your machine pulls the copy, so the package must be public, or `podman login ghcr.io` first.

## Inputs

| Input | What it is |
|---|---|
| `system_files/` | every file the image carries, at the path it has on the system |
| `control/` | the source of `quarkos-control` (Go), built during the image build |
| `tools-out/` | the five command-line tools and the source of niri, fetched and verified by the `tools` stage, and `tools.lock.json` ([Command-line tools](/build/tools/)) |
| `IMAGE_VERSION` | the build argument that becomes `IMAGE_VERSION` and `BUILD_ID` in `/usr/lib/os-release`: `YYYYMMDD.N` for a release, `dev-<commit>` otherwise |

`tools-out/` is not in git. Without it the build stops at the first `COPY`, so run the `tools` stage before a local build.

## niri

niri is compiled in a stage of its own of the `Containerfile`, from upstream's source (`build_files/niri/build-niri.sh` and `niri.spec`). Fedora's package is not used: it requires Xwayland and is behind upstream. Ours differs in this:

- **Nothing that is not needed.** It is built without default features, so without D-Bus, PipeWire and systemd support, and `drop-x11.py` takes the X11 half out of one of its libraries. The build stops when one of these comes back.
- **A sandboxed program cannot switch the key bindings off** (patch 0001). The browser is such a program.
- **It also draws on a machine with one graphics card and no 3D** (patch 0002), which is what the virtual machines of the pipeline are.

The `tools` stage fetches the source and the file with the sources of its libraries that upstream publishes for each release (`build_files/tools/niri.toml`). Both SHA-256 are in `build_files/tools.lock.toml`, and nothing but Fedora's compiler and libraries is downloaded during the build. The package is not signed, because it was compiled in the same build. Its release ends in `.quarkos` (`rpm -q niri`), and `quarkos check audit` fails when the image has another one.

A new version is a change of the lock (`build_files/fetch-tools.py --update-lock --only niri`). When it no longer takes a patch the build stops: check whether upstream has the change, then drop or update the patch. The `scan` stage looks up every library of niri's `Cargo.lock` for known vulnerabilities. One rated 7 or more with a fixed version stops the release. The others are only listed, also those of libraries that our build leaves out.

## What `build.sh` does

In this order:

1. **Trim the base.** Removes what a workstation does not need: firmware for radios and an NPU the image does not support, emulation, directory services, network file systems, the TPM tooling of other unlock schemes, LVM and software RAID, server and cloud tooling, and unused editors and file systems. The trimming runs first so a removal cannot take a package installed later with it.
2. **Copy `system_files/` onto `/`.** File modes are normalised, and the empty folders that git does not keep (the starting folders of a new account, the folders Brave is confined to) are made.
3. **Install the Fedora packages.** The desktop around niri, the network and radio stack, camera and diagnostic tools, graphics and power management, QEMU/KVM, the shell, the eight command-line tools listed in [Command-line tools](/build/tools/), and the YubiKey tools. Weak dependencies are off, so everything the session needs is listed. The package of [niri](#niri) comes from an earlier stage of the `Containerfile`. Right after QEMU the step deletes what no laptop runs (the 32-bit emulator, systemtap scripts, the OVMF builds nobody boots, and the firmware of access points, routers, phone chips and server network cards) and fails if a file Bunk or a laptop chip needs is gone; see [Decisions](/decisions/).
4. **Install the vendor packages.** Brave from its repository, and mise as the RPM that the `tools` stage fetched ([Command-line tools](/build/tools/#vendor-repositories)). The libraries that Twingate's daemon needs (installed on the machine later, as a [addon](/use/addons/)) from Fedora, and USBGuard from Fedora.
5. **Build the SELinux policy.** Compiles the quarkos module with `selinux-policy-devel`, loads it with the five CIL modules (sockets, user namespaces, Brave, inbox, viewer), checks that six `quarkos` modules are loaded, and removes the compiler packages again.
6. **Lay in the tool tree.** Copies `tools-out/` into `/usr`, then starts every installed tool and checks that Helix finds its runtime folder. A tool that does not run fails the build. Then it deletes the Helix grammars that are not in `build_files/helix-grammars.txt` and checks that Helix still loads ten core ones.
7. **Register the terminal font.** JetBrainsMono Nerd Font Mono came with the tool tree; its release and SHA-256 are in `build_files/tools.lock.toml`.
8. **Build `quarkos-control`.** With a Go toolchain that is installed and removed again in the same step, modules pinned by `control/go.sum`, its unit tests run before the toolchain goes. The build retries a flaky module proxy.
9. **Draw the look.** For every theme of the image the wallpaper PNGs and the wordmark picture of the login screen is drawn (`theme-render`), the monogram icon is rendered from its SVG, the wordmark of the neutral boot menu is drawn once, and the Plymouth pictures are drawn from `build_files/render-plymouth.py` in the neutral colours of the boot screens, the same for every theme ([Generators](/design/generators/)). The design scripts and the theme files go into the image too, for `quarkos theme add`.
10. **Write the identity.** `/usr/lib/os-release` (`ID=quarkos`, `ID_LIKE=fedora`, `VERSION_ID` stays the Fedora release the packages come from), the issue files, and the removal of Fedora's release packages.
11. **Remove the package manager.** `dnf5`, the Fedora repository definitions and keys, and the repository files of Brave and mise. `rpm` stays: grype reads the rpm database. The packages are then counted for the status box (`/usr/share/quarkos/rpm-count`). After this step the image's software changes only with the image; what a person installs later comes from mise or `quarkos addons`.
12. **Rebuild the initramfs** with dracut for the trimmed system, with Plymouth and the quarkos theme. The build then checks that the initramfs holds the systemd TPM token plugin, the TPM libraries, the Plymouth script and label plugins and the font, and that every file in it is owned by root. A missing piece fails the build instead of shipping a disk that cannot be unlocked.
13. **Configure.** Installs the niri config and lets niri check it, bakes the dconf defaults, and enables the services and timers.
14. **Apply the hardening.** Masks and disables the units listed in `usr/share/quarkos/hardening`, sets the password hashing cost and the default umask, enables account lockout, sets the crypto policy `FUTURE:RSA2048`, removes `sudo`, `su`, `pkexec` and every setuid and setgid bit (one helper excepted) and gives two helpers file capabilities instead, and checks that the mise lock and policy of a new account agree ([Hardening](/security/hardening/)).
15. **Run `quarkos check audit --static`.** The audit reads the finished file tree and fails the build when a promised setting is missing ([Verification](/build/verification/)).
16. **Trim the rest.** Unused fonts, translations other than English, package documentation and man pages are deleted, and leftovers that would make `bootc container lint` complain are removed.

## What the build does not do

- It does not take anything unchecked where a check exists: Fedora packages and the Brave and mise packages are checked by rpm against their keys, the five tools by the `tools` stage, the font by the SHA-256 in `build_files/tools.lock.toml`, the Go modules by `go.sum`. The VPN clients and the password manager command lines are not in the image: [add-ons](/use/addons/) check them on the machine.
- It does not leave a compiler, `make` or a Go toolchain in the image. Nothing in the image builds from source: niri is compiled in another stage, and only its package gets here.
- It does not build hardened_malloc: nothing in the repository does ([Hardening](/security/hardening/), E1).
- It does not sign or publish. A pipeline run builds, scans and audits a candidate image; signing and the `stable` tag happen only when a release is cut ([Pipeline](/build/pipeline/)).

:::note
Building needs podman and a lot of disk: the layers, the Go cache and the previous image. A full disk during a build is the usual failure. Clean the Go cache and unused images first.
:::
