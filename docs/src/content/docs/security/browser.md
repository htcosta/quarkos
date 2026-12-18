---
title: "Browser policy"
description: "The managed policies of Brave, what each does, what is deliberately left alone so that Teams, Zoom and Jitsi work, and where to add your own."
sidebar:
  order: 26
---

Brave reads managed policies from `/etc/brave/policies/managed/*.json`. The folder is owned by root on purpose: a policy overrides the user, so nothing that runs as you can change it (the theme switch asks for the administrator password for the same reason). quarkos ships three files.

| File | What it holds |
|---|---|
| `10-quarkos-theme.json` | the force-installed theme extension, dark or light (swapped by `quarkos-theme-switch`) |
| `20-quarkos-defaults.json` | no "make Brave the default browser" prompt (it would run `xdg-settings`, which the confined browser may not do) |
| `30-quarkos-privacy.json` | the privacy and safety policies below |

## What the privacy file sets

| Policy | Value | Why |
|---|---|---|
| `MetricsReportingEnabled`, `UrlKeyedAnonymizedDataCollectionEnabled`, `FeedbackSurveysEnabled` | off | no usage data, no surveys |
| `BackgroundModeEnabled` | off | no browser process after the last window closes |
| `SyncDisabled` | on | no browser sync account |
| `SpellCheckServiceEnabled` | off | the cloud spell checker sends what you type to a server; the local one stays |
| `PasswordManagerEnabled`, `AutofillCreditCardEnabled` | off | the image has no keyring service, so Brave encrypts what it stores (saved passwords and the values of cookies) with a fixed key that is the same on every machine: a copy of the profile folder can be read by anyone who has it. A password you do not save cannot leak that way; use a password manager extension or program. Cookies still use the fixed key: the disk is encrypted and Brave is confined, and a keyring would not stop malware that runs as you, so none is shipped |
| `SafeBrowsingProtectionLevel` | 1 (standard) | locked at standard; enhanced mode sends more to Google |
| `DnsOverHttpsMode` | off | names are resolved by `systemd-resolved` over TLS; a managed browser turns the browser's own DoH off anyway |
| `NetworkPredictionOptions` | 2 (never) | no prefetch or preconnect to pages you did not open |
| `SitePerProcess`, `HttpsUpgradesEnabled` | on | site isolation and HTTPS upgrades cannot be switched off from the settings page |
| `DownloadRestrictions` | 4 | files that Safe Browsing marks as malicious are blocked |
| `DefaultGeolocationSetting`, `DefaultSensorsSetting`, `DefaultWebUsbGuardSetting`, `DefaultSerialGuardSetting`, `DefaultWebBluetoothGuardSetting` | 2 (block) | the browser does not get your location, sensors, USB, serial or Bluetooth devices |

## What is deliberately left alone

Video calls work in the browser, so the policy sets none of these. The audit checks that none of them appears in any file of the folder.

| Not set | What would break |
|---|---|
| `WebRtcIPHandling` (any value but the default) | `disable_non_proxied_udp` removes direct UDP between the peers; the other values hide interfaces that the call may use. The default already hides local addresses behind mDNS names |
| `VideoCaptureAllowed`, `AudioCaptureAllowed`, `ScreenCaptureAllowed` | camera, microphone and screen sharing in Teams, Zoom and Jitsi |
| `DefaultNotificationsSetting`, `DefaultClipboardSetting`, `AutoplayAllowed` | incoming-call notifications, pasting into a meeting chat, and call sounds |
| `DefaultPopupsSetting` | the default already blocks popups that no click opened; a global block breaks the Teams and Zoom sign-in and join windows |
| `BlockThirdPartyCookies` | Microsoft sign-in uses frames from other domains; Brave Shields already limits cross-site cookies |
| `DefaultBraveRemember1PStorageSetting` = 2 | clears first-party storage and signs you out of Teams |
| a blanket `ExtensionInstallBlocklist` of `*` | would block every extension you install yourself; the force-installed ones would still install, but nothing else |
| `SSLErrorOverrideAllowed` = off | removes the click-through for certificate errors, which internal hosts with their own certificate authority need |

Brave Origin, the build quarkos ships, leaves out Rewards, the wallet, the AI assistant, the VPN, News, Talk, Tor and the stats ping, so the Brave-specific policies for those would do nothing.

## Add your own

A file of your own in the same folder, for example `90-local.json`, is read with the others (a syntax error drops that whole file, so check it with `jq . file.json`). Two common ones:

- **A password manager extension:** `{"ExtensionInstallForcelist": ["<id>;https://clients2.google.com/service/update2/crx"]}`. Proton Pass is `ghmbeldphafepmbegfdlkpapadhbakde`, Bitwarden is `nngceckbapebfimnlniiiahkandclblb`.
- **A certificate authority of your own** (for internal hosts): `CACertificatesWithConstraints` takes the certificate as base64 DER and the names it may sign, for example `{"CACertificatesWithConstraints": [{"certificate": "<base64>", "constraints": {"permitted_dns_names": ["example.internal"]}}]}`. Chromium has supported it since version 132. This is untested on Brave Origin; check `brave://policy`.

## Check what is applied

Open `brave://policy` and press "Reload policies": every policy shows its value and a status. A policy that this build does not know shows as an error and does nothing else.

## What is not tested

Calls were not tested in the virtual machine (it has no camera or microphone). The checklist has a test for each of Teams, Zoom and Jitsi, on real hardware, before the privacy file is called verified: join, speak, show the camera, share the screen, send a chat message with a paste, receive a call notification.
