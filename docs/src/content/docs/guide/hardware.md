---
title: "Hardware"
description: "What hardware quarkos supports, which packages carry each part, and what was removed on purpose."
sidebar:
  order: 50
---

quarkos is for laptops and desktops with UEFI. This page says what hardware it supports, what carries each part, and what was left out on purpose.

## What is supported

| | |
|---|---|
| Processor | x86-64, Intel or AMD. Microcode updates for both are in the image (`microcode_ctl` for Intel, `amd-ucode-firmware` for AMD) |
| Boot | UEFI only. Secure Boot works with Fedora's signed boot loader and kernel; it can also be off. A TPM 2.0 enables [unlock by the TPM](/guide/security/disk-unlock/) and is not required |
| Graphics | **Intel** (tested). **AMD** (`amdgpu`) and **NVIDIA** (the open `nouveau` driver with its GSP firmware) are in the image and **not yet tried on that hardware**: the drivers, firmware and OpenGL are there, nothing is blocked, but nobody has run sway on them. The **proprietary NVIDIA driver is not offered**, see [AMD and NVIDIA graphics](/admin/hardening/deferred/#amd-and-nvidia-graphics-and-amd-microcode) |
| Sound, Wi-Fi, Bluetooth, camera, Thunderbolt, power | the drivers, firmware and daemons for common hardware are kept (below) |
| Not supported | mobile broadband modems (removed on purpose), fingerprint readers (removed on purpose), ARM, BIOS boot |

The rule behind it: **a component that typical laptop hardware needs is not removed.** Trimming is for software (file managers, keyrings, fonts, documentation, locales), not for the drivers, firmware, daemons and tools of
sound, Wi-Fi, Bluetooth, the camera, Thunderbolt, power management and firmware updates. The build names these packages explicitly, because removing the `linux-firmware`
metapackage would automatically remove every firmware subpackage that nothing else names. If your hardware needs a firmware that is not listed, that is a bug to report, not a choice.

## What carries each part

| Hardware | Packages |
|---|---|
| Sound | `alsa-sof-firmware`, `alsa-ucm` (Intel SOF), `intel-audio-firmware`, `cirrus-audio-firmware` (amplifiers), PipeWire and WirePlumber, `alsa-utils` |
| Wi-Fi | NetworkManager with **iwd** as its Wi-Fi backend (not wpa_supplicant), `NetworkManager-wifi`, `iwlwifi-mvm-firmware` (AX) and `iwlwifi-mld-firmware` (BE), `realtek-firmware`, `mt7xxx-firmware`, `mediatek-firmware`, `atheros-firmware` |
| Bluetooth | `bluez`, `iwlbluetooth-firmware` (Realtek and MediaTek Bluetooth firmware ride along in their packages). Headphones and earbuds stay in stereo during calls and the computer's own microphone is used: see [Bluetooth headsets in calls](#bluetooth-headsets-in-calls) |
| Webcam | UVC works with the kernel; MIPI cameras: `intel-vsc-firmware`, `libcamera`, `libcamera-ipa`, `pipewire-plugin-libcamera` (browsers reach it through the PipeWire camera portal), `v4l-utils` |
| Thunderbolt | `bolt` |
| Graphics | Mesa (`mesa-dri-drivers`: `iris` for Intel, `radeonsi` for AMD, `nouveau` for NVIDIA, with the VA-API video decoders of each), the Intel media driver, and the firmware of all three: `intel-gpu-firmware`, `amd-gpu-firmware`, `nvidia-gpu-firmware` (about 130 MiB). No Vulkan drivers (`mesa-vulkan-drivers` is 180 MiB for every vendor): sway and the browser use OpenGL |
| Power and firmware | `thermald`, `power-profiles-daemon`, `fwupd` (UEFI and LVFS updates), Intel CPU microcode (`microcode_ctl`) |
| Diagnostics | `pciutils`, `usbutils`, `v4l-utils`, `alsa-utils` |

**`linux-firmware` itself must stay installed.** It holds firmware that no vendor subpackage has: the TI TAS2781 amplifiers (the speakers of many laptops), `sdca/` (SoundWire audio of newer models),
`LENOVO/`, `rtl_nic/` (USB-C dock and dongle Ethernet), `ene-ub6250` (card reader) and `cs42l43`.

Not installed on purpose: the proprietary NVIDIA driver (it cannot load under module signing and kernel lockdown), Vulkan drivers, Broadcom, NXP and TI radio firmware, the Intel NPU firmware, Snapdragon SoC firmware, and `iio-sensor-proxy` (it needs compositor integration that sway does not have).

## Removed on purpose: no modem

By decision (2026-12-12) the **whole modem stack is removed**: ModemManager, `NetworkManager-wwan`, libqmi, libmbim, the modem firmware, `usb_modeswitch` and the FCC unlock scripts. The phone is the gateway,
through a Wi-Fi hotspot. `NetworkManager-bluetooth` went with it (it requires the WWAN plugin), so NetworkManager-managed Bluetooth tethering is gone too; Bluetooth audio, mice and keyboards are unaffected.
LVM and mdadm are also removed, because the installer only makes LUKS and btrfs.

## No fingerprint login

`fprintd`, its PAM module and `libfprint` are **not in the image** (decision, 2026-12-13). A fingerprint is not a secret: it cannot be changed, it can be lifted or forged, and it would be a way in that skips the 14-character password rule.
The reader stays allowed by USBGuard as a built-in device, but nothing uses it. The second factor is a hardware security key such as a YubiKey (FIDO2, and `ykman` through `pcscd`). To bring it back, add `fprintd fprintd-pam libfprint` to the hardware block of `build_files/build.sh`.

## Display and monitors

- The scale at login is chosen from the panel's pixel width (`quarkos-sway-scale`): 2 for 2800 px or more, 1.5 for 2000 px or more. A file in `~/.config/sway/config.d/` with an `output` line overrides it.
- Screen layouts per monitor are remembered by `quarkos-control` under the monitor's make, model and serial.

## What has been tested

The image is tested in a virtual machine (UEFI, Secure Boot, a software TPM) and has also run on a ThinkPad X220, which has no Secure Boot. Wi-Fi, sound, the camera, Bluetooth, suspend and a TPM on real machines are on the [hardware checklist](/admin/hardening/deferred/); results are added as they come in. Reports from other hardware are the most useful contribution.

## Bluetooth headsets in calls

By default WirePlumber switches a Bluetooth headset to its **headset mode** (HFP/HSP) as soon as an application records from its microphone. The sound then becomes mono and narrow (8 or 16 kHz), and some earbuds play that mode in one ear only.
On a ThinkPad X220 with Google Pixel Buds A-Series, music played in both ears (stereo, AAC), and a Jitsi meeting that used the earbuds' microphone switched them to `headset-head-unit` with mSBC: only the right bud played.

quarkos keeps headsets in the stereo mode (`/etc/wireplumber/wireplumber.conf.d/50-quarkos-bluetooth.conf`, `bluetooth.autoswitch-to-headset-profile = false`). In a call the **computer's microphone** is used (choose it in the call if the headset shows up as the microphone); the
headset only plays. To use the headset's microphone instead, once: `wpctl settings bluetooth.autoswitch-to-headset-profile true` (until the next restart of the sound service), or put the line in `~/.config/wireplumber/wireplumber.conf.d/`.
