---
title: "Browser policy"
description: "The managed policies of Brave, what each does, what is deliberately left alone so that Teams, Zoom and Jitsi work, and where to add your own."
---

Brave reads managed policies from `/etc/brave/policies/managed/*.json`. The folder is owned by root on purpose: a policy overrides the user, so nothing that runs as you can change it (the dark and light theme switch asks for your password for the same reason). quarkos ships three files, and a fourth appears only if you choose a password manager extension.

| File | What it holds |
|---|---|
| `10-quarkos-theme.json` | the force-installed theme extension of the theme in use, dark or light (swapped by `quarkos theme --variant` and `quarkos theme set`) |
| `20-quarkos-defaults.json` | no "make Brave the default browser" prompt (it would run `xdg-settings`, which the confined browser may not do); every download goes to `~/inbox`, without a "where to save" question (`DownloadDirectory`, `PromptForDownloadLocation`); **Brave Search** is the search engine, the page of a new tab and the page Brave starts on (`NewTabPageLocation`, `RestoreOnStartup` with `RestoreOnStartupURLs`, `DefaultSearchProvider*`), so there are no widgets, news or background photos |
| `30-quarkos-privacy.json` | the privacy and safety policies below |
| `50-quarkos-extensions.json` | **not in the image**: written by `quarkos addons` when you choose the official Brave extension of 1Password, Bitwarden or Proton Pass (with or without the command line program), with one `ExtensionInstallForcelist` for all the extensions you chose (the Chrome Web Store, within seconds of the next start). The file does not exist until you choose one, and it is removed with the last one: `quarkos addons extension NAME off`. A force-installed extension cannot be removed from inside Brave. See [Add-ons](/use/addons/#the-brave-extension-of-a-password-manager) |

## What the privacy file sets

| Policy | Value | Why |
|---|---|---|
| `MetricsReportingEnabled`, `UrlKeyedAnonymizedDataCollectionEnabled`, `FeedbackSurveysEnabled` | off | no usage data, no surveys |
| `BackgroundModeEnabled` | off | no browser process after the last window closes |
| `SyncDisabled` | on | no browser sync account |
| `SpellCheckServiceEnabled` | off | the cloud spell checker sends what you type to a server; the local one stays |
| `PasswordManagerEnabled`, `AutofillCreditCardEnabled` | off | the image has no keyring service, so Brave encrypts what it stores (saved passwords and the values of cookies) with a fixed key that is the same on every machine: a copy of the profile folder can be read by anyone who has it. A password you do not save cannot leak that way; use a password manager extension or program (the [add-ons](/use/addons/) install the 1Password app, the command lines and, if you say so, the official extensions of 1Password, Bitwarden and Proton Pass). Cookies still use the fixed key: the disk is encrypted and Brave is confined, and a keyring would not stop malware that runs as you, so none is shipped |
| `SafeBrowsingProtectionLevel` | 1 (standard) | locked at standard; enhanced mode sends more to Google |
| `DnsOverHttpsMode` | off | names are resolved by `systemd-resolved` over TLS; a managed browser turns the browser's own DoH off anyway |
| `NetworkPredictionOptions` | 2 (never) | no prefetch or preconnect to pages you did not open |
| `SitePerProcess`, `HttpsUpgradesEnabled` | on | site isolation and HTTPS upgrades cannot be switched off from the settings page |
| `DownloadRestrictions` | 4 | files that Safe Browsing marks as malicious are blocked |
| `DefaultGeolocationSetting`, `DefaultSensorsSetting`, `DefaultWebUsbGuardSetting`, `DefaultSerialGuardSetting`, `DefaultWebBluetoothGuardSetting` | 2 (block) | the browser does not get your location, sensors, USB, serial or Bluetooth devices |

## What is deliberately left alone

Video calls work in the browser, so the policy sets none of these. `quarkos check audit` checks that no policy of the WebRTC, capture, autoplay, notification, clipboard, popup and third-party cookie families appears in any file of the folder.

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

## The first start

Brave Origin shows a page of its own on the first start ("Thanks for installing Brave Origin ... Proceed with Origin for free on Linux"). A new account does not see it: `/etc/skel` carries a `~/.config/BraveSoftware/Brave-Origin/Local State` that says the free tier is accepted (`brave.origin.free_tier_accepted`), which is what the button does. An account that was made before this file existed clicks the button once. Brave starts on Brave Search, and so does every new tab, by the policies above.

A new account also skips Brave's welcome tour: `/etc/skel` carries an empty `First Run` file in the same folder, which is how Brave knows it has run before. The same folder has a `Default/Bookmarks` file with one bookmark in the bookmarks bar, **quarkos docs** (`https://quarkos.org/start/what-is-quarkos/`), yours to keep or delete. Brave Search has the colours of the theme: `Local State` of the same folder carries the custom filter (`brave.ad_block.custom_filters`) and `Default/Preferences` switches on the Developer mode of Shields that the filter needs, and `Local State` turns off Brave's cache of compiled filters so the colours are there on the first page (ad blocking works the same, from the lists); [Look](/use/look/#brave-search) says how it follows the theme. The bar itself starts hidden, by a *recommended* policy (`/etc/brave/policies/recommended/20-quarkos-defaults.json`, `BookmarkBarEnabled: false`): a recommended policy is a default, not a rule, so **Ctrl+Shift+B** shows the bar and Brave remembers your choice. An account made before these files existed sees the tour once and has no bookmark; add the bookmark by hand or copy the files from `/etc/skel`.

## Add your own

A file of your own in the same folder, for example `90-local.json` (the folder belongs to root, so write it with `run0`), is read with the others (a syntax error drops that whole file, so check it with `jq . file.json`). Two common ones:

- **Another extension:** `{"ExtensionInstallForcelist": ["<id>;https://clients2.google.com/service/update2/crx"]}`. A later file replaces the list of an earlier one, it does not add to it, so one file must hold all of them. This includes `50-quarkos-extensions.json`, which `quarkos addons` writes: your own list in a file that sorts after it (`90-local.json`) replaces the list of the add-ons, so put their extension ids in your list too (they are in the `[extension]` table of each add-on). A file that sorts before it is replaced by it. `quarkos check audit` names the files that force-install an extension and does not count them as a failure: it fails only when a policy of the image itself does. Brave's own password manager is off, because the image has no keyring ([the privacy file](#what-the-privacy-file-sets)).
- **A certificate authority of your own** (for internal hosts): `CACertificatesWithConstraints` takes the certificate as base64 DER and the names it may sign, for example `{"CACertificatesWithConstraints": [{"certificate": "<base64>", "constraints": {"permitted_dns_names": ["example.internal"]}}]}`. Chromium supports it since version 132; check `brave://policy` to see that Brave accepted it.

## Check what is applied

Open `brave://policy` and press "Reload policies": every policy shows its value and a status. A policy that this build does not know shows as an error and does nothing else.
