---
title: "Operational procedures"
description: "The commands to build the image and the installer, run the checks, change a package or a setting, and regenerate the generated files."
sidebar:
  order: 2
---

Everything here is run from the root of the repository. The tools it needs (shellcheck, Go) are pinned in `mise.toml`: `mise install`. Building needs podman, root access to a podman store, and a lot of disk (the layers, the Go cache, the previous image).

## Build the image

```bash
v=dev-$(git rev-parse --short=8 HEAD)      # the version of a local build; the pipeline's releases are YYYYMMDD.N
sudo podman build --no-cache --build-arg IMAGE_VERSION=$v -t localhost/quarkos:latest -f Containerfile .      # or: mise run build
```

The build runs `build_files/build.sh` once and ends with `quarkos-audit --static`, which fails the build when a promised setting is missing, and `bootc container lint`. A failed audit prints the failing lines (`FAIL`) in the build log.

Export the result as an archive named with its version, and keep a checksum next to it:

```bash
sudo podman save --format oci-archive -o quarkos-$v.oci.tar localhost/quarkos:latest
sha256sum quarkos-$v.oci.tar > quarkos-$v.oci.tar.sha256
```

Keep archives outside the repository.

## Build the installer ISO

```bash
OUTDIR=/path/to/output installer/build-iso.sh /path/to/quarkos-<version>.oci.tar     # or: mise run installer-iso -- <archive>
```

It builds the installer program, the live environment and the ISO, with the image archive unpacked on the medium. `WORK` is the scratch folder (default `/var/tmp/quarkos-isowork`) and `OUTDIR` where the ISO is written (default the current folder). The ISO is named `quarkos-installer-<version>.iso`, after the archive it carries. It boots on UEFI with Secure Boot (Fedora's signed shim and GRUB) and can be written to a stick with `dd`.

## Verify

1. The build's own audit (above) must end with 0 FAIL.
2. Install the ISO in a virtual machine and run `run0 quarkos-audit` on the installed system: 0 FAIL. [Testing in a virtual machine](/admin/build/testing/) has the rig.
3. Walk the changed feature on screen. A unit test is not enough: running the real program found bugs that every unit test missed.

[Verification](/admin/verification/) says what the audit checks.

## Change something

| You want to | Do this |
|---|---|
| Add or remove a package | edit the package lists in `build_files/build.sh`; removals run first. Add a check to the audit when the removal is a promise |
| Add a file to the image | put it in `system_files/` at the path it has on the system; the build copies the tree onto `/` |
| Change a hardening setting | change the file that defines it (kernel arguments in `usr/lib/bootc/kargs.d`, sysctl in `usr/lib/sysctl.d`, masked units in `usr/share/quarkos/hardening`, ...); the audit reads the same file |
| Change a colour | edit `design/earth.py`, then `python3 design/gen-theme.py`, `python3 design/gen-gtk.py`, `python3 design/gen-sway.py`; the contrast report is `python3 design/earth.py` |
| Change the installer | `installer/`; `mise run installer-test`, `mise run installer-demo` for the screens with fake disks |
| Change quarkos-control | `control/`; `mise run control-test`, `mise run control-walk` |
| Write down a decision or a test result | [Decisions, tests and open items](/admin/hardening/deferred/) and the [log](/admin/project/log/) |

## Add a hardening item

1. Give it an ID in the [inventory](/admin/hardening/inventory/) with the threat, the cost and the recommendation.
2. If it is not certain, put it in "Held back until it is tested" with the test that decides it. It stays out of the image.
3. Run the test in a virtual machine (or on hardware, marked as such). Record the result in the [test record](/admin/hardening/test-record/).
4. Put it in the image and add the audit check in the same change.
5. Move its row to "In the image".

## Update the base

The image starts from `quay.io/fedora/fedora-bootc:45`. A new base is pulled with `podman build --pull=newer`. After a base update, read the build log for removed or renamed packages, run the whole verification above, and check that the initramfs checks of `build.sh` still pass.

## Build the documentation

```bash
cd docs && pnpm install --frozen-lockfile && pnpm build      # or: mise run docs-build
```

The site is static (`docs/dist`). It is not part of the image. `docs/quarkos-docs.service` is an example unit for serving it on a development machine.

## What is not set up yet

There is no registry and no signing key, so installed systems have nothing to follow with `bootc upgrade` until an image is published. Image signing and verification are on the list of open projects in [Decisions, tests and open items](/admin/hardening/deferred/).
