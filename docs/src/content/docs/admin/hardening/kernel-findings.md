---
title: "Kernel findings of the image scan"
description: "The 67 kernel vulnerabilities that grype matches by version number, reviewed one by one: 60 do not apply to this kernel, 7 are real or open upstream."
sidebar:
  order: 40
---

**Reviewed on 2026-12-16** against the kernel `7.3.9-300.fc45` of the image released on that day.

## What was found, and why it needed a review

The scan of the published image (`ci/stages/scan.sh`, grype) reported 173 findings. 67 of them are about the **kernel**, and they come from grype reading the version of `vmlinuz` and comparing it with the version ranges that the NVD gives for the upstream Linux kernel.
That is a guess, not a statement that a fix is missing: **61 of the 67 ranges have no upper bound at all** (the NVD lists "all versions of the kernel") and the other 6 only have a lower bound, so every kernel from the first affected one onwards matches, however many years ago the bug was fixed. None of the 67 has fix data. The Fedora package `kernel-core` is checked separately against Fedora's advisories (the `rpm` findings), and that check reports nothing.

## How each one was assessed

1. **Is it fixed in a kernel older than ours?** The Debian security tracker (`https://security-tracker.debian.org/tracker/data/json`, source package `linux`, the unstable release) names the kernel version in which each vulnerability was fixed, or says that it is not affected. Kernel 7.3.9 is newer than all of them: the newest fix among the 49 is in **6.7.12**.
2. **For the rest:** the description, the kernel's own configuration (`/usr/lib/modules/7.3.9-300.fc45.x86_64/config` in the image) and `quarkos-blacklist.conf`. The kernel configuration shows that JFS (`CONFIG_JFS_FS=m`), SMC (`CONFIG_SMC=m`) and the other protocol modules are built, and the blacklist shows that `jfs`, `smc` and `rose` are blocked (`install ... /bin/false`), so their code cannot be loaded.

## The result

| Verdict | Count | In `ci/policy/grype.yaml` |
|---|---|---|
| Fixed upstream (in 6.7.12 or earlier) | 49 | yes |
| Not affected (not in the mainline code) | 6 | yes |
| Module blocked by quarkos | 3 | yes, with a check that it is still blocked |
| Not on x86, or not in Fedora's kernel | 2 | yes |
| **Real or open upstream** | **7** | **no: they stay visible** |

The 60 exceptions are written one by one, with the reason on the line. Two guards (`ci/policy/grype-gate.py`, run by the scan stage) keep them honest: the gate **fails if the kernel in the image is older than 6.7.12**, and **fails if `smc`, `rose` or `jfs` is no longer blocked**.

## The 7 that stay

They are real code issues that upstream has not fixed, or weaknesses that cannot be fixed, and none has a Fedora fix. They are accepted, not hidden, and none fails the gate (no fix exists):

| CVE | What | Why it is acceptable here |
|---|---|---|
| CVE-2021-3714 | memory deduplication (KSM) side channel | needs an attacker who can place data in memory that is merged with yours, such as a guest of the same hypervisor; KSM only merges pages when something turns it on (virtualization tools, `ksmtuned`) |
| CVE-2021-3864 | `dumpable` flag after a SUID program runs a child | needs a SUID program that sets the real IDs equal to the effective IDs |
| CVE-2022-4543 | EntryBleed, a KASLR leak on Intel through page table isolation timing | a local attacker learns where the kernel is mapped; other protections have to hold |
| CVE-2023-3640 | the location of the exception stacks can be guessed | the same kind of KASLR weakness |
| CVE-2023-6238 | NVMe passthrough buffer overflow | only a privileged user can issue the request |
| CVE-2023-6240 | Marvin, a timing side channel in RSA decryption | disputed upstream; no service here decrypts attacker-chosen RSA data with the kernel |
| CVE-2019-14899 | an adjacent attacker can infer that a VPN is in use and guess the traffic | **not mitigated here yet**: the usual mitigation is strict reverse path filtering, and quarkos holds that sysctl back until it has been tested with the VPNs (hardening inventory B1). Relevant on public Wi-Fi with a VPN |

## All 67

### Real or open: stays visible (7)

<table class="t1">
<thead>
<tr><th scope="col" style="width:20%">CVE</th><th scope="col" style="width:12%">grype</th><th scope="col" style="width:68%">Basis</th></tr>
</thead>
<tbody>
<tr><td>CVE-2019-14899</td><td>High</td><td>VPN traffic inference by an adjacent attacker; not mitigated here yet (strict reverse path filtering is held back, inventory B1); upstream: design level</td></tr>
<tr><td>CVE-2021-3714</td><td>Medium</td><td>KSM memory deduplication side channel; KSM is built in (CONFIG_KSM=y); upstream: open</td></tr>
<tr><td>CVE-2021-3864</td><td>High</td><td>dumpable flag after a SUID binary runs descendants; upstream: open, no Debian urgency set</td></tr>
<tr><td>CVE-2022-4543</td><td>Medium</td><td>EntryBleed: KASLR base leak through KPTI timing on Intel; upstream: open</td></tr>
<tr><td>CVE-2023-3640</td><td>High</td><td>cpu_entry_area location guessable (KASLR weakness); upstream: open</td></tr>
<tr><td>CVE-2023-6238</td><td>Medium</td><td>NVMe passthrough buffer overflow, privileged users only; upstream: open</td></tr>
<tr><td>CVE-2023-6240</td><td>Medium</td><td>Marvin RSA timing side channel; upstream: open (disputed)</td></tr>
</tbody>
</table>

### Module blocked (3)

<table class="t1">
<thead>
<tr><th scope="col" style="width:20%">CVE</th><th scope="col" style="width:12%">grype</th><th scope="col" style="width:68%">Basis</th></tr>
</thead>
<tbody>
<tr><td>CVE-2022-0400</td><td>High</td><td>the smc module is blocked (install smc /bin/false in quarkos-blacklist.conf); not fixed upstream</td></tr>
<tr><td>CVE-2022-1247</td><td>High</td><td>the rose module is blocked (install rose /bin/false); not fixed upstream</td></tr>
<tr><td>CVE-2023-3397</td><td>Medium</td><td>the jfs module is blocked (install jfs /bin/false); not fixed upstream</td></tr>
</tbody>
</table>

### Not on x86 or not in Fedora (2)

<table class="t1">
<thead>
<tr><th scope="col" style="width:20%">CVE</th><th scope="col" style="width:12%">grype</th><th scope="col" style="width:68%">Basis</th></tr>
</thead>
<tbody>
<tr><td>CVE-2017-1000377</td><td>Medium</td><td>PaX/grsecurity patch only, not in the mainline or Fedora kernel</td></tr>
<tr><td>CVE-2017-6264</td><td>High</td><td>the NVIDIA Tegra driver (ARM); CONFIG_ARCH_TEGRA does not exist on x86_64</td></tr>
</tbody>
</table>

### Not affected (6)

<table class="t1">
<thead>
<tr><th scope="col" style="width:20%">CVE</th><th scope="col" style="width:12%">grype</th><th scope="col" style="width:68%">Basis</th></tr>
</thead>
<tbody>
<tr><td>CVE-2016-3699</td><td>High</td><td>Debian unstable: not affected (the bug is not in the mainline code, or was never in a released kernel)</td></tr>
<tr><td>CVE-2018-6559</td><td>Low</td><td>Debian unstable: not affected (the bug is not in the mainline code, or was never in a released kernel)</td></tr>
<tr><td>CVE-2021-4218</td><td>Medium</td><td>Debian unstable: not affected (the bug is not in the mainline code, or was never in a released kernel)</td></tr>
<tr><td>CVE-2022-3624</td><td>Low</td><td>Debian unstable: not affected (the bug is not in the mainline code, or was never in a released kernel)</td></tr>
<tr><td>CVE-2022-3636</td><td>High</td><td>Debian unstable: not affected (the bug is not in the mainline code, or was never in a released kernel)</td></tr>
<tr><td>CVE-2023-6679</td><td>Medium</td><td>Debian unstable: not affected (the bug is not in the mainline code, or was never in a released kernel)</td></tr>
</tbody>
</table>

### Fixed upstream (49)

<table class="t1">
<thead>
<tr><th scope="col" style="width:20%">CVE</th><th scope="col" style="width:12%">grype</th><th scope="col" style="width:68%">Basis</th></tr>
</thead>
<tbody>
<tr><td>CVE-2016-0774</td><td>Medium</td><td>fixed upstream in kernel 3.16.2 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2016-3695</td><td>Medium</td><td>fixed upstream in kernel 4.5.1 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2017-1000255</td><td>Medium</td><td>fixed upstream in kernel 4.13.4 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2018-10840</td><td>Medium</td><td>fixed upstream in kernel 4.17.3 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2018-10876</td><td>Medium</td><td>fixed upstream in kernel 4.17.3 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2018-10882</td><td>Medium</td><td>fixed upstream in kernel 4.17.3 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2018-10902</td><td>High</td><td>fixed upstream in kernel 4.17.15 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2018-14625</td><td>High</td><td>fixed upstream in kernel 4.19.9 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2019-3016</td><td>Medium</td><td>fixed upstream in kernel 5.4.19 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2019-3819</td><td>Medium</td><td>fixed upstream in kernel 4.19.20 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2019-3887</td><td>Medium</td><td>fixed upstream in kernel 4.19.37 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2020-10742</td><td>Medium</td><td>fixed upstream in kernel 3.16.2 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2020-16119</td><td>High</td><td>fixed upstream in kernel 5.14.6 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2020-1749</td><td>High</td><td>fixed upstream in kernel 5.4.6 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2020-8834</td><td>Medium</td><td>fixed upstream in kernel 4.18.6 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2021-20194</td><td>High</td><td>fixed upstream in kernel 5.10.19 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2021-20265</td><td>Medium</td><td>fixed upstream in kernel 4.4.4 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2021-3564</td><td>Medium</td><td>fixed upstream in kernel 5.10.46 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2021-3759</td><td>Medium</td><td>fixed upstream in kernel 5.15.3 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2022-0286</td><td>Medium</td><td>fixed upstream in kernel 5.14.6 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2022-2308</td><td>Medium</td><td>fixed upstream in kernel 6.0.2 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2022-2663</td><td>Medium</td><td>fixed upstream in kernel 6.0.2 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2022-3435</td><td>Medium</td><td>fixed upstream in kernel 6.0.12 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2022-3523</td><td>Medium</td><td>fixed upstream in kernel 6.1.4 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2022-3567</td><td>Medium</td><td>fixed upstream in kernel 6.1.4 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2022-3619</td><td>Medium</td><td>fixed upstream in kernel 6.0.8 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2022-3621</td><td>Medium</td><td>fixed upstream in kernel 6.0.2 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2022-3629</td><td>Low</td><td>fixed upstream in kernel 5.19.6 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2022-3630</td><td>Medium</td><td>fixed upstream in kernel 5.19.6 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2022-3633</td><td>Low</td><td>fixed upstream in kernel 5.19.6 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2022-36402</td><td>Medium</td><td>fixed upstream in kernel 6.4.13 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2022-3646</td><td>Medium</td><td>fixed upstream in kernel 6.0.2 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2022-38096</td><td>Medium</td><td>fixed upstream in kernel 6.7.12 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2022-42895</td><td>Medium</td><td>fixed upstream in kernel 6.0.7 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2022-4382</td><td>Medium</td><td>fixed upstream in kernel 6.1.8 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2023-1073</td><td>Medium</td><td>fixed upstream in kernel 6.1.11 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2023-1074</td><td>Medium</td><td>fixed upstream in kernel 6.1.11 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2023-1075</td><td>Low</td><td>fixed upstream in kernel 6.1.11 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2023-1076</td><td>Medium</td><td>fixed upstream in kernel 6.1.20 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2023-2898</td><td>Medium</td><td>fixed upstream in kernel 6.4.4 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2023-3772</td><td>Medium</td><td>fixed upstream in kernel 6.4.13 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2023-3773</td><td>Medium</td><td>fixed upstream in kernel 6.4.13 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2023-39179</td><td>High</td><td>fixed upstream in kernel 6.5.3 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2023-39180</td><td>High</td><td>fixed upstream in kernel 6.5.3 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2023-4155</td><td>Medium</td><td>fixed upstream in kernel 6.4.11 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2023-52904</td><td>Medium</td><td>fixed upstream in kernel 6.1.7 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2023-6176</td><td>Medium</td><td>fixed upstream in kernel 6.5.6 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2023-6535</td><td>High</td><td>fixed upstream in kernel 6.6.15 (Debian linux source package, unstable)</td></tr>
<tr><td>CVE-2023-6610</td><td>High</td><td>fixed upstream in kernel 6.6.13 (Debian linux source package, unstable)</td></tr>
</tbody>
</table>

## When to repeat it

- When the **kernel jumps to a new major version**, or the guard fails: the exceptions hold for kernels from 6.7.12 on, so a newer kernel keeps them valid; an older one does not.
- When a **new kernel finding appears** in the scan: it is new, so it is not in the list and it is shown. Check it the same way (the Debian tracker's `linux` entry, the configuration, the blacklist).
- The data was taken on the date above. The Debian tracker changes; a CVE that was "open" can be fixed later, and then it belongs in the "fixed upstream" list.
