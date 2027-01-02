---
title: "Procedures"
description: "The commands to build the image and the installer, run the checks, regenerate files, change a setting and cut a release."
---

Everything here runs from the root of the repository. The tools it needs are pinned in `mise.toml` and installed with `mise install`. Building an image needs podman and a lot of disk. [Building the image](/build/building/) explains what the build does.

## Build the image

The image build copies `tools-out/`, so fetch the tools first, then build:

```bash
mise run ci:tools
mise run build
```

`mise run build` is `podman build --pull=newer` with `IMAGE_VERSION=dev-<commit>`, and it tags the result `localhost/quarkos:dev`. For a build in the root podman store, which `bootc` needs for a virtual machine test ([Testing](/build/testing/)):

```bash
v=dev-$(git rev-parse --short=8 HEAD)
sudo podman build --no-cache --build-arg IMAGE_VERSION=$v -t localhost/quarkos:dev -f Containerfile .
```

The build ends with `quarkos check audit --static` and `bootc container lint`. A failed audit prints each failure in the build log, with why it matters and how to fix it.

Export the image as an archive named with its version, with a checksum next to it. Keep archives outside the repository:

```bash
sudo podman save --format oci-archive -o quarkos-$v.oci.tar localhost/quarkos:dev
sha256sum quarkos-$v.oci.tar > quarkos-$v.oci.tar.sha256
```

## Build the installer ISO

```bash
mise run installer-iso -- /path/to/quarkos-<version>.oci.tar
```

The script `installer/build-iso.sh` builds the installer program with Go, the live environment and the ISO, and carries the image archive unpacked on the medium. It runs podman through `sudo`, and needs `sudo` without a password prompt. `OUTDIR` is where the ISO is written (default: the current folder), `WORK` the scratch folder (default `/var/tmp/quarkos-isowork`) and `PODMAN` the podman command. The ISO is named `quarkos-installer-<version>.iso`, after the archive, with a `.sha256` file beside it. It boots on UEFI with Secure Boot and can be written to a stick with `dd`. [The installer](/build/installer/) describes the contents.

## Check

| Command | What it does |
|---|---|
| `mise run verify` | the quick pipeline stages (lint, secrets, sast, deps, test-go, test-scripts, docs, tools), each in the pipeline's Wolfi container on a clean checkout |
| `mise run verify:image` | builds the image from a clean checkout, then scans it (syft, grype, grant); about 15 minutes |
| `mise run ci:<stage>` | one stage with this machine's tools, without the container (`lint`, `secrets`, `sast`, `deps`, `test-go`, `test-scripts`, `tools`, `docs`) |
| `ci/local.sh <stage>` | one stage in the pipeline's container |
| `mise run control-test` | gofmt, vet and unit tests of `quarkos-control` |
| `mise run control-walk` | drives `quarkos-control` in a private tmux server against fake `nmcli`, `bluetoothctl`, `swaymsg`, `powerprofilesctl`, `wpctl` and other programs |
| `mise run installer-test` | gofmt, vet and unit tests of the installer |
| `mise run installer-demo` | the installer interface with fake disks and a simulated install; it touches nothing |
| `mise run script-test` | `tests/test_scripts.sh` and `tests/test_programs.sh`, the shell scripts of the image against fake programs |
| `python3 tests/test_addons.py`, `python3 tests/test_tools.py`, `python3 tests/test_fetch_tools.py` | the Python tests |
| `python3 design/palette.py NAME` | the contrast report of a theme (`iris` or `signal`) |

A change is checked in three steps:

1. `mise run verify`, before every push.
2. The build's own audit ends with 0 FAIL: `mise run verify:image` does the build and the scan.
3. Install the ISO in a virtual machine and run `quarkos check audit --root` on the installed system, then use the changed feature on screen. A unit test is not enough. [Testing](/build/testing/) describes the loop.

[Pipeline](/build/pipeline/) lists what each stage checks, and [Verification](/build/verification/) what the audit checks.

## Change something

| You want to | Do this |
|---|---|
| Add or remove a package | edit the package lists in `build_files/build.sh`. Removals run first. Add an audit check when the removal is a promise |
| Add a file to the image | put it in `system_files/` at the path it has on the system |
| Change a hardening setting | change the file that defines it: kernel arguments in `usr/lib/bootc/kargs.d`, sysctl in `usr/lib/sysctl.d`, masked units in `usr/share/quarkos/hardening`. The audit reads the same file |
| Read a value from a state file in a program | source `usr/share/quarkos/kv.sh` (`kv_in FILE KEY`, `num VALUE`) instead of writing another `sed`. A program that is tested from the repository needs `QUARKOS_SHARE` pointing at `system_files/usr/share/quarkos`, as the two shell tests set it |
| Change a colour | edit the theme file in `design/themes/` (the theme format is on [Your own theme](/use/your-own-theme/)), then regenerate ([Generators](/design/generators/)) |
| Add or change a command-line tool | [Command-line tools](/build/tools/) |
| Change the installer | `installer/`; `mise run installer-test` and `mise run installer-demo` |
| Change `quarkos-control` | `control/`; `mise run control-test` and `mise run control-walk` |
| Change a pipeline tool | change the version in `mise.toml`, run `mise lock`, run `mise run verify`, commit both files |
| Make a change reach installed systems | [How changes reach installed systems](/build/updates/) |

## Regenerate files

| Files | Command |
|---|---|
| every theme file of every theme: the terminal tools, the desktop, the lock and login screens, GTK, Brave, and the neutral boot screens, the console colours and this site (of iris) | `python3 design/gen-all.py` (`gen-all.py signal` for one theme; the Brave step needs the signing keys, see [Generators](/design/generators/)) |
| one kind of file of one theme | `QUARKOS_THEME=NAME python3 design/gen-theme.py` (or `gen-sway.py`, `gen-gtk.py`, `gen-brave.py`) |
| the kernel module blacklist | `python3 scripts/gen-modprobe-blacklist.py <secureblue.conf>`, from secureblue's `modprobe.d/secureblue.conf` |
| the lock file of the pipeline tools | `mise lock` |
| the tool tree of the image and `tools.lock.json` | `mise run ci:tools` |

`scripts/wrapcomments.py` wraps the comments of generated files to 100 columns. The generators call it, and it is not run by hand.

## Add a hardening item

1. Give it an entry in the inventory ([Hardening](/security/hardening/)) with the threat, the cost and the decision.
2. If it is not certain, test it in a virtual machine first. It stays out of the image until the test passes.
3. Put it in the image, in the file that defines it, and add its audit check in the same change.
4. Record the decision in [Decisions](/decisions/).

## Update the base

The image builds on `quay.io/fedora/fedora-bootc:45`. A newer Fedora release is announced by an issue from the `base-watch` workflow. A newer image of the same release comes as its pull request `build: update the digest of the base image`: close and reopen it so that the checks run, and merge it when they are green. To move: change the number and the digest (`skopeo inspect --format '{{.Digest}}' docker://quay.io/fedora/fedora-bootc:N`) in both `FROM` lines of the `Containerfile`, run `mise run verify:image`, read the build log for removed or renamed packages, check that the initramfs checks of `build.sh` still pass, and install the result in a virtual machine.

## Cut a release

```bash
mise run release              # shows the next version and what it contains
mise run release -- --push    # cuts the tag YYYYMMDD.N on main and pushes it
```

[Pipeline](/build/pipeline/) describes what the tag starts.

## Build the documentation

```bash
mise run docs-dev      # live reload
mise run docs-build    # the static site in docs/dist
```

The site is not part of the image. `docs/quarkos-docs.service` is an example unit for serving `docs/dist` on a development machine.
