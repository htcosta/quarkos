---
title: "Disk unlock"
description: "How the encrypted disk is unlocked at every start: the passphrase, the TPM with a PIN, or the TPM alone, what each one protects against, and how to change it later."
sidebar:
  order: 22
---

The disk is always encrypted (LUKS2). The only choice is how it is unlocked at every start. There is one tool for it: `systemd-cryptsetup` in the initramfs, with the LUKS key held either by you (a passphrase) or by the TPM, the security chip of the computer. `quarkos-tpm` is the one command that changes it after the install.

## The three ways

| Way | What you type at the start | What it protects against | What it does not |
|---|---|---|---|
| **Passphrase** | the passphrase | someone who takes the computer or the disk | nothing more is needed to unlock it, so nothing more can be said: a weak passphrase is the whole risk |
| **TPM and a PIN** (recommended with a TPM) | a short PIN (6 characters at least) | someone who takes the computer: the chip releases the key only for the right PIN, counts wrong tries and locks itself | a change of the Secure Boot keys sends you to the passphrase (see below) |
| **TPM alone** | nothing | a disk taken out of the computer | someone who takes the whole computer and edits its boot files: `/boot` is not encrypted, the chip still releases the key, and only the login password stands in the way |

The installer offers the TPM only when the computer has a TPM 2.0 **and** Secure Boot is on. Otherwise the page says so and the passphrase is the only choice. With a TPM way you still choose a passphrase: it is the key that works when the TPM will not.

## What the TPM checks

The key is sealed to PCR 7, which holds the Secure Boot state: whether it is on, and which keys it trusts. The chip hands the key over only while that is unchanged.

- A kernel, boot loader or image update does **not** change PCR 7. An update never locks you out.
- A change of the firmware's Secure Boot keys does (the forbidden-signature list updated by `fwupd`, a firmware reset, turning Secure Boot off). The computer then asks for the passphrase at the next start. Type it, and run `quarkos-tpm enroll` to seal the key again.

## At the start

The unlock screen is a box with one line under it that says what is asked.

- **TPM alone:** the screen does not appear; the system starts.
- **TPM and a PIN:** the line says "TPM PIN". You have three tries. After the third wrong PIN the line changes to "Disk passphrase" and a red line says the PIN was not accepted. The PIN prompt also accepts the passphrase at any time.
- **Passphrase:** the line says "Disk passphrase".

Wrong PINs count inside the TPM, not on the disk: switching the computer off does not reset the count. After enough wrong tries the TPM refuses every PIN for a while. The passphrase still works.

## Change it later: `quarkos-tpm`

```bash
quarkos-tpm status           # whether this computer can use the TPM, and how the disk unlocks now
quarkos-tpm enroll           # seal the key to the TPM (asks for the disk passphrase)
quarkos-tpm enroll --pin     # the same, with a PIN to type at every start
quarkos-tpm remove           # back to the passphrase only
```

`enroll` replaces an earlier TPM key, so it is also the repair after a Secure Boot change. It refuses when there is no TPM 2.0 or when Secure Boot is off, because a key sealed to a firmware without Secure Boot protects nothing. The command asks for your account password (run0) because it writes to the disk header.

The passphrase is never changed by any of this. It stays a key of the disk in every case.

## Why this and not something else

- **One mechanism.** The unlock is `systemd-cryptsetup` with the TPM token that systemd itself writes into the LUKS header. There is no second agent such as clevis, no key file on `/boot`, and `tpm2-tools` is not installed: `systemd-cryptenroll` does everything the commands above need.
- **PCR 7 only.** Sealing to the boot loader or kernel measurements (PCR 4, 9, 11) breaks at every update and trains you to ignore the passphrase screen. Sealing to the Secure Boot state alone keeps the promise that matters: the chip releases the key only to a machine that boots what Secure Boot allows.
- **Not on the image.** `/boot` stays unencrypted, so a key held by the TPM alone is only as safe as your control of the machine. That is why the PIN way is the recommended one, and why it is said in the installer in the same words.
