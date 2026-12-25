---
title: "Decisions"
description: "What quarkos chose and why, what was tried and rejected, and what is still open."
---

This page says why the image is the way it is. Each entry gives the choice as it stands, a reason, and the alternative that was turned down when there was one. How a thing works is in the page it links to. The overall idea is in [What is quarkos](/start/what-is-quarkos/): one tool for each job, chosen once, with the rest removed.

## Base and updates

- **Fedora bootc, one image, updated as a unit.** The machine is replaced by the next image and never changed package by package, so a mix of old and new packages cannot happen. See [Updates](/use/updates/).
- **No package manager at runtime.** `dnf5`, its repositories and `rpm-ostree` layering are removed in the last build step. `rpm` stays, because the status box and the vulnerability scan read its database. What is not in the image is not on the machine, which makes the audit a complete list.
- **A rolling release with no Fedora number in the name.** The version is `YYYYMMDD.N`, and the image moves to the next Fedora when a person decides. A numbered release line is a support promise that one person cannot keep.
- **A release is a tag that a person cuts.** A push to `main` builds, scans and audits a candidate and releases nothing. The tag on `main` builds the release, and only after every gate has passed is the image signed and the tag `stable` moved. Machines follow `stable`. Releasing on every push made four releases in one day.
- **Updates are staged and never applied by themselves.** A timer runs `bootc upgrade` without `--apply` unless the connection is metered, and a notification says an image is waiting. The auto-apply timer is masked, so the machine never reboots on its own.
- **The installer writes only what belongs to one machine.** Kernel arguments that are the same for everybody live in the image, because bootc applies them at every update and so reaches machines installed earlier. A test fails if the installer passes any other.

## Where each program comes from

The rule: Fedora's package when it is close enough to upstream, the developer's release when it is not, the vendor's repository when the program exists only there. Anything from outside Fedora is verified before it goes into the image, or, for the software that is a recipe, before it is installed on the machine. See [Command-line tools](/build/tools/) and [Recipes](/use/recipes/).

- **Eight tools are Fedora packages:** atuin, btop, eza, fd, fzf, Helix, lazygit and ripgrep. They are at most a release or two behind.
- **Five come from their developers, verified at build time:** grype, betterleaks, age, starship and restic. Fedora lacks starship, and its grype and restic were behind, with old Go libraries that caused critical findings. The build checks a sigstore bundle or a PGP signature of the project, else the project's checksum list or the digest GitHub records, and fails if the check fails.
- **The VPN clients and the password manager command lines are recipes, not part of the image** (2026-12-20; `quarkos recipes` had been dropped on 2026-12-18 and came back). NetBird, Twingate, Tailscale and the 1Password, Bitwarden and Proton Pass command lines are installed on the machine from the developer, checked the way the developer allows (a pinned signature, or a checksum the developer publishes), and updated without an image build. A client that a service refuses one release behind should not wait for a build, and software that few people use and that holds credentials or network access is better chosen than shipped. A password manager can also install its official Brave extension, only when you say so. The image keeps only the repositories of Brave and mise and the libraries Twingate's daemon needs. See [Recipes](/use/recipes/).
- **Building our own RPMs was dropped.** A trial of twelve packages showed that vendored dependencies and Rust builds are more upkeep than one person should carry.
- **Languages and project tools are not in the image.** They come from mise, per user, pinned in a lock file, checked against a provenance policy, and installed only seven days after a release. The shipped list is four tools (kubectl, sofka, fnox and yq), and the audit fails if a runtime or linter is added. See [Developer tools](/security/developer-tools/).
- **The OS does not set up your home.** Starting files come from `/etc/skel` when the account is created and are yours afterwards. The colours are not copied at all: the themes are links into the image, so they cannot go stale. A login-time setup script was removed because it rewrote files the user owns.

## Boot and disk

- **GRUB is kept. systemd-boot was evaluated and is not used.** bootc supports it only on its composefs backend, not the ostree backend quarkos uses. Fedora's signed systemd-boot is not trusted by the stock shim, so it needs a shim of our own and an enrolled key, and bootupd stops updating the boot path. On the composefs layout `/etc` also came up unlabelled. See [Boot integrity](/build/boot-integrity/).
- **A sealed image is not used yet.** A signed unified kernel image with a verified root would close the weakness of an unencrypted `/boot`, but it exists only as unsigned test images and bootc marks the backend experimental.
- **LUKS2 with btrfs, and nothing else.** LVM and mdadm are removed. The root mounts with `compress=zstd:1,noatime`.
- **Three ways to unlock the disk:** a passphrase, the TPM and a PIN (recommended), or the TPM alone. The TPM is offered only with Secure Boot on, because a key sealed to a firmware without it protects nothing. The key is sealed to PCR 7 only, since kernel or boot loader measurements change at every update and would teach people to ignore the prompt. The mechanism is `systemd-cryptsetup` with the token systemd writes itself, so clevis and `tpm2-tools` are not installed. FIDO2 disk unlock was considered and dropped. See [Disk unlock](/security/disk-unlock/).
- **The initramfs is generic and slim.** It is part of the image, so it cannot be built per machine. About 280 drivers that are not needed to unlock and mount the root are left out, and they still load from the root file system. `erofs` is kept: composefs mounts the root through it, and the first slim initramfs did not boot without it.
- **No graphics driver in the initramfs.** The firmware alone is 25 MiB for `amdgpu` and about 100 MiB for `nouveau`, in an image that has to serve every machine. The real driver takes over after the unlock.
- **The image is trimmed of what no laptop runs, not of what is old.** An age limit (hardware of the last eight years) was weighed and saves about 10 MB, because most of the firmware is new. What goes instead, about 330 MB, is hardware that never sits in a laptop: 185 of the 245 Helix grammars (see below), the 32-bit QEMU emulator, the systemtap scripts of QEMU and the OVMF builds for AMD SEV, Intel TDX, IGVM, the stateless and qemuvars variants, microVM and the 4 MB qcow2 copies, and the firmware of access points, routers, phone chips, server network cards and ARM boards (`mt7996`, the Atheros IPQ, QCN and WCN3990 chips, Chelsio, `bnx2x`, DPAA2, Amlogic and a few more). The files are deleted in the same build step that installs them, so they cost nothing in the layers, and the RPM database still lists them. Kept on purpose: everything Bunk needs from QEMU (`qemu-system-x86_64`, `qemu-img`, the Secure Boot builds of OVMF and their variable stores, `swtpm`, `virtiofsd`), all the Wi-Fi, Bluetooth and graphics firmware of laptops, and the kernel modules (only 17 MB of them are blocked ones).
- **Helix keeps 60 grammars, not 245.** The list is `build_files/helix-grammars.txt`: shell, the system and git file types, C, C++, Go, Python, Rust, Lua, SQL, TOML, YAML, JSON, KDL, HCL, Markdown and the web languages. A grammar outside the list gives no highlighting and no error beyond Helix's note that the parser is missing. To get one back, add its name to the list and rebuild. The build stops when a name in the list is not in `helix-parsers` or when Helix cannot load Python, Rust, Go, shell, TOML, YAML, JSON, Markdown, HCL and SQL.
- **The open AMD and NVIDIA drivers and their firmware stay.** The proprietary NVIDIA driver is not offered and cannot be: it is an out-of-tree module, and the image loads only signed modules under lockdown.

## Desktop

- **sway, stock, Wayland only.** Xwayland is disabled and its package removed.
- **No program launcher.** Super+Return starts Brave, and the keys and the bar cover the programs that are used.
- **Alacritty, with no tmux and no terminal panes.** The terminal is Alacritty and sway does what tmux did for windows: tiles, stacking and tabs, with names for the workspaces ([Windows and workspaces](/use/windows/)). Persistent sessions were not used. kitty was the terminal for a while, for its own panes and tabs; sway does the same job for every program, not only for terminals.
- **No clipboard history.** What is copied would be stored on disk, passwords included.
- **Helix, with no vim or neovim.** The language servers are not in the image: Helix has only the client, and the servers belong to projects.
- **One browser, confined.** Brave Origin runs in its own SELinux domain with a managed policy. It reads and writes `~/inbox` and cannot read `~/data`, `~/.ssh` or `~/.gnupg`, or write any startup file. Its theme is a managed extension that the theme switch swaps after asking for the administrator password. The `BrowserThemeColor` seed policy was tried and rejected: it gives a salmon frame that stays light in dark mode. See [Browser](/security/browser/).
- **Our own login, lock screen and file chooser.** The greeter and gtklock share one card. The file chooser is a portal backend of our own, because GTK has no setting to open on a typed path without a sidebar.
- **No GNOME, no Flatpak, no toolbox.** An earlier GNOME image is history. Each of these is a large set of packages and services.
- **No other locales, man pages or documentation in the image.** The manuals are read online.
- **One control center in the terminal.** `quarkos-control` drives Wi-Fi, sound, the firewall, power and the rest through tools the system already has, with no new daemon. Its traffic view reads `ss` and `resolvectl monitor`, not eBPF: UDP has no speed and very short connections can be missed, and in exchange there is no compiler in the build and no new SELinux domain. See [Control](/use/control/).

## Network, DNS and time

- **iwd, with NetworkManager in front.** iwd is a much smaller daemon than wpa_supplicant, and WPA2 and WPA3 personal are all that is needed. It has its own SELinux domain because it needs AF_ALG sockets, and it gives each network its own stable MAC address. Enterprise Wi-Fi is set in an iwd network file.
- **nftables only, no firewalld.** One table, `inet quarkos`, with your own rules as one file each in a folder it includes.
- **DNS over TLS, strict, with no plain fallback.** Resolution goes to Cloudflare's family servers (`1.1.1.3`, which also block adult content) and moves to Quad9 only when they fail. A network's own servers are asked only for the names that network claims. A captive portal needs `quarkos system dns off` for a while. See [Network](/security/network/).
- **Time over NTS from three sources:** Cloudflare, PTB and time.nl, of which at least two must agree. One source has nothing to cross-check, and plain NTP is not authenticated.
- **The crypto policy is `FUTURE:RSA2048`.** `FUTURE` alone refuses the 2048-bit RSA keys of quay.io, the firmware update service and NetBird.
- **No VPN daemon is exposed.** A VPN client installed as a recipe runs idle until you log in, and peers cannot reach services on the machine unless a rule says so.
- **No modem stack.** ModemManager, `NetworkManager-wwan`, libqmi, libmbim, the modem firmware and the unlock scripts are removed, and the phone is the gateway as a Wi-Fi hotspot. NetworkManager's Bluetooth plugin required the WWAN one and went with it. Bluetooth audio, mice and keyboards are unaffected.

## Hardening

The full list is in [Hardening](/security/hardening/) and the [overview](/security/overview/). The rule is that what is not needed is off and what cannot be turned off is confined.

- **Kernel arguments and sysctls follow secureblue, minus what costs speed or features.** SMT stays on. `lockdown=integrity` is used, not `confidentiality`, which made systemd's BPF filesystem restriction fail at every boot and disables tracing. `io_uring` is off, `ptrace_scope` is 1 and core dumps are off.
- **738 modules are blocked, and a few are allowed on purpose:** squashfs and udf (AppImages and ISO payloads), Thunderbolt, Bluetooth, and the 9p family. 9p is the file-sharing transport of QEMU and Incus virtual machines, and virtiofs is the alternative, so it stays open until nothing is known to use it. The list is changed in `scripts/gen-modprobe-blacklist.py`, not in its output.
- **No setuid or setgid file under `/usr`, with one exception.** `sudo`, `su`, `pkexec`, `chsh` and `chfn` are gone, and administration is `run0` through polkit, with `sudo` as an alias for it. `fusermount3` and `unix_chkpwd` carry a file capability, and polkit's helper starts from a socket. `qemu-bridge-helper` keeps its bit, because bridged networking for virtual machines needs it and it only attaches devices to bridges `/etc/qemu/bridge.conf` lists.
- **USBGuard blocks what is new.** Devices present at the first start, built-in devices and mass storage are allowed, and anything else is blocked with a notification. `usbcore.authorized_default` is not used, because it would also leave an external keyboard unauthorized while the disk passphrase is asked. The notifier packages are not installed because they pull in libraries that were removed on purpose, and a small user service shows the notification. See [USBGuard](/security/usbguard/).
- **Six SELinux modules.** They refuse AF_ALG, CAN, XDP and MCTP sockets to everybody except `bluetooth_t` and `iwd_t`, refuse user namespaces to unconfined programs, refuse execution of anything in `~/inbox` (a label rule that does the job of a `noexec` mount, which needs a partition of its own), define the Brave domain and the viewer domain (the same browser with no network and `~/inbox` read only, for `quarkos view`; `bwrap` would need user namespaces, which F3 takes away from your programs). Your own programs that need a user namespace (`bwrap`, `unshare`, Electron) fail by design. Two rules give `unconfined_service_t` and `initrc_t` the `mac_admin` capability, so an update that adds a SELinux type does not fail. The session itself is still `unconfined_t`, and `staff_u` is not used until its risks are tested. See [SELinux](/security/selinux/).
- **hardened_malloc is not used.** It turns heap bugs into crashes, and it works. It also made a Node benchmark about 25 to 30 percent slower in its default variant and 10 to 20 percent in the light one, on a system whose daily work is Node, Python and Go tools. There is no build script for it in the repository.
- **No fingerprint stack.** A fingerprint cannot be changed, can be lifted or forged, and would skip the long-password rule. The second factor is a hardware security key.
- **The YubiKey tools stay.** `ykman` has no source outside Fedora's package, nothing else depends on it, and FIDO2 keys of any brand work with or without it.
- **Services are sandboxed, and a score is enforced.** Nine have a drop-in that lowers their `systemd-analyze security` score, and the audit fails if one goes above 7.0. `geoclue`, `fstrim`, `emergency` and `rescue` are masked.
- **The audit is the contract.** `quarkos check audit` checks every setting named here, in the build, in the pipeline and on a booted system. A promise that is not in the audit is not a promise.

## Pipeline and releases

- **One script per stage, and the workflow only orders them.** `ci/run.sh STAGE` is the same on GitHub and on a developer's machine, and `mise run verify` runs the quick stages in the same container. A red box in a run names the stage. See [Pipeline](/build/pipeline/) and [Building](/build/building/).
- **The image is a candidate until every gate has passed.** The build pushes only `sha-<commit>`. Scan and audit run on that digest, and the release stage signs it and then moves `stable`.
- **The vulnerability gate fails on a Critical finding that has a fix, and on a High one in a Fedora package.** Accepted findings are listed one by one in `ci/policy/grype.yaml` with the package, a reason and a review date. A line that no longer matches is printed as stale and deleted. Go libraries inside a tool (age, restic) are accepted where the vulnerable code is not called, belongs to a feature that is off by default, or has no fix in the tool's newest release, and the review date for all of them is no later than 2027-01-15. For the programs that come from their developers the scan checks the first of these with govulncheck on the binary, and fails when an accepted finding turns out to be called. [Known findings of the image](/security/image-findings/) lists every accepted finding with its reason.
- **The kernel findings were reviewed one by one.** grype matches the kernel by NVD version ranges, mostly with no upper bound. Of 67 matches, 60 are fixed in 6.7.12 or earlier, not affected, in a blocked module or not in Fedora's kernel, and each is listed with a reason. Two guards fail the gate if the kernel is older than 6.7.12 or if `smc`, `rose` or `jfs` stops being blocked. The seven that are real or open upstream stay visible.
- **A release must be 5 days old before anything uses it, and a tool without a proof needs a written reason.** One number in `ci/policy/release-age.toml` is the age for the five tools of the image, the pipeline's tools in `mise.toml` and the Dependabot cooldown, and checks fail when one of them disagrees (a pipeline tool younger than that needs a reason in the same file). Most attacks on a package registry that were studied were found within days, many within hours, and neither a checksum nor a signature helps when the project's own release is the thing that was poisoned. 5 days sits between Dependabot's default of 3 and the usual advice of 7. The five tools of the image lag their newest release by up to that long, which costs betterleaks new rules and nothing for grype, whose database comes separately. Every pipeline tool in `mise.lock` has a recorded proof of who built it (a GitHub attestation or a signature), or a line in `ci/policy/tool-provenance.toml` with the reason there is none: grype, syft, shfmt and typos come through mise's `github:` backend for that reason. See [Command-line tools](/build/tools/#minimum-age) and [Tools and containers](/build/pipeline/#tools-and-containers).
- **Signatures are cosign v2.** A machine's `policy.json` rejects everything by default and accepts one repository only with the project's signature, plus local archives. cosign v3 writes a bundle that containers/image cannot read, so v2 stays pinned.
- **The base image is not pinned by digest.** The weekly build takes the current base, and `base-watch` only reports a new Fedora release to a person.

## Development rules

- **Comments are plain sentences, at most 100 characters wide, and say why.** No banners, no decoration, no em-dashes anywhere. The lint stage checks width and banners.
- **Tests are named `test_*`** and live in `tests/`, and Go tests sit next to their code. A change of behavior changes every page that covers it in the same commit.
- **Generated files come from their generators.** A theme file in `design/themes` is turned by the palette engine and the generators into every theme file, the wallpapers and the docs theme, and the module blacklist has its own script. A generated file is never edited by hand. See [Identity](/design/identity/).
- **Nothing untested goes into the image.** An uncertain item waits with the test that decides it.

## Open items

- Do `rp_filter=1`, `arp_ignore` and `arp_filter` break routed traffic through a NetBird or Tailscale peer, Twingate or podman bridges? The safe half of the network sysctls (no redirects, loose `rp_filter`, `log_martians`, `bpf_jit_harden`) is applied; strict `rp_filter` and the ARP settings wait for the answer.
- What does strict IOMMU (`intel_iommu=on`, `iommu.strict=1`) cost in disk speed, suspend and resume, docks and displays?
- Does a NetworkManager service sandbox work with Wi-Fi, rfkill, a shared-mode hotspot and the VPN clients? It works with wired and WireGuard connections and is not in the image.
- Does the installer's Wi-Fi page work with a hidden network, WPA3 and enterprise networks?
- Do NetBird, Twingate and Tailscale, installed as recipes, start and connect on a booted image of the current build, and does none claim `~.` and bypass DNS over TLS?
- Does a machine on real hardware, switched to the registry image of a full release, verify the signature and stage the next image by itself? The pipeline's `vmupdate` stage tests exactly this in a virtual machine on every release.
- Does a firmware update of the Secure Boot databases change PCR 7 as the TPM documentation says, with `quarkos system disk enroll` as the only repair?
- Does `bootloader-update.service` pass once the firmware's signature database has the 2023 Microsoft certificate?
- Does a machine whose firmware offers only a low-resolution framebuffer show something readable at boot without a graphics driver in the initramfs? It is decided that none is added, for any vendor (see Boot and disk); this waits for a hardware observation, and `amdgpu` would be the candidate.
- Does a recent NVIDIA card need a Vulkan driver, and is a second GPU powered down when idle?
- Can a signed unified kernel image with a verified composefs root replace the current boot chain once Fedora signs such images, and which file systems does it need?
- Can the release key be reached by someone other than you? Release tags can only be created by a repository admin and can no longer be moved or deleted (two rulesets on GitHub), the stage refuses a commit that is not on `main` before it uses the key, and the environment `release` waits for your approval. What is left: the approval is yours alone (`prevent_self_review` is off, because a second person is needed to turn it on), and the job runs the workflow of the tagged commit, so a second reviewer is the only thing that would stop you from approving a tag that was made carelessly. It needs a second account.

### The icon

The icon is three particles (a quark) in the accent, the second accent and the text colour, with no tile or background, in a drawing for dark grounds and one for light grounds. It was chosen on 2026-12-22 from eight drawings, for now: it has no letter and keeps its shape at 16 px. The other one kept is a Q whose tail is the accent circle of the wordmark, closer to what a distribution logo usually looks like. The decision stays open until the icon has been seen on a real machine, in the tab bar, the login screen and the system tray.

<div class="q-brand">
  <img src="/monogram-sand.svg" alt="The icon in use: three particles" class="q-brand-dark" width="96" height="96">
  <img src="/monogram-ink.svg" alt="The icon in use: three particles" class="q-brand-light" width="96" height="96">
  <img src="/icon-option-f-sand.svg" alt="The other candidate: a Q with a round tail" class="q-brand-dark" width="96" height="96">
  <img src="/icon-option-f-ink.svg" alt="The other candidate: a Q with a round tail" class="q-brand-light" width="96" height="96">
</div>
