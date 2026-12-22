---
title: "Testing"
description: "The test suites, what each covers, and how to test a built image in a virtual machine."
---

Tests have three jobs: pin the behaviour of the programs the image ships, show that the image does what it promises, and show that it boots and works. The first two run in the pipeline. The third needs a virtual machine.

## Test suites

| Suite | Run with | What it covers |
|---|---|---|
| Go unit tests | `mise run control-test`, `mise run installer-test` | `quarkos-control` (`control/`) and the installer (`installer/`): gofmt, `go vet` and `go test`. The pipeline runs the `test-go` stage |
| Script tests | `mise run script-test` (`tests/test_scripts.sh`) | the shell programs of the image against fake programs and fake folders, without touching the machine: `/usr/libexec/quarkos/idle`, the dim and undim steps, `quarkos-os-status`, `quarkos-update-notify`, `/usr/libexec/quarkos/osd`, `quarkos-battery-notify`, `quarkos-health-notify`, `quarkos-wifi-notify` and `quarkos status` |
| Python tests | `python3 tests/test_recipes.py`, `python3 tests/test_tools.py`, `python3 tests/test_fetch_tools.py` | `quarkos tools` against a fake mise on a scratch home (what audit, policy and lock print, the exit status 1 the image build relies on, a refused lock put back), and `quarkos recipes` against fake sources (nothing is downloaded: the checks of a download, the pinned vendor key, install, `verify`, update and rollback, the Brave extensions), and `build_files/fetch-tools.py`: what it must refuse and how it lays files out |
| Walk of the control center | `mise run control-walk` | `quarkos-control` in a private tmux server against fake `nmcli`, `bluetoothctl`, `swaymsg`, `powerprofilesctl` and `wpctl` (`control/testdata`), printing the screen after each step |
| Installer demo | `mise run installer-demo` | the installer interface with fake disks and a simulated install |
| Image audit | `quarkos check audit --static` at the end of the build and on the pushed image, `quarkos check audit` on a running system | every promised setting ([Verification](/build/verification/)) |

The pipeline's `test-scripts` stage runs `tests/test_scripts.sh` and the Python tests. Every file in `tests/` starts with `test_`, and a test of a new program is a new `test_*` file that the stage starts. Go tests sit next to their code (`*_test.go`). [Pipeline](/build/pipeline/) lists the stages.

The installer's tests cover its answer rules, the disk parsing, every generated file, the order of the commands of a whole install with a recording runner, that no secret reaches the log or a command line, that a failed step unmounts and closes what it opened, the optional software (the commands in the chroot, the mounts undone, a missing network or a failing recipe not failing the install, and the recipe table against the recipe files of the image), that the installer refuses its own medium, and the whole interface driven by key presses against a fake backend.

A test of a bug is checked by putting the fault back: the test must fail.

## Run the real thing

Unit tests are not enough. Running the real binary finds bugs that fake programs hide, and a change to a program or to a screen is finished when it has been used on screen. Anything that cannot be checked in a container is tested in a virtual machine first.

## Testing an image in a virtual machine

Plymouth, the greeter, the boot console and SELinux in enforcing mode cannot be judged in a container. The image carries QEMU/KVM, OVMF and `swtpm`, so a built image can be booted on a quarkos machine.

1. Load the image into the root podman store. `bootc` needs it under `/var/lib/containers`:

   ```bash
   sudo podman build --build-arg IMAGE_VERSION=dev-test -t localhost/quarkos:dev -f Containerfile .
   ```

2. Install it to a sparse disk image with `bootc install to-disk --via-loopback`, run inside the image:

   ```bash
   truncate -s 40G disk.img
   sudo podman run --rm --privileged --pid=host --security-opt label=disable \
     -v /dev:/dev -v /var/lib/containers:/var/lib/containers -v "$PWD":/data \
     localhost/quarkos:dev bootc install to-disk --via-loopback /data/disk.img
   ```

3. Add a test user to the deployment. The image has no sshd, so a way in has to be put on the disk.
4. Boot the disk with `qemu-system-x86_64 -enable-kvm` and OVMF firmware. A monitor socket takes screenshots and key presses, and a serial console runs commands as root in the guest. Add `swtpm` for a TPM 2.0.
5. Run `quarkos check audit --root` in the guest and read the journal for denials and failures.

The installer ISO is tested the same way: an empty disk, the ISO attached as a USB stick, Secure Boot firmware with the Microsoft keys enrolled, and the installer driven through the monitor socket. Then the installed disk is booted and logged into ([The installer](/build/installer/)).

### What a virtual machine shows

Boot, the greeter, sway, SELinux denials, services, the audit, the installer flow, a USB device being blocked and allowed, Secure Boot on and off, and the disk unlock by the TPM. A changed Secure Boot state is made by booting with firmware variables that hold no keys. The software TPM keeps its state between boots, so a key sealed in the live installer is opened by the installed system on the same virtual machine.

### What it does not show

Real Wi-Fi and Bluetooth, camera and microphone calls, a hardware TPM and a vendor's firmware, Thunderbolt docks, suspend and resume, and the performance of a real CPU. A change that depends on these is checked on a machine with that hardware before it is relied on.
