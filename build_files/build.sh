#!/bin/bash

set -ouex pipefail

# Trim the Fedora bootc base down to what a laptop workstation needs. This runs first so a removal
# can never take a package installed below with it; anything still required gets pulled back in.

# Firmware for hardware the image does not support: Broadcom, NXP and TI radios and the NPU. The
# linux-firmware main package STAYS: besides misc firmware it holds what laptops need that no
# vendor subpackage has (TI TAS2781 speaker amplifiers, the SDCA/SoundWire audio
# firmware of newer models, the LENOVO directory, Realtek NIC firmware for docks and USB ethernet,
# card readers). Everything else the hardware needs is named explicitly in the hardware block below.
# Never remove the linux-firmware metapackage: dnf then auto-removes every firmware subpackage
# nothing else needs.
# AMD and NVIDIA graphics are supported, so amd-gpu-firmware (amdgpu),
# nvidia-gpu-firmware (nouveau with the GSP firmware) and amd-ucode-firmware (AMD CPU microcode, a
# security item) are KEPT: they were removed here while the image was only for Intel machines. Not
# tested on that hardware yet, see docs/src/content/docs/start/install.md and the proposal in
# docs/src/content/docs/decisions.md.
dnf5 remove -y \
    brcmfmac-firmware nxpwireless-firmware tiwilink-firmware intel-npu-firmware

# Emulation, directory services, network filesystems, TPM disk unlock
dnf5 remove -y \
    'qemu-user-static*' 'sssd*' adcli adcli-selinux gssproxy rpcbind \
    nfs-utils nfs-client-utils nfs-common-utils nfsv3-client-utils nfsv4-client-utils \
    clevis clevis-dracut clevis-luks clevis-pin-tpm2 clevis-systemd luksmeta tpm2-tools

# No LVM and no software RAID (G4): the installer (installer/) lays the disk out as LUKS + btrfs, so
# neither is used, and their udev rules would run lvm and mdadm on any disk with such metadata that
# is plugged in. mdadm is removed without its dependents: libblockdev-mdraid and udisks2 (the USB
# automounter) list it as a requirement but only call it for an actual RAID. device-mapper itself
# stays, LUKS needs it.
# No modem stack (G6, on purpose): the base ships the libraries, nothing here needs them.
dnf5 remove -y lvm2 lvm2-libs device-mapper-event device-mapper-event-libs device-mapper-persistent-data \
    libqmi libmbim ModemManager-glib qcom-wwan-firmware
rpm -e --nodeps mdadm
for u in lvm2-monitor.service lvm-devices-import.service lvm-devices-import.path lvm2-lvmpolld.socket dm-event.socket mdmonitor.service raid-check.timer; do
    find /etc/systemd/system -name "${u}" -delete
done

# Server, cloud, crash dump and diagnostics tooling
dnf5 remove -y \
    openssh-server kdump-utils kexec-tools makedumpfile stalld irqbalance \
    WALinuxAgent-udev NetworkManager-cloud-setup NetworkManager-tui cloud-utils-growpart \
    'console-login-helper-messages*' kmscon sos socat whois-nls \
    iptables-services rdma-core-common sg3_utils nvme-cli

# Things the base ships that a one-person workstation never uses: 7zip, the mDNS daemon (avahi), the
# stock editors (nano and vim: the editor is Helix, installed below, EDITOR=hx), toolbox and the
# Flatpak session helper that only toolbox wanted (there is no Flatpak in this image), and passim
# (it shares firmware metadata with other machines on the local network; fwupd works without it,
# tested)
dnf5 remove -y 7zip avahi nano nano-default-editor vim-minimal vim-data toolbox flatpak-session-helper passim

# Filesystems this machine does not use, and the unused AWS SDK with its python leftovers
dnf5 remove -y \
    nilfs-utils f2fs-tools udftools ntfs-3g ntfsprogs exfatprogs \
    python3-boto3 python3-botocore python3-s3transfer python3-jmespath python3-dateutil \
    python3-requests python3-urllib3 'python3-urllib3+socks' python3-pysocks python3-idna \
    python3-charset-normalizer python3-html2text python3-pexpect python3-ptyprocess python3-six

# Copy system_files/ to / first: the vendor repo files below are needed by the installs. Ownership
# is not preserved: stamping root onto an existing /usr/bin makes rpm reject packages that write
# through the /usr/sbin symlink ("Unsafe symlink", seen with Twingate).
cp -avf --no-preserve=ownership /ctx/system_files/. /
# The repo checkout has umask-dependent modes (0775 directories, 0664 files). Normalize what was
# just copied.
find /ctx/system_files -mindepth 1 -type d -printf '%P\0' | xargs -0 -r -I{} chmod 0755 "/{}"
find /ctx/system_files -type f -perm -u+x -printf '%P\0' | xargs -0 -r -I{} chmod 0755 "/{}"
find /ctx/system_files -type f ! -perm -u+x -printf '%P\0' | xargs -0 -r -I{} chmod 0644 "/{}"
# Empty directories are not kept by git, so a clean checkout (the GitHub build) does not have them:
# the folders a new account starts with, and the ones Brave is confined to (quarkos-brave.cil,
# quarkos.fc), are made here.
mkdir -p /etc/skel/data /etc/skel/inbox/screenshots /etc/skel/.cache/BraveSoftware /etc/skel/.config/BraveSoftware /etc/skel/.local/share/pki
chmod 0755 /etc/skel/data /etc/skel/inbox /etc/skel/inbox/screenshots /etc/skel/.cache/BraveSoftware /etc/skel/.config/BraveSoftware /etc/skel/.local/share/pki

# Sway desktop: compositor, bar, notifications, lock and idle, screenshots, clipboard, and
# the login screen (greetd runs quarkos-greeter, a small GTK program, inside cage). Nothing else: no
# file manager, no keyring, no tray applets, no polkit agent, no media-player control (add those
# when they are wanted). Weak deps are off, so everything the session needs is listed.
# sway-config-minimal satisfies sway's config requirement without Fedora's full sway-config-fedora
# (the real config is
# /etc/sway/config, installed from system_files at the end of this script).
dnf5 install -y --setopt=install_weak_deps=False \
    sway \
    sway-config-minimal \
    swaybg \
    swayidle \
    gtk-session-lock \
    waybar \
    mako \
    libnotify \
    grim \
    slurp \
    wl-clipboard \
    brightnessctl \
    wl-mirror \
    xdg-desktop-portal-wlr \
    xdg-desktop-portal-gtk \
    xdg-dbus-proxy \
    xdg-user-dirs \
    dconf \
    greetd \
    greetd-selinux \
    python3-gobject-base \
    cage \
    alacritty \
    xdg-terminal-exec \
    pipewire \
    pipewire-utils \
    wireplumber \
    pipewire-pulseaudio \
    alsa-ucm \
    alsa-sof-firmware \
    rsms-inter-fonts \
    google-noto-color-emoji-fonts \
    glibc-langpack-en
# sway is Fedora's package rebuilt with our crash fixes (build-sway.sh): it takes the place of the
# one installed above, which brought in what sway needs. These two packages were compiled a moment
# ago in our own stage, from source whose signature it checked, so they carry no signature
rpm -Uvh --nosignature /sway-rpms/*.rpm

# Network and radios, on any laptop (no radio, camera, audio or reader may be left out, see
# docs/src/content/docs/start/install.md):
#  - Wi-Fi: NetworkManager with iwd as its Wi-Fi backend (WPA2 and WPA3
#    personal are all that is needed, and iwd is a much smaller daemon than
#    wpa_supplicant; it needs the kernel's AF_ALG sockets, which quarkos-sockets.cil allows for
#    iwd_t only, see quarkos.te); Intel (mvm for AX, mld for BE), Realtek, MediaTek and
#    Qualcomm/Atheros firmware
#  - Bluetooth: bluez and the Intel Bluetooth firmware (Realtek/MediaTek ones are in their
#    packages). No NetworkManager-bluetooth: it requires
#    NetworkManager-wwan and so ModemManager; Bluetooth devices (audio, mouse) work through bluez,
#    only NetworkManager-managed Bluetooth tethering is gone
#  - WWAN: none, on purpose (the phone is the gateway, as a Wi-Fi
#    hotspot). No ModemManager, NetworkManager-wwan, libqmi or libmbim
#    (removed above), no FCC unlock scripts, no modem firmware. Wi-Fi hotspot and USB tethering
#    (cdc_ether, rndis_host, ipheth) need none of it.
#  - sound: SOF + ALSA UCM (Intel), audio amplifier firmware (Cirrus), the Intel audio DSP firmware
dnf5 install -y --setopt=install_weak_deps=False \
    iwd \
    NetworkManager-wifi \
    bluez \
    iwlwifi-mvm-firmware \
    iwlwifi-mld-firmware \
    iwlwifi-dvm-firmware \
    iwlbluetooth-firmware \
    realtek-firmware \
    mt7xxx-firmware \
    mediatek-firmware \
    atheros-firmware \
    intel-audio-firmware \
    cirrus-audio-firmware

# wpa_supplicant came with NetworkManager-wifi (its dependency is "wpa_supplicant or iwd", and iwd
# is installed above, so rpm lets it go). Gone with it: 802.1X on wired networks and MACsec (a
# corporate dock port); Wi-Fi enterprise (802.1X) still works through iwd's own files, personal WPA2
# and WPA3 through NetworkManager.
rpm -q wpa_supplicant > /dev/null 2>&1 && rpm -e wpa_supplicant

# Camera and hardware diagnostics. UVC webcams need nothing but the kernel; the MIPI cameras of
# newer laptops need Intel's VSC firmware and libcamera, which PipeWire exposes to
# browsers through the camera portal. There is NO fingerprint stack on purpose (a fingerprint is
# not a secret and would skip the 14-character password rule; the
# YubiKey is the second factor).
# pciutils/usbutils/v4l-utils/alsa-utils are the tools you reach for when a device does not show up.
dnf5 install -y --setopt=install_weak_deps=False \
    intel-vsc-firmware \
    libcamera \
    libcamera-ipa \
    pipewire-plugin-libcamera \
    v4l-utils \
    pciutils \
    usbutils \
    alsa-utils

# Network diagnostics: dig/nslookup only (bind-utils was in the base image and is no longer removed
# above). No traceroute, no mtr.
dnf5 install -y --setopt=install_weak_deps=False \
    bind-utils

# quarkos addons points an app that may make a user namespace at its own libraries with it
dnf5 install -y --setopt=install_weak_deps=False \
    patchelf

# Graphics and laptop power. Mesa's gallium drivers are all in mesa-dri-drivers (checked on Fedora
# 45, Mesa 26.3): iris and crocus for Intel, radeonsi for AMD, nouveau for NVIDIA, with the VA-API
# video decoders of each (radeonsi_drv_video.so, nouveau_drv_video.so; Fedora 45 has no separate
# mesa-va-drivers or libva-mesa-driver).
# libva loads those drivers. No package of this list pulls it in, and without it the browser
# decodes all video on the processor.
# Vulkan (RADV, NVK) is mesa-vulkan-drivers, 180 MiB for every vendor: not installed, sway and the
# browser need OpenGL only. The firmware of the three vendors is in intel-gpu-firmware here and
# amd-gpu-firmware and nvidia-gpu-firmware from the base. zram-generator-defaults: compressed swap
# in RAM (the stock Fedora setup; without it there is no swap at all).
dnf5 install -y --setopt=install_weak_deps=False \
    mesa-dri-drivers \
    libva \
    libva-intel-media-driver \
    intel-gpu-firmware \
    power-profiles-daemon \
    thermald \
    zram-generator-defaults \
    upower \
    bolt \
    fwupd

# QEMU/KVM for virtual machines, without libvirt: the x86 system emulator with KVM, qemu-img, the
# virtio GPU and the GTK window (GTK3 is already here for Brave), PipeWire audio, USB host
# passthrough, UEFI firmware for guests (edk2-ovmf comes with the core package), swtpm for a guest
# TPM and virtiofsd for shared folders. Not installed: the other architectures, spice/rdp/curses/sdl
# UIs, block backends (ceph, gluster, iscsi, ...), guest agent. /dev/kvm is open to the logged-in
# user by udev. Run: qemu-system-x86_64 -enable-kvm -cpu host ...
dnf5 install -y --setopt=install_weak_deps=False \
    qemu-system-x86-core \
    qemu-img \
    qemu-device-display-virtio-gpu \
    qemu-device-display-virtio-gpu-pci \
    qemu-device-display-virtio-vga \
    qemu-device-usb-host \
    qemu-ui-gtk \
    qemu-audio-pipewire \
    swtpm \
    virtiofsd

# Take out of QEMU and its UEFI firmware what a laptop never runs. Bunk (the VM manager) needs
# qemu-system-x86_64, qemu-img, swtpm, virtiofsd and the Secure Boot builds of OVMF with their
# variable stores, and all of that stays. Gone: the 32-bit x86 emulator (the 64-bit one runs 32-bit
# guests too), the systemtap scripts (systemtap is not installed), and the OVMF builds for AMD SEV,
# Intel TDX, IGVM, the stateless and qemuvars variants, MICROVM.fd (Bunk starts microVMs on a
# kernel directly), the 4 MB qcow2 copies and the UEFI shell image, with their qemu firmware
# descriptors. Files are removed, not packages, so the rpm database still lists them.
rm -f /usr/bin/qemu-system-i386 /usr/share/man/man1/qemu-system-i386.1.gz
find /usr/share/systemtap -name 'qemu-*.stp' -delete
rmdir --ignore-fail-on-non-empty /usr/share/systemtap/tapset /usr/share/systemtap
OVMF=/usr/share/edk2/ovmf
for f in OVMF.amdsev.fd OVMF.igvm OVMF.inteltdx.fd OVMF.inteltdx.secboot.fd OVMF.qemuvars.fd \
    OVMF.stateless.fd OVMF.stateless.secboot.fd OVMF.stateless.secboot.pcrlock OVMF_CODE.cc.fd \
    MICROVM.fd OVMF_CODE_4M.qcow2 OVMF_CODE_4M.secboot.qcow2 OVMF_CODE_4M.secboot.pcrlock \
    OVMF_VARS_4M.qcow2 OVMF_VARS_4M.secboot.qcow2 UefiShell.iso; do
    rm -f "${OVMF}/${f}"
done
rm -f /usr/share/OVMF/OVMF_CODE.cc.fd /usr/share/OVMF/UefiShell.iso
for f in 30-edk2-ovmf-4m-qcow2-x64-sb-enrolled 40-edk2-ovmf-4m-qcow2-x64-sb 50-edk2-ovmf-4m-qcow2-x64-nosb \
    50-edk2-ovmf-x64-microvm 60-edk2-ovmf-x64-stateless 61-edk2-ovmf-x64-amdsev \
    61-edk2-ovmf-x64-inteltdx 62-edk2-ovmf-x64-inteltdx-nosb 90-edk2-ovmf-qemuvars-x64-sb-enrolled \
    91-edk2-ovmf-qemuvars-x64-sb 92-edk2-ovmf-igvm-x64-nosb; do
    rm -f "/usr/share/qemu/firmware/${f}.json"
done
# what stays must work: the programs and firmware files Bunk looks for, and every firmware
# descriptor that is left must point at files that exist
for f in /usr/bin/qemu-system-x86_64 /usr/bin/qemu-img "${OVMF}/OVMF_CODE.fd" "${OVMF}/OVMF_CODE.secboot.fd" \
    "${OVMF}/OVMF_VARS.fd" "${OVMF}/OVMF_VARS.secboot.fd"; do
    [ -s "${f}" ] || { echo "QEMU trimming removed ${f}, which Bunk needs" >&2; exit 1; }
done
for d in /usr/share/qemu/firmware/*.json; do
    for f in $(jq -r '.. | .filename? // empty' "${d}"); do
        [ -e "${f}" ] || { echo "${d} points at ${f}, which is gone" >&2; exit 1; }
    done
done

# Firmware for hardware that is never in an x86 laptop: access points and routers (the Atheros IPQ
# and QCN chips, the MediaTek mt7996 Wi-Fi 7 access point chip), phone and ARM chips (WCN3990,
# WCN6750), server network cards (Chelsio, Broadcom bnx2x, Neterion, QLogic NetXen), ARM SoCs (NXP
# DPAA2, Amlogic) and Marvell access point Wi-Fi. The Wi-Fi chips of laptops stay: ath10k QCA6174
# and QCA9377, ath11k WCN6855, QCA6390, QCA2066 and QCA6698AQ, ath12k WCN7850 and QCC2072, and
# the MediaTek client chips. NVIDIA, AMD and Intel graphics firmware are not touched.
FW=/usr/lib/firmware
for d in ath10k/WCN3990 ath10k/QCA99X0 ath10k/QCA4019 ath10k/QCA9888 ath10k/QCA9984 \
    ath11k/IPQ8074 ath11k/IPQ6018 ath11k/IPQ5018 ath11k/QCN9074 ath11k/WCN6750 \
    ath12k/IPQ5424 ath12k/QCN9274 mediatek/mt7996 \
    dpaa2 amlogic cxgb4 bnx2x vxge mwlwifi mwl8k; do
    rm -rf -- "${FW:?}/${d}"
done
rm -f "${FW}/phanfw.bin.xz"
for f in ath11k/WCN6855 ath11k/QCA6390 ath12k/WCN7850 ath10k/QCA6174 mediatek/mt7925; do
    [ -e "${FW}/${f}" ] || { echo "firmware trimming removed ${FW}/${f}, a laptop chip needs it" >&2; exit 1; }
done

# Shell and developer tooling from Fedora: git, zsh and its plugins, jq, curl, unzip, the
# libraries, and nine command-line tools (atuin, bat, btop, eza, fd, fzf, helix, lazygit and
# ripgrep: Fedora's versions are close enough to the developers' for these). The other five
# (grype, betterleaks, age, starship, restic) are NOT Fedora packages: Fedora lacks them or is far
# behind, so they come from their developers' own releases, verified before the build, and are laid
# into the image below (build_files/tools/*.toml, build_files/fetch-tools.py). yq is not in the
# image: it is a mise tool of the user (the starting list in /etc/skel), so it is always recent.
# There is no C compiler, make or Rust in the image on purpose: nothing here builds from source.
# libatomic is the one runtime library of gcc that is still needed: the Node.js binaries mise
# downloads link against libatomic.so.1 (without it node, and so every npm language server, fails
# to start).
# Language servers are not packages: Helix only has the client, the servers come from mise
# (~/.config/mise/config.toml, which /etc/skel gives a new user;
# system_files/etc/skel/.config/mise/config.toml in this repo).
dnf5 install -y --setopt=install_weak_deps=False \
    git-core \
    libatomic \
    curl \
    jq \
    unzip \
    zsh \
    zsh-autosuggestions \
    zsh-syntax-highlighting \
    librsvg2-tools \
    nss-tools \
    atuin \
    bat \
    btop \
    eza \
    fd-find \
    fzf \
    helix \
    helix-parsers \
    lazygit \
    ripgrep

# YubiKey: smart-card daemon, USB CCID driver, ykman, pam_u2f and pamu2fcfg (registers a key, a
# package of its own in Fedora). Kept in the image on purpose (decided 2026-12-17, after the
# alternative was weighed: ykman has no source outside Fedora's package).
# Nothing uses a key until the user enrolls one with `quarkos system key` (the PAM file and the
# udev rule are in system_files, the PAM lines are added further down).
dnf5 install -y --setopt=install_weak_deps=False \
    pcsc-lite \
    pcsc-lite-ccid \
    yubikey-manager \
    pam-u2f \
    pamu2fcfg

# Brave Origin from its own repo (see system_files/etc/yum.repos.d).
# Brave installs under /opt, which is a normal read-only directory in this image.
# A package host is sometimes unreachable for a few minutes (it failed two builds): retry the
# install.
for attempt in 1 2 3 4 5 6; do
    if dnf5 install -y --setopt=install_weak_deps=False --setopt=retries=5 brave-origin; then
        break
    fi
    [ "${attempt}" -lt 6 ] || { echo "brave-origin install failed six times" >&2; exit 1; }
    echo "attempt ${attempt} failed, retrying in 120 s" >&2
    sleep 120
done
rm -f /etc/cron.daily/brave-*
# the command the package and its desktop entries start is replaced by quarkos's launcher (it sets
# GSETTINGS_BACKEND=memory, see the file)
ln -sfn /usr/libexec/quarkos/brave-origin /usr/bin/brave-origin-stable

# The VPN clients (NetBird, Twingate, Tailscale) and the password manager CLIs (1Password,
# Bitwarden, Proton Pass) are NOT in the image: quarkos addons installs, checks and updates them on
# the machine (docs/src/content/docs/use/addons.md), so changing provider or updating a client
# never needs an image build. Twingate's daemon is linked against these libraries, which the image
# keeps for it (the add-on refuses to install if one is missing):
dnf5 install -y --setopt=install_weak_deps=False libnl3 json-c cryptsetup-libs dbus-libs libstdc++
# Twingate's client looks for its other programs where the vendor's package puts them, which a
# add-on cannot write: these lead to the add-on's copies, and dangle until it is installed
ln -s /var/lib/quarkos/addons/twingate/current/bin/twingate-notifier /usr/bin/twingate-notifier
ln -s /var/lib/quarkos/addons/twingate/current/sbin/twingated /usr/bin/twingated
# USBGuard (docs/src/content/docs/security/hardening.md I4): the daemon that blocks every USB
# device that no rule allows. usbguard-selinux confines the daemon. Not installed: usbguard-notifier
# and usbguard-dbus, they pull in cairo, gdk-pixbuf, glycin and fonts (about 40 MB) that the image
# deliberately does not have; quarkos-usbguard-notify (a small user service with notify-send and
# mako) does the notifying. Rules: system_files/etc/usbguard/rules.d, first boot:
# quarkos-usbguard-init.service.
dnf5 install -y --setopt=install_weak_deps=False usbguard usbguard-selinux

# quarkos SELinux policy (docs/src/content/docs/security/hardening.md F2 F3 F4 F5 F6): quarkos.pp
# (the Brave domain and the labels of its folders, source in /usr/share/quarkos/selinux, compiled
# here with selinux-policy-devel) and five CIL modules (no AF_ALG/CAN/XDP/MCTP sockets; no user
# namespaces for the user's own programs and unconfined services; what the Brave domain may not
# touch in the home folder; nothing executed from ~/inbox; the viewer domain with no network).
# The development packages are removed again.
rpm -qa --qf '%{NAME}\n' | sort > /tmp/selinux-before.txt
dnf5 install -y --setopt=install_weak_deps=False selinux-policy-devel make
mkdir -p /tmp/quarkos-policy && cp /usr/share/quarkos/selinux/* /tmp/quarkos-policy/
make -C /tmp/quarkos-policy -f /usr/share/selinux/devel/Makefile quarkos.pp
# The rules for the home folders (file_contexts.homedirs, HOME_DIR in the policy sources) are
# written by libsemanage for the home root of /etc/default/useradd, /var/home on this base.
# Fedora's file_contexts.subs_dist makes /var/home an alias of /home, and a path is turned into
# its /home form BEFORE the rules are matched, so rules written for /var/home match nothing:
# every home folder is default_t, and neither Brave's confinement nor the rule for ~/inbox has
# any effect. Writing the rules for /home matches both spellings. (selinux-policy 45.34 turned
# the alias round: /home is an alias of /var/home, the rules are then right as libsemanage writes
# them, and the test below leaves the setting alone; the audit accepts either form.) The setting
# stays for good (/home is the link to /var/home here, so a folder made there lands in the right
# place): every later change of the policy store (setsebool -P below, semanage, a policy update)
# writes the rules again, and with the old value the labels would be lost again; a build that put
# it back after loading the modules shipped exactly that.
if grep -q '^/var/home[[:space:]]\+/home' /etc/selinux/targeted/contexts/files/file_contexts.subs_dist; then
    sed -i 's#^HOME=.*#HOME=/home#' /etc/default/useradd
fi
semodule -i /tmp/quarkos-policy/quarkos.pp /tmp/quarkos-policy/quarkos-sockets.cil /tmp/quarkos-policy/quarkos-userns.cil /tmp/quarkos-policy/quarkos-brave.cil /tmp/quarkos-policy/quarkos-inbox.cil /tmp/quarkos-policy/quarkos-viewer.cil
[ "$(semodule -l | grep -c '^quarkos')" = 6 ]
rm -rf /tmp/quarkos-policy
rpm -qa --qf '%{NAME}\n' | sort > /tmp/selinux-after.txt
# shellcheck disable=SC2046
dnf5 remove -y $(comm -13 /tmp/selinux-before.txt /tmp/selinux-after.txt)
rm -f /tmp/selinux-before.txt /tmp/selinux-after.txt

# mise, the RPM that the tools stage fetched (build_files/tools/mise.toml says why not from the
# repository). It must carry a signature of mise's own key: checked in a keyring that holds only
# that key, so that a signature of another vendor's key does not count.
MISE_RPM=/ctx/tools_rootfs/rpms/mise.rpm
MISE_KEY=/usr/share/quarkos/rpm-keys/mise.asc
mkdir /tmp/mise-keyring
rpmkeys --dbpath /tmp/mise-keyring --import "${MISE_KEY}"
rpmkeys --dbpath /tmp/mise-keyring --define '_pkgverify_level signature' --checksig "${MISE_RPM}"
rm -rf /tmp/mise-keyring
[ "$(rpm -qp --qf '%{NAME}' "${MISE_RPM}")" = mise ] || { echo "${MISE_RPM} is not mise" >&2; exit 1; }
rpmkeys --import "${MISE_KEY}"
dnf5 install -y --setopt=install_weak_deps=False "${MISE_RPM}"

# The command-line tools that are not packages: grype, betterleaks, age, starship and restic, each
# from its developer's own GitHub release. They were fetched
# and verified BEFORE this build (ci/stages/tools.sh runs build_files/fetch-tools.py; the checks per
# tool are in build_files/tools/*.toml: a signature of the project where it publishes one, otherwise
# its checksum list, otherwise the SHA-256 that GitHub recorded) and arrive as a ready file tree,
# with the zsh completions and licences. tools.lock.json says which version of each was taken and
# how it was checked.
cp -a --no-preserve=ownership /ctx/tools_rootfs/usr/. /usr/
install -Dm 0644 /ctx/tools_rootfs/tools.lock.json /usr/share/quarkos/tools.lock.json
# every program must run here (static builds, or the libraries of this Fedora; the loop also covers
# the packages installed above), and Helix must find its runtime folder
for tool in grype betterleaks atuin age age-keygen fzf fd rg eza bat lazygit btop starship restic; do
    "${tool}" --version > /dev/null 2>&1 || "${tool}" version > /dev/null 2>&1 || { echo "${tool} does not run" >&2; exit 1; }
done
case "$(hx --health 2>&1)" in *'/usr/lib64/helix/runtime'*) ;; *) echo "Helix does not find its runtime folder" >&2; exit 1 ;; esac

# Helix grammars: helix-parsers has 245 of them (192 MB), the list in helix-grammars.txt is what
# stays. A name in the list that the package does not have fails the build (a typo, or a grammar
# Fedora renamed), and so does a Helix that cannot load a grammar afterwards.
GRAMMARS=/usr/lib64/helix/runtime/grammars
grep -v '^#' /ctx/helix-grammars.txt | grep -v '^$' | sort > /tmp/grammars-keep
[ -z "$(sort /tmp/grammars-keep | uniq -d)" ] || { echo "helix-grammars.txt lists a grammar twice" >&2; exit 1; }
while read -r g; do
    [ -f "${GRAMMARS}/${g}.so" ] || { echo "helix-grammars.txt: no grammar ${g} in helix-parsers" >&2; exit 1; }
done < /tmp/grammars-keep
for so in "${GRAMMARS}"/*.so; do
    g=${so##*/}
    grep -qxF "${g%.so}" /tmp/grammars-keep || rm -f "${so}"
done
rm -f /tmp/grammars-keep
for lang in python rust go bash toml yaml json markdown hcl sql; do
    line=$(hx --health "${lang}" 2>&1 | grep 'Tree-sitter parser' || true)
    case "${line}" in *'✓'*) ;; *) echo "Helix cannot load the ${lang} grammar" >&2; exit 1 ;; esac
done


# JetBrainsMono Nerd Font Mono, the font of the terminal config. Fedora only packages the
# plain JetBrains Mono (no Nerd icon glyphs, different family name), so this is the official
# release, pinned and checksum verified. Only the styles the config uses (Regular, SemiBold, Italic,
# Bold Italic) plus Bold.
NERD_FONTS_VERSION=v3.5.1
NERD_FONTS_JETBRAINSMONO_SHA256=04d5e8f903693f9dd13e16f867e994834e681eb3c72c0d337a770dcda09010cf
curl -fsSLo /tmp/jetbrainsmono.tar.xz \
    "https://github.com/ryanoasis/nerd-fonts/releases/download/${NERD_FONTS_VERSION}/JetBrainsMono.tar.xz"
echo "${NERD_FONTS_JETBRAINSMONO_SHA256}  /tmp/jetbrainsmono.tar.xz" | sha256sum -c -
mkdir -p /usr/share/fonts/jetbrains-mono-nerd
# --no-same-owner: as root, tar would keep the owner recorded in the archive (uid 1001) instead of
# root.
tar -xJf /tmp/jetbrainsmono.tar.xz --no-same-owner -C /usr/share/fonts/jetbrains-mono-nerd --wildcards \
    'JetBrainsMonoNerdFontMono-Regular.ttf' 'JetBrainsMonoNerdFontMono-SemiBold.ttf' \
    'JetBrainsMonoNerdFontMono-Italic.ttf' 'JetBrainsMonoNerdFontMono-BoldItalic.ttf' \
    'JetBrainsMonoNerdFontMono-Bold.ttf' 'OFL.txt'
rm -f /tmp/jetbrainsmono.tar.xz
fc-cache -f /usr/share/fonts/jetbrains-mono-nerd

# quarkos-control (control/): the terminal interface for Wi-Fi, Bluetooth, screens, power profile
# and sound. It is a static Go binary, built here with Fedora's Go toolchain, which is installed and
# removed again inside this one RUN, so it leaves nothing in the image. Module versions are pinned
# by control/go.sum (-mod=readonly: a mismatch fails the build instead of changing the binary). The
# proxy is retried like the other third-party downloads in this file.
dnf5 install -y --setopt=install_weak_deps=False golang
CONTROL_BUILD=/tmp/control-build
mkdir -p "${CONTROL_BUILD}"
export GOCACHE="${CONTROL_BUILD}/cache" GOMODCACHE="${CONTROL_BUILD}/mod" GOPATH="${CONTROL_BUILD}/path" GOTOOLCHAIN=local GOFLAGS=-mod=readonly CGO_ENABLED=0
control_built=false
for attempt in 1 2 3 4; do
    if (cd /ctx/control && go build -trimpath -ldflags "-s -w -X main.version=$(date -u +%Y-%m-%d)" -o /usr/bin/quarkos-control .); then
        control_built=true
        break
    fi
    echo "quarkos-control build attempt ${attempt} failed, retrying in 20 s" >&2
    sleep 20
done
${control_built} || { echo "quarkos-control could not be built" >&2; exit 1; }
(cd /ctx/control && go test ./... > /dev/null) || { echo "quarkos-control tests failed" >&2; exit 1; }
dnf5 remove -y golang golang-bin golang-src go-filesystem
rm -rf /usr/lib/golang
rm -rf "${CONTROL_BUILD}"
unset GOCACHE GOMODCACHE GOPATH GOTOOLCHAIN GOFLAGS CGO_ENABLED
/usr/bin/quarkos-control --version
ln -s quarkos-control /usr/bin/qctl
ln -s quarkos /usr/bin/q

# quarkos look: the wallpapers are drawn and rendered from SVG here (sway's swaybg and the lock
# CSS read PNG).
# Boot splash and disk unlock screen: Plymouth's script plugin (themes/quarkos/quarkos.script lays
# out the quarkos graphics: wordmark, unlock box, dots, labels), drawn on the firmware framebuffer
# through simpledrm (UseSimpledrm=1) first and moves to the real display when the driver loads after
# the disk is unlocked (no graphics driver is in the initramfs, see
# etc/dracut.conf.d/90-quarkos.conf).
# plymouth-plugin-label is what draws text for the script (Image.Text): the line under the unlock
# box that says what is asked ("TPM PIN" or "Disk passphrase", worked out from the prompt systemd
# sends). dracut puts its label-freetype plugin and the default font (Inter) in the initramfs.
dnf5 install -y --setopt=install_weak_deps=False \
    plymouth \
    plymouth-plugin-script \
    plymouth-plugin-label
# dracut reads this file (not /etc/plymouth) to decide between the drm and the simpledrm module when
# it is not building host-only.
if grep -q '^UseSimpledrm=' /usr/share/plymouth/plymouthd.defaults; then
    sed -i 's/^UseSimpledrm=.*/UseSimpledrm=1/' /usr/share/plymouth/plymouthd.defaults
else
    printf 'UseSimpledrm=1\n' >> /usr/share/plymouth/plymouthd.defaults
fi

# The design scripts that draw a theme: the image carries them so that quarkos theme add can build
# a theme of the user's own with the same code that built the themes of the image.
install -d /usr/share/quarkos/design/themes /usr/share/quarkos/scripts
install -m0644 /ctx/design/palette.py /ctx/design/oklch.py /ctx/design/wallpapers.py /ctx/design/gen-theme.py \
    /ctx/design/gen-sway.py /ctx/design/gen-gtk.py /ctx/design/gen-brave.py /ctx/design/gen-brave-search.py /ctx/design/wordmark.json \
    /ctx/design/starship.base.toml /usr/share/quarkos/design/
install -m0644 /ctx/design/themes/*.toml /usr/share/quarkos/design/themes/
install -m0644 /ctx/scripts/wrapcomments.py /usr/share/quarkos/scripts/
# Every theme of the image: its wallpapers as NAME-dark.png and NAME-light.png (drawn from the
# colours of the theme, design/wallpapers.py), and the wordmark picture of the login screen.
# quarkos theme wallpaper picks one wallpaper; quarkos theme picks the theme.
for theme in /usr/share/quarkos/themes/*/; do
    /usr/libexec/quarkos/theme-render "${theme%/}"
done
# bat's theme: a system cache, so that no account builds one. It names terminal colour numbers only,
# so the one file serves every theme and mode. /etc/profile.d/quarkos-bat.sh points bat at it.
bat_src=$(mktemp -d)
install -Dm 0644 /usr/share/quarkos/themes/iris/dark/bat.tmTheme "${bat_src}/themes/quarkos.tmTheme"
bat cache --build --source="${bat_src}" --target=/usr/share/quarkos/bat
rm -rf "${bat_src}"
case "$(BAT_CACHE_PATH=/usr/share/quarkos/bat bat --list-themes --color=never)" in
    *quarkos*) ;;
    *) echo "bat does not have the quarkos theme" >&2; exit 1 ;;
esac
# The boot menu has no theme (the same neutral screens for every theme): its wordmark is drawn once.
# GRUB draws a picture at its own size, so it is 168 px wide: the left = 50%-84 in its theme.txt.
rsvg-convert -w 168 /usr/share/quarkos/boot/wordmark.svg -o /usr/share/quarkos/boot/grub/wordmark.png
# The wallpaper in use: two links in /etc (kept over updates; quarkos theme wallpaper and
# quarkos theme change them). sway, the lock screen and the greeter read only these. The theme and
# the wallpaper the machine starts with are in /etc/quarkos/theme.conf.
(
    export QUARKOS_ETC=/etc/quarkos QUARKOS_SHARE=/usr/share/quarkos
    . /usr/share/quarkos/theme-lib.sh
    link_wallpaper > /dev/null
)
# The wordmark of the image in the default theme, for the places that do not read the theme folder
# (the greeter falls back to it).
rsvg-convert -h 96 /usr/share/quarkos/quarkos-wordmark-sand.svg -o /usr/share/quarkos/quarkos-wordmark-sand.png

# The monogram as the icon os-release's LOGO= names (what other tools that look it up show).
install -Dm0644 /usr/share/quarkos/quarkos-monogram.svg /usr/share/icons/hicolor/scalable/apps/quarkos-logo-icon.svg
gtk-update-icon-cache -f /usr/share/icons/hicolor > /dev/null 2>&1 || true

# The boot splash and the disk unlock screen are drawn with the neutral colours of the boot screens
# (/usr/share/quarkos/boot), not in a theme: Plymouth lives in the initramfs and cannot follow a
# change of theme, so it is the same for every theme and look.
python3 /ctx/render-plymouth.py /usr/share/plymouth/themes/quarkos

# quarkos is its own distribution: its identity files are written here, and Fedora's release
# packages go. ID_LIKE=fedora keeps tools that look for a Fedora-like system working. (Secure Boot
# still uses Fedora's signed shim and the EFI/fedora directory; that is invisible.) rpm -e --nodeps
# because setup (and others) declare a dependency on system-release; nothing reads those files at
# run time. This comes before the initramfs below, so the initramfs carries the quarkos name too,
# and after every dnf5 install: dnf5 needs the release data.
# The Fedora release this image is built on, read BEFORE Fedora's files go: tools pick the
# vulnerability feed from VERSION_ID (the MOTD scan, grype on the image), so it stays the Fedora
# number. quarkos is a rolling release: the name has no number, the version of a build is
# IMAGE_VERSION (YYYYMMDD.N).
base_release="$(. /usr/lib/os-release && echo "${VERSION_ID}")"
case "${base_release}" in '' | *[!0-9]*) echo "cannot read the Fedora release from /usr/lib/os-release: '${base_release}'" >&2; exit 1 ;; esac
rpm -e --nodeps fedora-release fedora-release-common fedora-release-identity-basic
cat > /usr/lib/os-release << OSREL
NAME="quarkos"
PRETTY_NAME="quarkos"
ID=quarkos
ID_LIKE=fedora
# The Fedora release the packages come from (what vulnerability feeds and package tools look at).
# Not the version of quarkos: that is IMAGE_VERSION.
VERSION_ID=${base_release}
IMAGE_ID=quarkos
IMAGE_VERSION=${IMAGE_VERSION}
BUILD_ID=${IMAGE_VERSION}
ANSI_COLOR="0;38;2;60;110;180"
LOGO=quarkos-logo-icon
# systemd reads DEFAULT_HOSTNAME: the hostname a fresh install gets when none was chosen (an
# existing /etc/hostname wins; use hostnamectl).
DEFAULT_HOSTNAME="quarkos"
OSREL
ln -sf ../usr/lib/os-release /etc/os-release
printf '\\S\nKernel \\r on \\m (\\l)\n\n' > /usr/lib/issue
printf '\\S\nKernel \\r\n' > /usr/lib/issue.net
ln -sf ../usr/lib/issue /etc/issue
ln -sf ../usr/lib/issue.net /etc/issue.net
grep -q '^ID=quarkos$' /usr/lib/os-release
grep -q '^DEFAULT_HOSTNAME="quarkos"$' /usr/lib/os-release
grep -q '^PRETTY_NAME="quarkos"$' /usr/lib/os-release
grep -q "^IMAGE_VERSION=${IMAGE_VERSION}\$" /usr/lib/os-release
grep -q "^VERSION_ID=${base_release}\$" /usr/lib/os-release

# What came from the vendors' own repositories, for whoever has to check it later: the exact
# version, the hash of the package header, and the signature that rpm recorded. It is recorded and
# not compared with anything: the vendors release when they like. The file is part of the image, so
# a release shows what it was built from.
install -d /usr/share/quarkos
for pkg in brave-origin mise; do
    rpm -q --qf 'package %{NAME}-%{VERSION}-%{RELEASE}.%{ARCH}\nheader-sha256 %{SHA256HEADER}\n' "${pkg}"
    rpm -qi "${pkg}" | sed -n 's/^Signature *: */signature /p'
    echo
done > /usr/share/quarkos/vendor-packages.txt
# No package manager on the running system: the image is the only way software changes, so dnf5 and
# the Fedora repository definitions and keys (which only dnf and rpm-ostree layering use) are
# removed, together with the repo files of Brave and mise (they were only needed by the installs
# above). rpm itself stays: the MOTD counts packages and grype reads the rpm database. fedora-logos
# is only pulled in by Plymouth's system-logos requirement and the boot splash is the quarkos theme.
# rpm-ostree and bootc do not use dnf5.
rpm -e --nodeps dnf5 libdnf5 libdnf5-cli python3-libdnf5 libdnf5-plugin-expired-pgp-keys libdnf5-plugin-systemd-inhibit \
    fedora-repos fedora-repos-archive fedora-gpg-keys fedora-logos
rm -rf /etc/dnf /var/lib/dnf /var/cache/libdnf5 /var/cache/dnf /usr/share/dnf5 /run/dnf
rm -f /etc/yum.repos.d/*.repo

# The initramfs is rebuilt to contain Plymouth and the theme (same dracut config as the base,
# /usr/lib/dracut/dracut.conf.d, plus
# /etc/dracut.conf.d/90-quarkos.conf), and to match the trimmed system. clevis and the TPM tools
# were removed above, so their dracut
# modules are left out (the TPM unlock is systemd-cryptsetup with the tpm2 token plugin, which needs
# the tpm2-tss dracut module: the base asks for it, but its own check() wants the tpm2 command of
# tpm2-tools, which was removed above, so system_files carries a replacement of that module without
# the check; the drivers of the TPM are built into the kernel). lvm, mdraid and dmraid are left out
# as well (LVM and mdadm are removed, G4; bootc's own dracut config adds lvm by name, which fails
# without lvm2). It keeps systemd-vconsole-setup and the console fonts for the text fallback.
KVER="$(find /usr/lib/modules -mindepth 1 -maxdepth 1 -printf '%f\n' | head -n 1)"
# /root is a symlink to /var/roothome, which does not exist in a build; dracut wants to install it.
mkdir -p /var/roothome
# dracut records the owner of every file it copies. When the build environment shows files as owned
# by someone other than root (it did: uid 1000, from a container store created by a rootless
# podman), the initramfs inherits those owners, the setuid /usr/bin/mount then runs as that uid, and
# mounting /sysroot fails with "must be superuser to use mount": the boot drops into emergency mode.
# So the archive step is told to record root:root for everything.
CPIO_DIR="$(mktemp -d)"
# (the next line writes a wrapper that passes its own arguments on to cpio; the scanner reads the
# "$@" in it as untrusted input)
printf '#!/bin/sh\nexec /usr/bin/cpio -R 0:0 "$@"\n' > "${CPIO_DIR}/cpio"  # nosemgrep: bash-untrusted-command-execution
chmod 0755 "${CPIO_DIR}/cpio"
PATH="${CPIO_DIR}:${PATH}" dracut --force --no-hostonly --omit " clevis clevis-pin-tpm2 lvm mdraid dmraid " --kver "${KVER}" "/usr/lib/modules/${KVER}/initramfs.img"
rm -r "${CPIO_DIR}"
rmdir /var/roothome

# Fail the build rather than ship an initramfs that cannot unlock the disk with the TPM: the plugin
# that reads the TPM token of the LUKS header, and the TPM libraries.
INITRD_LIST="$(lsinitrd "/usr/lib/modules/${KVER}/initramfs.img")"
for need in libcryptsetup-token-systemd-tpm2.so libtss2-esys.so libtss2-tcti-device.so systemd-cryptsetup; do
    if ! grep -q "${need}" <<< "${INITRD_LIST}"; then
        echo "initramfs lacks ${need}: the disk could not be unlocked by the TPM" >&2
        exit 1
    fi
done
# the text under the passphrase box (what is asked: passphrase or PIN) needs the label plugin and
# the font in the initramfs
for need in plymouth/script.so plymouth/label-freetype.so usr/share/fonts/Plymouth.ttf quarkos/quarkos.script; do
    if ! grep -q "${need}" <<< "${INITRD_LIST}"; then
        echo "initramfs lacks ${need}: Plymouth could not say what it asks for" >&2
        exit 1
    fi
done

# Fail the build rather than ship an initramfs that cannot mount the root filesystem.
NOT_ROOT="$(lsinitrd "/usr/lib/modules/${KVER}/initramfs.img" | awk 'length($1) == 10 && $1 ~ /^[-dlcbps][-rwxsStT]+$/ && $3 != "root"')"
if [ -n "${NOT_ROOT}" ]; then
    echo "initramfs contains files not owned by root:" >&2
    echo "${NOT_ROOT}" | head -n 10 >&2
    exit 1
fi

# quarkos's zsh defaults (starship prompt, mise, atuin, aliases) are sourced at the end of Fedora's
# /etc/zshrc, so a user's own ~/.zshrc runs after them and can override anything.
printf '\n# quarkos defaults (starship prompt, mise, atuin, aliases)\n[ -r /etc/quarkos/zshrc ] && . /etc/quarkos/zshrc\n' >> /etc/zshrc

# zsh's first-run wizard (zsh-newuser-install) appears in any home without zsh startup files, which
# is every home that was not created from /etc/skel (an installer-made user, say) and would greet
# that user in each terminal. An empty function of that name in /etc/zshenv switches it off; it has
# to be there, /etc/zshrc is read after the check. Tested with a real pty.
printf '\n# quarkos: no first-run wizard, the defaults come from /etc/quarkos/zshrc\nzsh-newuser-install() { :; }\n' >> /etc/zshenv

# Hide desktop entries that are settings plumbing of dependencies, not apps (nothing here lists
# them, but a program that reads the desktop entries would).
for f in panel-preferences blueman-adapters thunar-settings thunar-bulk-rename; do
    if [ -f "/usr/share/applications/${f}.desktop" ]; then
        sed -i '0,/^\[Desktop Entry\]/s//[Desktop Entry]\nNoDisplay=true/' "/usr/share/applications/${f}.desktop"
    fi
done

# mako's package ships its D-Bus activation file as fr.emersion.mako.service for the name
# org.freedesktop.Notifications. dbus-broker ignores a file whose name does not match its bus name
# and logs a warning for it at every login. It was ignored anyway; sway starts mako itself, with the
# quarkos config (a D-Bus activated mako would read ~/.config/mako instead), so the file goes.
rm -f /usr/share/dbus-1/services/fr.emersion.mako.service
# clevis was removed above, but the base image still has the dangling link that wanted its askpass
# unit when a disk is unlocked.
rm -f /etc/systemd/system/cryptsetup.target.wants/clevis-luks-askpass.path

# The real sway config. Installed here, after the packages, because sway-config-minimal owns
# /etc/sway/config and would replace a file copied from system_files at the start. greetd's own
# config.toml and the greeter files are in system_files/etc/greetd.
install -Dm0644 /usr/share/quarkos/sway/config /etc/sway/config
# greetd's package ships its own config.toml; ours (copied at the start) wins, and rpm leaves its
# version beside it.
rm -f /etc/greetd/config.toml.rpmnew

# Bake the dconf defaults into the system database
dconf update

systemctl enable greetd.service
systemctl enable NetworkManager.service
systemctl enable bluetooth.service
systemctl enable power-profiles-daemon.service
systemctl enable thermald.service
# The firewall is nftables only (no firewalld): one ruleset, /etc/nftables/quarkos.nft, loaded by
# nftables.service (docs/src/content/docs/security/hardening.md H1).
rpm -q nftables nftables-services > /dev/null
systemctl enable nftables.service
systemctl enable usbguard.service
# a user service, started in every user's session: notifies when USBGuard blocked a device
systemctl --global enable quarkos-usbguard-notify.service
# user services of the graphical session: the browser's own Wayland and D-Bus sockets, so that a
# taken-over browser cannot use the session's to start a program (GitHub #97, F7)
systemctl --global enable quarkos-brave-wayland.service quarkos-brave-bus-proxy.service
# Software installed on the machine with quarkos addons (VPN clients, password manager CLIs): their
# units come from a systemd generator (nothing to enable here); the timer looks for new releases
# daily (updates only for those switched on with `auto`)
systemctl enable quarkos-addons-update.timer
systemctl enable quarkos-addons-boot.service
systemctl enable quarkos-grub-theme.service
systemctl enable quarkos-os-status.timer quarkos-etc-drift.timer
# a user timer, started in every user's session (the quarkos status data)
systemctl --global enable quarkos-motd.timer
# a user timer: the desktop notification that a downloaded update waits for a restart
systemctl --global enable quarkos-update-notify.timer
# a user timer: the notification to plug in the power adapter when the battery is almost empty
systemctl --global enable quarkos-battery-notify.timer
# a user service: the notification that says which Wi-Fi network was joined
systemctl --global enable quarkos-wifi-notify.service
systemctl enable pcscd.socket
# iwd has to be running when NetworkManager starts: NetworkManager does not start it by itself
# (tested), and without it there is no Wi-Fi device at all
systemctl enable iwd.service
systemctl set-default graphical.target

# Hardening, phase 1 (docs/src/content/docs/security/hardening.md). The kernel arguments,
# sysctl values, blocked modules, nftables ruleset, NetworkManager and resolved settings are plain
# files in system_files. What needs a command is here:
# - units that are masked (the list is /usr/share/quarkos/hardening/masked-units, so
#   quarkos check audit checks the same list) or disabled
while IFS= read -r unit; do
    if [ -e "/usr/lib/systemd/system/${unit}" ]; then systemctl mask "${unit}"; else echo "note: ${unit} is not in this image, nothing to mask"; fi
done < <(sed -e 's/[[:space:]]*#.*$//' -e '/^[[:space:]]*$/d' /usr/share/quarkos/hardening/masked-units)
while IFS= read -r unit; do
    if [ -e "/usr/lib/systemd/system/${unit}" ]; then systemctl disable "${unit}"; fi
done < <(sed -e 's/[[:space:]]*#.*$//' -e '/^[[:space:]]*$/d' /usr/share/quarkos/hardening/disabled-units)
# - login.defs: new files are not readable by other users (UMASK 027), stronger password hash cost
sed -i -E 's/^UMASK[[:space:]]+[0-9]+/UMASK\t\t027/' /etc/login.defs
sed -i -E '/^#?[[:space:]]*YESCRYPT_COST_FACTOR/d' /etc/login.defs
printf 'YESCRYPT_COST_FACTOR 8\n' >> /etc/login.defs
# - I1: the faillock PAM feature (settings in /etc/security/faillock.conf); I2 pwquality needs no
#   command (/etc/security/pwquality.conf.d)
authselect enable-feature with-faillock
grep -q pam_faillock /etc/pam.d/system-auth
# authselect keeps a checksum of its generated files in /var, which the image must not ship (bootc
# lint: var-tmpfiles); without it `authselect check` is still valid and
# authselect-apply-changes.service writes it again at boot (tested)
rm -rf /var/lib/authselect
# - the security key (quarkos system key): the login screen and polkit (run0) try
#   /usr/lib/pam.d/quarkos-key first. It fails at once for everyone who has not enrolled a key, so
#   nothing changes until then. It is a line before the first auth line of each service, and the
#   build stops when a package changed the file so that the line is not there, or is not first.
#   The lock screen (quarkos-lock) asks for the key PIN and the password as separate steps,
#   so it includes quarkos-key too: it ships /usr/lib/pam.d/quarkos-lock with the key line already
#   first, and quarkos-lock-key (a login by PIN alone) with the key and then pam_deny (both checked
#   below).
for f in /usr/lib/pam.d/greetd /usr/lib/pam.d/polkit-1; do
  sed -i '0,/^auth/s//auth       include     quarkos-key\n&/' "${f}"
  [[ "$(grep -c '^auth.*quarkos-key' "${f}")" == 1 ]]
  [[ "$(grep '^auth' "${f}" | head -n1)" == *quarkos-key ]]
done
# quarkos-lock ships its pam file ready-made (not patched in): the first auth line must be the key
[[ "$(grep '^auth' /usr/lib/pam.d/quarkos-lock | head -n1)" == *quarkos-key ]]
[[ "$(grep '^auth' /usr/lib/pam.d/quarkos-lock-key | tr -s ' \t' ' ')" == $'auth include quarkos-key\nauth required pam_deny.so' ]]
# - F1: nothing may ptrace another process, not even root (container processes included); the
#   SELinux boolean is stored in the policy store
setsebool -P deny_ptrace=on

# No program may switch into a permissive domain, where nothing is enforced. Written from the
# policy as it is now, after every package that brings policy modules.
permissive_cil=/usr/share/quarkos/selinux/quarkos-permissive.cil
python3 -I /usr/share/quarkos/selinux/permissive-deny.py /etc/selinux/targeted/active > "${permissive_cil}"
semodule -i "${permissive_cil}"
# the labels a home folder gets, either spelling of the path, after the LAST change of the policy
# store: the build stops when they are wrong
[[ "$(matchpathcon -n /var/home/someone/inbox)" == *quarkos_inbox_t* ]]
[[ "$(matchpathcon -n /home/someone/.ssh)" == *ssh_home_t* ]]
[[ "$(matchpathcon -n /var/home/someone/.config/BraveSoftware)" == *brave_home_t* ]]
[[ "$(matchpathcon -n /var/home/someone/data/x)" == *user_home_t* ]]
# quarkos addons labels the apps that may make a user namespace (quarkos.te): a restorecon that is
# not forced leaves such a label alone
printf '%s\n' quarkos_onepassword_exec_t quarkos_addonapp_exec_t >> /etc/selinux/targeted/contexts/customizable_types
[[ "$(matchpathcon -n /var/lib/quarkos/addons/extra-fonts/versions/1/fonts/a.ttf)" == *fonts_t* ]]
# - J3: firmware metadata (LVFS) is refreshed by a timer; the bootc auto-apply-and-reboot timer is
#   masked above, updates are applied when you reboot
systemctl enable fwupd-refresh.timer
# - H8: system-wide crypto policy FUTURE:RSA2048 (TLS 1.2+, SHA-2 only, AES-256 and ChaCha20, RSA
#   from 2048 bit; module in system_files/usr/share/crypto-policies).
#   The default-config file decides what a fresh install gets, update-crypto-policies what this
#   image uses now.
sed -i 's/^DEFAULT$/FUTURE:RSA2048/' /usr/share/crypto-policies/default-config
update-crypto-policies --set FUTURE:RSA2048
[ "$(update-crypto-policies --show)" = "FUTURE:RSA2048" ]
# - D1 D2 D3: no setuid or setgid file under /usr (except qemu-bridge-helper) and no sudo, su,
#   pkexec, chsh, chfn: administration is `run0` (systemd, authenticated by polkit; the user
#   made in the installer is in wheel). sudo goes with --nodeps in case a package still lists it as
#   a requirement. Two helpers still need a privilege and get
#   it as a file capability instead of a setuid bit: fusermount3 (FUSE mounts) and unix_chkpwd
#   (pam_unix checking the password for the lock screen, quarkos-lock).
#   polkit's agent helper is started by a systemd socket instead of being setuid. `passwd` then
#   needs run0 (`run0 passwd <user>`).
rpm -q sudo > /dev/null 2>&1 && rpm -e --nodeps sudo
rpm -q sudo-python-plugin > /dev/null 2>&1 && rpm -e --nodeps sudo-python-plugin
rm -f /usr/bin/su /usr/bin/pkexec /usr/bin/chsh /usr/bin/chfn
# qemu-bridge-helper stays setuid (bridged VM networking is needed); it only
# attaches tap devices to bridges listed in /etc/qemu/bridge.conf
find /usr -type f -perm /6000 ! -path /usr/libexec/qemu-bridge-helper -print -exec chmod ug-s {} +
setcap cap_sys_admin=ep /usr/bin/fusermount3
setcap cap_dac_read_search,cap_audit_write=ep /usr/sbin/unix_chkpwd
# Three more files come with a capability that nothing here uses: gst-ptp-helper (GStreamer's PTP
# clock: cap_net_bind_service, cap_net_admin, cap_sys_nice) and arping and clockdiff (cap_net_raw;
# ping needs none, and root can still run them with run0). The audit lists every file under /usr
# that keeps one, so a package update that adds another stops the build.
for f in /usr/libexec/gstreamer-1.0/gst-ptp-helper /usr/bin/arping /usr/bin/clockdiff; do
  [ ! -e "${f}" ] || setcap -r "${f}"
done
systemctl enable polkit-agent-helper.socket
# - G20: nothing runs from /tmp or /var/tmp. /tmp gets noexec from a drop-in of tmp.mount, /var/tmp
#   from the mount unit var-tmp.mount, which is enabled here
systemctl enable var-tmp.mount
# - systemd-homed is masked (G1); dbus would still try to start it when something asks for
#   org.freedesktop.home1 (every login does) and log an error each time.
#   Without the activation file the name is simply unknown.
rm -f /usr/share/dbus-1/system-services/org.freedesktop.home1.service
# - I4: USBGuard rule files are root-only, like the daemon's own rules.conf
chmod 0600 /etc/usbguard/rules.d/*.conf
# - the home folder has "inbox" and "data" only: nothing creates the XDG folders
#   (system_files/etc/xdg/user-dirs.conf, the user service is masked in etc/systemd/user,
#   the autostart entry of the package is removed, sway-session does not call
#   xdg-user-dirs-update)
rm -f /etc/xdg/autostart/xdg-user-dirs.desktop
# - no bash dot files for a new account: every account's shell is zsh (/etc/quarkos/zshrc, the
#   skeleton has .zshrc and .zprofile), and the bash settings
#   (mise, eza, the root shell hand-over) are in /etc/profile.d, so an interactive bash still gets
#   them. bash itself ships these three files in /etc/skel.
rm -f /etc/skel/.bashrc /etc/skel/.bash_profile /etc/skel/.bash_logout
# - mise: the lock file and policy a new account gets must agree with its tool list and with each
#   other (a copy of /etc/skel is the home for this check, mise writes state files into $HOME)
#   Separate commands, not one `&&` list: under `set -e` a failing command in the middle of a list
#   does not stop the script, so the audit could fail and the build would go on.
SKELHOME="$(mktemp -d)"
cp -a /etc/skel/. "${SKELHOME}/"
HOME="${SKELHOME}" /usr/bin/quarkos tools audit
rm -rf "${SKELHOME}"
# - fail the build when any of it is missing (the same check runs on the booted system:
#   quarkos check audit)
# /usr/local is a real folder of the image (not a link to /var), and
# tmpfiles.d/rpm-ostree-0-integration.conf makes its subfolders at every boot: the one that is
# missing
# (sbin) turned into an error in the journal at every boot ("Failed to create directory
# /usr/local/sbin: Read-only file system").
install -d -m 0755 /usr/local/sbin

/usr/bin/quarkos check audit --static

# Fonts: Inter, JetBrainsMono Nerd Font Mono and Liberation (Brave asks for it) are the text fonts,
# Noto Color Emoji draws the emoji; fontconfig's defaults (Cantarell, Noto Sans) and the Adwaita
# fonts are not needed (system_files/etc/fonts/local.conf names the ones above). rpm -e --nodeps,
# because fontconfig only wants *some* font that provides lang=en, and Inter does.
# (wget2 is pulled in by a dependency; curl is the downloader here.)
for pkg in default-fonts-core-sans abattis-cantarell-vf-fonts abattis-cantarell-fonts google-noto-sans-vf-fonts adwaita-mono-fonts adwaita-sans-fonts wget2-wget wget2 wget2-libs gnutls-dane; do
    rpm -q "${pkg}" > /dev/null 2>&1 && rpm -e --nodeps "${pkg}"
done
fc-cache -f

# Translations, package docs and man pages are not read on a one-person English system (the manuals
# are read online): ~260 MB of locale files, ~80 MB of docs, ~20 MB of man pages. man-db
# goes with them (nothing requires it; its cache timer and the `man` command are gone).
find /usr/share/locale -mindepth 1 -maxdepth 1 ! -name 'en*' ! -name 'locale.alias' -exec rm -rf {} +
rpm -e man-db
rm -rf /usr/share/doc/* /usr/share/info/* /usr/share/man/* /var/cache/man

# quarkos status shows how many packages the image has: counted here, after the last change, because
# asking rpm takes too long for a box that every new shell prints
install -d /usr/share/quarkos
rpm -qa | wc -l > /usr/share/quarkos/rpm-count

# Drop leftovers so bootc container lint stays quiet
rm -rf /run/dnf /run/selinux-policy
# The iwd package ships empty state folders in /var; iwd.service creates /var/lib/iwd itself
# (StateDirectory=), and ead (masked) is not used. Without this the lint warns "var-tmpfiles":
# content in /var that no tmpfiles.d entry creates.
rmdir /var/lib/iwd /var/lib/ead 2> /dev/null || true
