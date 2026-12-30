---
title: "Notifications"
description: "What quarkos tells you with a notification, when, and what it never tells."
---

Notifications are small square boxes at the top right (mako), in the theme colours, six seconds long (the volume and brightness ones two). **Urgent** ones have a red border and wait until you dismiss them. Nothing makes a sound. Each one is told when something *changes*, never twice for the same state, and none of them contains a secret or a file name: details are in the status box (`quarkos status`).

| What | When | Urgent |
|---|---|---|
| **Volume**, **Brightness** | the keys; one box that changes in place while a key is held, with a bar behind the percentage | no |
| **Volume muted / on**, **Microphone muted / on** | the mute keys | no |
| **Battery low** (15 %) and **almost empty** (7 %) | on battery only, once each per discharge: "Plug in the power adapter." | yes |
| **Secrets found in your files** | after the scan, when the number of findings goes up | yes |
| **Vulnerabilities in installed software** | after the scan, when the numbers of critical and high findings change; a change to none is told once, normally | yes (not when none) |
| **Disk 90 % full**, **Disk almost full** (95 %) | after a data collection; once each, again only after the disk was below 85 % | at 95 % |
| **Wi-Fi connected** | when the computer joins a network, with its name. Not for the network already connected when the session starts, nor for a return to the same network within a minute (also when NetworkManager restarts and the watch starts again) | no |
| **Theme: dark / light** | when the theme switches | no |
| **Update downloaded** | once for each system image that was downloaded and waits for a restart; it stays a minute | no |
| **USB device blocked** | USBGuard stopped a device it does not know; the notification names the commands to allow it | yes |

The scans (secrets, vulnerabilities) run at most twice a day, niced, in the background; their results are in the status box, which every new shell prints and `quarkos status` prints on demand. The software update notification names the command: `quarkos recipes update`.

## Where they come from

| Notification | Program | Runs |
|---|---|---|
| keys | `/usr/libexec/quarkos/osd` | when you press a key |
| battery | `quarkos-battery-notify` | user timer, every 2 minutes, only on battery |
| secrets, vulnerabilities, disk | `quarkos-health-notify` | after each run of `quarkos-motd-gather` (15 seconds after login and four times a day) |
| Wi-Fi | `quarkos-wifi-notify` | user service waiting on `nmcli monitor`, no polling |
| theme | `quarkos theme --variant` | at the end of the switch |
| update | `quarkos-update-notify` | user timer, every 30 minutes |
| USB | `quarkos-usbguard-notify` | user service for members of `wheel`, waiting on `usbguard watch` |
