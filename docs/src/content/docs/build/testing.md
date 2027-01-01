---
title: "Testing"
description: "The test suites, what each covers, and how to test a built image in a virtual machine."
---

Tests have three jobs: pin the behaviour of the programs the image ships, show that the image does what it promises, and show that it boots and works. The first two run in the pipeline. The third needs a virtual machine.

## Test suites

| Suite | Run with | What it covers |
|---|---|---|
| Go unit tests | `mise run control-test`, `mise run installer-test` | `quarkos-control` (`control/`) and the installer (`installer/`): gofmt, `go vet` and `go test`. The pipeline runs the `test-go` stage |
| Script tests | `mise run script-test` (`tests/test_scripts.sh`, `tests/test_programs.sh`) | the shell programs of the image against fake programs and fake folders, without touching the machine: `/usr/libexec/quarkos/idle`, the dim and undim steps, `quarkos-os-status`, `quarkos-update-notify`, `/usr/libexec/quarkos/osd`, `quarkos-battery-notify`, `quarkos-health-notify`, `quarkos-wifi-notify` and `quarkos status`, and in the second file the console font, the scale of the laptop panel, the first USBGuard rules, the Brave theme helper, the theme pictures, the login screen and the sway session, the traffic collector, the units of the add-ons and the collector of the status. `tests/test_portal_filechooser.py` tests the file chooser portal against a fake GTK: what a request turns into and what the answer holds |
| Python tests | `python3 tests/test_addons.py`, `python3 tests/test_tools.py`, `python3 tests/test_fetch_tools.py` | `quarkos tools` against a fake mise on a scratch home (what audit, policy and lock print, the exit status 1 the image build relies on, a refused lock put back), and `quarkos addons` against fake sources (nothing is downloaded: the checks of a download, the pinned vendor key, install, `verify`, update and rollback, the Brave extensions), and `build_files/fetch-tools.py`: what it must refuse and how it lays files out |
| Walk of the control center | `mise run control-walk` | `quarkos-control` in a private tmux server against fake `nmcli`, `bluetoothctl`, `swaymsg`, `powerprofilesctl` and `wpctl` (`control/testdata`), printing the screen after each step |
| Installer demo | `mise run installer-demo` | the installer interface with fake disks and a simulated install |
| Image audit | `quarkos check audit --static` at the end of the build and on the pushed image, `quarkos check audit` on a running system | every promised setting ([Verification](/build/verification/)) |

The pipeline's `test-scripts` stage runs `tests/test_scripts.sh`, `tests/test_programs.sh` and the Python tests. Every file in `tests/` starts with `test_`, and a test of a new program is a new `test_*` file that the stage starts. Go tests sit next to their code (`*_test.go`). [Pipeline](/build/pipeline/) lists the stages.

The installer's tests cover its answer rules, the disk parsing, every generated file, the order of the commands of a whole install with a recording runner, that no secret reaches the log or a command line, that a failed step unmounts and closes what it opened, the optional software (the commands in the chroot, the mounts undone, a missing network or a failing add-on not failing the install, and the add-on table against the add-on files of the image), that the installer refuses its own medium, and the whole interface driven by key presses against a fake backend.

A test of a bug is checked by putting the fault back: the test must fail.

## Run the real thing

Unit tests are not enough. Running the real binary finds bugs that fake programs hide, and a change to a program or to a screen is finished when it has been used on screen. Anything that cannot be checked in a container is tested in a virtual machine first.

## The add-ons on booted machines

The `vmaddons` stage (`ci/stages/vmaddons.sh`) runs `ci/vm/run_addons.py` four times, one job each. The software comes from the vendors, and a vendor server that does not answer is a note. No account is signed in, so no VPN connects.

| plan | what it does |
|---|---|
| `all` | installs every add-on of the image under test; runs each program as an ordinary user; logs in at the greeter and starts the 1Password app; reboots; makes each install look older and updates it; makes an update that does not start and checks that it is undone and not retried; removes everything and looks for leftovers |
| `package` | serves [the add-ons package](/use/addons/#the-add-ons-package) from a local registry, signed with a throwaway key: a new add-on arrives and installs; an unsigned, a wrongly signed and an older package are refused; a change to what runs as root waits for a manual update; a removed add-on stays installed; one that needs a newer quarkos is refused |
| `upgrade-stable`, `upgrade-testing` | installs the release of that tag, and its add-ons and one of your own, then upgrades to the image under test with `bootc switch`, checks that all of it still works, rolls back and checks again |

Each plan fails on a check that fails, on an SELinux denial, and on a phase that does not finish. To run one on a machine with KVM: `IMAGE_REF=ghcr.io/htcosta/quarkos@sha256:... ADDONS_PLAN=all bash ci/stages/vmaddons.sh`. The results are in `vm-out-addons/`.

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

The installer ISO is tested the same way: an empty disk, the ISO attached as a USB stick on an xHCI controller (the firmware boots the GPT of the ISO, as from a stick written with `dd`; one of the six cases attaches it as a CD instead, to test the boot record), Secure Boot firmware with the Microsoft keys enrolled, and the installer driven through the monitor socket. Then the installed disk is booted and logged into ([The installer](/build/installer/)).

### The same test in the pipeline

The `vmtest` stage (`ci/stages/vmtest.sh`) does steps 1 to 5 above on every build of `main` and of a release tag, with the image that the build job just pushed, by its digest. It runs on the GitHub runner's own system and not in a Wolfi container, because it needs KVM and root (and, from the next phase, `swtpm`, which Wolfi does not have). It holds no secret.

Phase 1 is the plainest case: `bootc install` writes the image to an unencrypted btrfs disk, and the machine boots with Secure Boot on (OVMF with the Microsoft keys). The disk is not the one that the installer makes, so the unlock methods and the installer itself are not tested yet.

- **What is added to the image.** A thin overlay (`ci/vm/overlay`) on top of the exact image: a login with a root shell on the serial port, which announces itself with `@@VMTEST-UP@@`, and the kernel console on that port. Nothing else. The image has no sshd and no test account, and bootc labels these files for SELinux when it deploys them. The harness types nothing on the serial port before that marker, because the firmware and GRUB read keys from every console that QEMU has: typing early put the first versions of the test into GRUB's boot entry editor.
- **How the boot time is measured.** A screenshot of the machine's screen is taken all the time from the start. The time to the login screen is when the screen settled into the picture that it still shows once the system is running. `systemd-analyze` and the clock of the guest (greetd active, systemd settled) are recorded next to it, and the time from the `poweroff` command to the machine being gone.
- **What is recorded** (`metrics.json`, the page `report.md` that is also the job summary, and the raw output in `sections/`): the kernel, the number of packages and the list, memory after boot and after a minute of rest, processes, open files, the size of `/usr`, listening sockets, setuid files, enabled and failed units, loaded modules, SELinux (enforced denials, and the ones of permissive domains, which are logged and allowed), Secure Boot and kernel lockdown, the errors and warnings of the journal, DNS, `systemd-analyze security`, and the whole output of `quarkos check audit`.
- **What fails it.** Only what is certain: no shell on the console, greetd not active, systemd not settling, `quarkos check audit` with a FAIL or without a result, and the routing of names: `ci/vm/dns-routing-check.sh` makes two dummy links with a fake DNS server each, one that plays a network (a default route with its own search domain) and one that plays a VPN client, and a name that nobody claims must be answered by the DoT servers, a name of the network's domain by the network, a name of the VPN's domain by the VPN. The rest is listed under "To look at" for a person to read.
- **What the installed system lets update it.** On the booted machine `bootc switch` is asked to update to three things, with the policy that the image ships (reject everything, accept `ghcr.io/htcosta/quarkos` only when signed with the quarkos key, `/etc/containers/policy.json`): an **unsigned image of the quarkos repository** (the candidate itself), which has to be rejected; an **image of another registry** (a Fedora bootc image from quay.io), which has to be rejected; and the signed **`stable`** image, the one that machines follow, which has to be accepted and staged, with the staged digest the one that `stable` has now. The first two failing to be rejected, or `stable` being rejected (the key in this image does not verify the signature of the image that machines follow: a change of key needs a release that carries both keys first), fails the build. A registry that cannot be reached is a note, because it says nothing about the policy. The staged `stable` is not booted there: the upgrade itself, with a reboot and a rollback, is the `vmupdate` job below.
- **What it keeps.** The artifact `vmtest-out` (the report, the metrics, the serial log, and every screen that changed) is kept for 90 days.

The times come from a virtual machine on a shared runner: compare them with the same numbers of an earlier build and not with a real computer.

To run it on a machine with KVM, podman, QEMU and OVMF: `IMAGE_REF=ghcr.io/htcosta/quarkos@sha256:... bash ci/stages/vmtest.sh`. The results are in `vm-out/`. The parts that need no machine are tested by `tests/test_vm_lib.py`.

### The installer in the pipeline

The `vminstall` stage (`ci/stages/vminstall.sh`) installs the candidate the way a person does, and runs six times in parallel, one for each case of the table below. It builds an installer ISO from the candidate with `installer/build-iso.sh`, boots it in QEMU with Secure Boot on, runs the real `quarkos-install --answers` from an answers file, powers off, and boots the installed disk without the ISO. The installed machine is then measured exactly as in the `vmtest` stage above, with the report on top of it. Like `vmtest` it runs on the runner's own system and holds no secret.

| case | what it shows |
|---|---|
| passphrase, Secure Boot on | the plain case: the installer, an encrypted disk, the passphrase typed at the prompt |
| TPM only, Secure Boot on | the key sealed to the TPM comes out by itself, and the time to the login screen is the boot time of this way |
| TPM and PIN, Secure Boot on | the TPM asks for the PIN, which is typed at the prompt |
| passphrase, Secure Boot off | the machine without Secure Boot still installs and boots |
| TPM only, Secure Boot off | **a negative test**: the installer has to refuse, and say why, before it writes anything: the key would be sealed to nothing |
| passphrase, through the interface | the installer **without an answers file**: its pages typed on the console keyboard, and the disk unlocked with the recovery key that the last page shows |

The two TPM cases with Secure Boot on have a second boot: the same disk and the same virtual TPM, started on firmware **without** Secure Boot. The key that was sealed to the TPM must not come out. The disk has to ask for a passphrase (a PIN first, in the PIN way), and the passphrase has to unlock it, because it is the key that is always there. If the TPM releases the key, or the passphrase does not work, the stage fails. These are the properties that the TPM way is chosen for.

What differs from a release, and nothing else: the payload of the ISO is the candidate with the test overlay of `ci/vm/overlay` (a serial console with a root shell), so it is not the signed image, and the live system of the ISO has the same serial console. `installer/build-iso.sh` has two hooks for it, `ISO_EXTRA_CMDLINE` and `LIVE_EXTRA_FILES`, which a release never sets. The harness types nothing on a console before the guest says it is up, except at a prompt of the initrd for a passphrase or a PIN, which comes long after the firmware.

The secrets are made for each run (`secrets.token_urlsafe`) and protect the disk of a machine that is thrown away. The virtual TPM (`swtpm`) keeps its state in a folder: when the machine that used it is gone `swtpm` ends too, so the boot of the installed disk gets a new `swtpm` on the same folder, which is what a real TPM is.

The artifacts `vminstall-out-<unlock>-sb<on|off>` hold the report, the log of the installer, the serial logs of every machine, the screen of the installer's first page and every screen that changed. They are kept for 90 days.

To run it where there is KVM, podman, skopeo, Go, `swtpm`, QEMU and OVMF: `IMAGE_REF=ghcr.io/htcosta/quarkos@sha256:... UNLOCK=tpm SECURE_BOOT=on bash ci/stages/vminstall.sh`. The results are in `vm-out-install/`; the ISO and the disk are in `/mnt/vmwork` (`VM_WORK`), about 8 GB.

### The interface in the pipeline

The sixth installer case does not use an answers file. `ci/vm/walk.py` types on the keyboard of the machine, at the console of the live system, the way a person uses `quarkos-install`: the welcome page, the keyboard, the disk, the account, the passphrase, the recovery key, the name, the time zone, the network, DNS, time, the optional software (the add-ons, which the walk skips with nothing ticked, so the test does not depend on the vendors' sites), and the summary, which asks for the name of the disk to be typed. What is on the screen is read from the text of the first console (`/dev/vcs1`, from the root shell on the serial console), and a page is told by its body, which the installer's own tests (`installer/internal/ui/ui_test.go`) also look for. The list of steps on the left names every step on every page, so it is taken out first, and a page whose name is in the welcome page's list of topics is not mistaken for it (`tests/test_vm_session.py`). A page that comes twice in a row has refused an answer, and the walk stops there with the screen.

A screenshot of every page is kept in `installer-pages/`, which is also how a change of the theme of the installer is looked at. The last page shows the recovery key once: the walk reads it and unlocks the installed disk **with it**, so a recovery key that does not work fails the build. This is also the path that tests the typed confirmation of the disk's name.

### The upgrade in the pipeline

The `vmupdate` job (`ci/stages/vmupdate.sh`, `ci/vm/run_update.py`) tests the upgrade of an installed system the way it happens to a person, and the attack that the signature policy is there for: a registry whose tag is moved to an image that it should not serve.

The stage makes five images from the candidate, which differ only by a marker file of the test overlay (`/usr/share/quarkos/vmtest-mark`): **A**, the system that is installed; **B**, the upgrade that has to be accepted (signed with the throwaway *stable* key); **C**, one that has to be rejected because it is unsigned; **D**, one that has to be rejected because it is signed with a key that nothing trusts; **E**, signed with the throwaway *testing* key only. A small registry on the runner (`distribution`, pinned by digest) holds them, and three throwaway key pairs are made for the run with cosign 2.5.3, the version that the release uses; they never leave the runner. The installer puts the machine on image A with the answers file saying that it follows the tag `stable` of that registry, like a machine follows `stable`. In the machine, the scopes of the registry are a **copy of the container policy of the image under test** (`/etc/containers/policy.json`), with the registry and the keys of the test in place of the real ones, so that what is tested is the structure that ships: one key for the repository (and so for the tag `stable`), the stable key or the testing key for the tag `testing`. Then, in the virtual machine:

1. `bootc upgrade` when nothing changed finds nothing to stage.
2. The operator (the test, on the host) moves `stable` to **C**: `bootc upgrade` must be rejected by the policy ("A signature was required, but no signature exists").
3. `stable` moves to **D**: it must be rejected ("cryptographic signature verification failed").
4. `stable` moves to **E**, signed only with the testing key: it must be rejected too. This is what keeps the testing key from being able to reach machines that follow `stable`.
5. `stable` moves to **B**: `bootc upgrade` must stage it, with the digest of B.
6. The machine reboots, the passphrase is typed at the prompt, and it has to be B (the marker), with A as the rollback, and settle (`systemctl is-system-running`). A screenshot of the login screen of the upgraded system is kept.
7. `bootc rollback`, another reboot, and it has to be A again.
8. On A, the machine follows the tag `testing` with `bootc switch`, as `quarkos update channel testing` does: with `testing` on **C** and on **D** the switch is rejected; on **E** (testing key) it is staged, coming from `testing`. Following `testing` now, the next image of that tag is **B** (stable key), and `bootc upgrade` stages it (a second switch to the same tag does not pull again).

The report shows, for every rejection, the first line that bootc said, so that a rejection for the wrong reason can be seen (an image that is rejected because nothing at all is signed is not the same as one that is rejected for its key). Only for this test the machine gets a scope for the test registry and the test key in its container policy (`/etc/containers/policy.json`), written by a script inside the machine; every entry that the image ships is left as it is, and `tests/test_vm_update.py` runs that script on the real `policy.json` and compares. The `stable` check of the `vmtest` job is the other half: it is the production key against the production image.

### The session in the pipeline

One of the five installer cases (TPM only, Secure Boot on) goes on after the boot: `ci/vm/session.py` logs in at the greeter by typing the user name and the password on the virtual keyboard, and then does what a person would do. **What it tests is read from the image**: it takes `/usr/share/quarkos/sway/config` of the machine, resolves its `set` variables, and takes every `bindsym ... exec ...` outside the modes. A change of terminal, a new key or a change of colour needs no change in the test, and `tests/test_vm_session.py` parses the config that is in the repository on every build, so a config that the test no longer understands fails there, not on a runner.

| binding of the config | what is expected |
|---|---|
| a terminal (kitty, alacritty, foot, wezterm or `xdg-terminal-exec`), the browser, `quarkos-control` | a window opens within 45 s (120 s for the browser, which starts slowly without a graphics card); it is photographed and closed |
| the lock (`quarkos lock`) | the screen locks, and unlocks with the account's password typed on the keyboard |
| `quarkos screenshot screen` | a file appears in `~/inbox/screenshots` |
| `quarkos theme`, the `osd` program, the screenshot modes that need a selection | not pressed, and the report says why |
| anything else | pressed and photographed, not judged |

The keys are real: they go through QEMU's keyboard, are interpreted by sway, and sway's own IPC (`swaymsg`, asked by the root shell on the serial console, as the user) says what happened. waybar and mako must be running after the login. After the keys the screen is locked four times more, and the password must still unlock it after its only monitor drops out and comes back, after either of two monitors is unplugged, and after the locker is killed ([the lock screen](/build/lock-screen/#monitors-that-come-and-go)). A probe tries what the [browser's domains](/security/browser-confinement/#how-it-is-tested) can reach in the session. Then one sequence for each of the three window operations that sway 1.12 crashed on ([sway with crash fixes](/build/building/#sway-with-crash-fixes)) is sent over `swaymsg`, and sway must take every command and still be there. The verdict fails when the session does not start after the password, when a launcher opens no window, when the lock does not lock or does not unlock, when the screenshot key makes no file, or when sway ends. The report has a table of the steps with the time of each, and the folder `session/` of the artifact holds a screenshot of every step. Memory with the session open and the errors of the user's journal are in the report.

### The soak in the pipeline

The `vmsoak` job (`ci/stages/vminstall.sh` with `SOAK_MINUTES`) installs the image with the TPM, logs in, runs the session test above, and then **uses the session at random for three hours**. It runs on a release tag, on the Monday build and when it is started by hand (the manual run of the pipeline has an input, `soak_minutes`, for a shorter one, and `soak_seed` to replay the exact actions of a run that failed). The release waits for it. The repository variable `SOAK_MINUTES` shortens it for a candidate that cannot wait three hours: remove it again afterwards, and do not promote such a candidate to `stable`. It holds no secret.

- **The actions are those of the image.** `ci/vm/soak.py` reads the same sway config as the session test and picks, from a random generator with a seed, among every key that does not leave the session or enter a mode (focus, move, split, layout, workspaces, floating, fullscreen), the launchers (a terminal, the browser, the control center, the session menu: something is typed in each, a command in a terminal, an address in the browser, the arrow keys in the control center), the key that closes a window and the screenshot key. A browser that is already open takes a second start itself, like any single-instance program, and that is not an error. About every 25 minutes the lock is used and unlocked with the password. The seed is in the report (it is the number of the run by default), and the same seed gives the same actions, so a run that failed is replayed exactly by passing its seed as `soak_seed`. Nothing is typed that the machine would act on beyond the session: the keys that exit sway or switch to a mode are left out.
- **The machine is watched.** Every minute `ci/vm/guest-health.sh` samples whether sway, waybar, mako and greetd run, the memory that is available, the memory of sway, the browser and the terminals, the open files of sway, the processes and zombies, the units that failed, the lines of the kernel that say BUG, oops, out of memory, hung task or lockup, the errors in the journal, the coredumps by program and the use of `/var`. Every five minutes a screenshot is taken.
- **What fails it** is only what is certain: sway, waybar, mako or greetd gone, a kernel BUG or an out of memory kill, a unit that failed during the soak, less than 200 MB of memory available, a coredump of a program of the session (a coredump of a browser's renderer is a note), the lock that does not unlock, or the test itself stopping. A trend (memory that falls by more than 50 MB an hour, over a soak of at least 30 minutes, or sway's memory or open files that triple) is listed under "To look at" for a person to read.
- **The machine stays on the image that is tested.** The installed system checks for a newer image three minutes after the start and stages it (see [Updates](/use/updates/)). A staged image is the one that the next boot uses, and it is the image that the machine follows and not the one under test, so the test stops `quarkos-os-status.timer` after the login. The update path is tested on its own.
- **When the compositor dies** the harness writes `soak/death-capture.txt`: the dying journal (sway's own stderr, piped to the journal under `quarkos-session`, which is where a crash names itself) and the crash backtrace from `coredumpctl`. The shipped image discards core dumps on purpose (see [Hardening](/security/hardening/)), so the soak turns them back on for the run only: a live change on the throwaway test machine, after `quarkos check audit` has already run (so the image and its audit are untouched), that unmasks `systemd-coredump` (installed, only masked) and points `kernel.core_pattern` back at it. One setting is made earlier, before the login: `fs.suid_dumpable=2`. sway has a file capability, so the kernel writes no core of it otherwise, and it decides that when sway starts. `coredumpctl info` then prints the stack with libdw, no debugger added to the image, and debuginfod fills in symbols over the network when it is reachable.
- **After the soak** the machine is shut down and the same disk is started once more on firmware **without** Secure Boot, as in the other TPM cases: the TPM must refuse and the passphrase must unlock it, now after hours of use.
- **What it keeps** (the artifact `vmsoak-out`, 90 days): the report with the numbers and the table of the machine every 15 minutes, `soak/timeseries.jsonl` (every sample), `soak/actions.log` (every action, with its time), `soak/shots/` (a screenshot every five minutes), `soak/death-capture.txt` when a core program died, and, when a launcher opens no window, `soak/diagnostic-*.txt` with the processes, the journal and the workspaces at that moment.

### What a virtual machine shows

Boot, the greeter, sway, SELinux denials, services, the audit, the installer flow, a USB device being blocked and allowed, Secure Boot on and off, and the disk unlock by the TPM. A changed Secure Boot state is made by booting with firmware variables that hold no keys. The software TPM keeps its state between boots, so a key sealed in the live installer is opened by the installed system on the same virtual machine.

### What it does not show

Real Wi-Fi and Bluetooth, camera and microphone calls, a hardware TPM and a vendor's firmware, Thunderbolt docks, suspend and resume, and the performance of a real CPU. A change that depends on these is checked on a machine with that hardware before it is relied on.
