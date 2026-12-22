"""The numbers and the page: what the guest printed (ci/vm/guest-collect.sh) as metrics.json, a verdict
and the report that goes on the run page. Plain functions, tested in tests/test_vm_lib.py."""
import re

import vmlib

SCHEMA = 1

# What is known and meant. Narrow on purpose: a unit or an error that is not here is reported.
EXPECTED_UNITS = {
    "twingate.service": "idles until `twingate setup`: it exits, and systemd restarts it every 30 s (twingate.service.d)",
    "dev-disk-by\\x2ddesignator-esp.device": "a tentative device unit that nothing waits for: the installer does not mount the ESP "
                                            "on the installed system, and bootupd mounts it when it needs it (`bootupctl status` works)",
}
EXPECTED_ERRORS = [r"virt/tdx: TDX not supported by the host platform",
                   r"twingate\.service - Twingate Remote Access Client"]


def _int(text, default=0):
    m = re.search(r"-?\d+", text or "")
    return int(m.group()) if m else default


def _kv(text, key):
    m = re.search(rf"^{re.escape(key)}[:=]\s*(.+)$", text or "", re.M)
    return m.group(1).strip() if m else None


def dns_routing(text):
    """what ci/vm/dns-routing-check.sh printed: who answered each kind of name (global, lan, vpn, notfound, failed)"""
    got = {}
    for key, value in re.findall(r"^(\w+)=(.*)$", text, re.M):
        got[key.removeprefix("dnsrouting_")] = value.strip()
    return got


def registry_digest(repository, tag):
    """the digest that a tag of a public ghcr.io repository has now, or None: asked of the registry like a client does"""
    import json
    import urllib.request
    name = repository.removeprefix("ghcr.io/")
    try:
        with urllib.request.urlopen(f"https://ghcr.io/token?scope=repository:{name}:pull", timeout=20) as r:
            token = json.load(r)["token"]
        req = urllib.request.Request(f"https://ghcr.io/v2/{name}/manifests/{tag}", method="HEAD", headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json, "
                      "application/vnd.docker.distribution.manifest.v2+json, application/vnd.docker.distribution.manifest.list.v2+json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.headers.get("Docker-Content-Digest")
    except Exception:
        return None


def build_metrics(image, sections, boot, idle_memory=None, session=None, soak=None):
    """the machine as numbers. `boot` holds the times the harness measured itself; `sections` is what the guest printed"""
    s = sections
    free = re.search(r"^Mem:\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)", s.get("memory", ""), re.M)
    mem = {"total_mb": int(free.group(1)), "used_mb": int(free.group(2)), "available_mb": int(free.group(6))} if free else {}
    idle = re.search(r"^Mem:\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)", idle_memory or "", re.M)
    if idle:
        mem["idle_used_mb"], mem["idle_available_mb"] = int(idle.group(2)), int(idle.group(6))
    failed = [ln.split()[0] for ln in s.get("units", "").splitlines() if ln.strip() and not ln.startswith(("enabled-unit-files", "running-services"))]
    sb = [int(x) for x in re.findall(r"\b\d+\b", s.get("secureboot", "").splitlines()[0])] if s.get("secureboot") else []
    greeter = s.get("greeter", "")
    lockdown = re.search(r"\[(\w+)\]", s.get("secureboot", ""))
    enter_us = _int(_kv(greeter, "ActiveEnterTimestampMonotonic") or "0")
    ports = [ln for ln in s.get("ports", "").splitlines() if ln.strip()]
    suid = [ln.strip() for ln in s.get("suid", "").splitlines() if ln.strip()]
    kernel = s.get("kernel", "").splitlines()
    metrics = {
        "schema": SCHEMA,
        "image": image,
        "kernel": kernel[0] if kernel else "",
        "boot": dict(boot, **{"greetd_active_s": enter_us / 1e6 if enter_us else None}),
        "analyze": vmlib.parse_analyze_time(s.get("analyze-time", "")),
        "greetd": {"state": _kv(greeter, "ActiveState"), "substate": _kv(greeter, "SubState")},
        "packages": {"rpm_count": _int(_kv(s.get("packages", ""), "rpm-count"))},
        "units": {"failed": failed, "failed_count": len(failed),
                  "not_clean": [ln.split()[0] for ln in s.get("units-not-clean", "").splitlines() if ln.strip()],
                  "enabled_unit_files": _int(_kv(s.get("units", ""), "enabled-unit-files")),
                  "running_services": _int(_kv(s.get("units", ""), "running-services"))},
        "memory": mem,
        "processes": _int(_kv(s.get("cpu", ""), "processes")),
        "open_files": _int((_kv(s.get("cpu", ""), "open-files") or "0").split()[0]),
        "disk": {"usr_kb": _int(_kv(s.get("disk", ""), "usr-size-kb"))},
        "ports": {"listening": len(ports)},
        "suid": {"count": len(suid), "files": suid},
        "modules": {"loaded": _int(_kv(s.get("modules", ""), "loaded-modules"))},
        "selinux": {"mode": (s.get("selinux", "").splitlines() or [""])[0], "avc_denials": _int("\n".join(s.get("selinux", "").splitlines()[1:])),
                    "enforced_denials": len(re.findall(r"permissive=0", s.get("selinux-denials", ""))),
                    "permissive_denials": len(re.findall(r"permissive=1", s.get("selinux-denials", "")))},
        "secureboot": {"enabled": bool(sb) and sb[-1] == 1, "lockdown": lockdown.group(1) if lockdown else ""},
        "session": session,
        "soak": soak,
        "updates": dns_routing(s.get("updates", "")),
        "luks": {"devices": len(re.findall(r"^-- /dev/", s.get("storage", ""), re.M)),
                 "keyslots": len(re.findall(r"^\s+\d+: luks2", s.get("storage", ""), re.M)),
                 "tpm2_token": "systemd-tpm2" in s.get("storage", "")},
        "dns": dns_routing(s.get("dnsrouting", "")),
        "journal": {"errors": _int(_kv(s.get("journal-errors", ""), "errors-this-boot")), "warnings": _int(_kv(s.get("journal-errors", ""), "warnings-this-boot")),
                    "unexpected_errors": [ln for ln in s.get("journal-errors", "").splitlines()
                                          if re.match(r"^\w{3} +\d+ [\d:]+ ", ln) and not any(re.search(p, ln) for p in EXPECTED_ERRORS)]},
        "audit": vmlib.audit_totals(s.get("audit", "")),
    }
    return metrics


def verdict(metrics):
    """what stops a release: the failures that are certain. A number that moved is for the person to read, not for a rule"""
    failures = []
    boot = metrics["boot"]
    if not boot.get("shell_ready_s"):
        failures.append("the machine did not reach a shell on the serial console")
    if metrics["greetd"]["state"] != "active":
        failures.append(f"greetd, the login screen, is {metrics['greetd']['state'] or 'not there'}")
    if boot.get("system_state") not in ("running", "degraded"):
        failures.append(f"systemd never settled: {boot.get('system_state')!r}")
    up = metrics.get("updates") or {}
    if up.get("unsigned_candidate") == "ok":
        failures.append("update policy: the installed system accepted an unsigned image of the quarkos repository")
    if up.get("other_registry") == "ok":
        failures.append("update policy: the installed system accepted an image of another registry")
    if up.get("stable") == "policy":
        failures.append("update policy: the key in this image does not verify the signature of the image that machines follow "
                        "(stable); a change of key needs a release that carries both keys first")
    dns = metrics.get("dns") or {}
    if dns.get("error"):
        failures.append("the DNS routing check could not run: " + dns["error"])
    for key, want, what in (("ordinary_name", "global", "a name that no network claims must be answered by the DoT servers"),
                            ("network_own_domain", "lan", "a name that a network claims must reach that network's server"),
                            ("vpn_own_domain", "vpn", "a name in the domain of a VPN must reach the VPN")):
        got = dns.get(key)
        if got not in (None, want, "failed"):
            failures.append(f"DNS routing: {what}, and it was answered by '{got}'")
    for text in (metrics.get("session") or {}).get("failures", []):
        failures.append("session: " + text)
    for text in (metrics.get("soak") or {}).get("failures", []):
        failures.append("soak: " + text)
    unlock = boot.get("unlock")
    if unlock in ("passphrase", "tpm", "tpm-pin") and not metrics["luks"]["devices"]:
        failures.append("the installed system has no encrypted (LUKS) volume")
    if unlock in ("tpm", "tpm-pin") and not metrics["luks"]["tpm2_token"]:
        failures.append(f"disk unlock '{unlock}' was installed, but the LUKS volume has no TPM2 token")
    audit = metrics.get("audit")
    if audit is None:
        failures.append("quarkos check audit did not report a result")
    elif audit["fail"]:
        failures.append(f"quarkos check audit: {audit['fail']} FAIL")
    return failures


def anomalies(metrics):
    """things to look at that do not stop anything yet"""
    out = []
    if metrics["units"]["failed_count"]:
        out.append("failed units: " + ", ".join(metrics["units"]["failed"]))
    sel = metrics["selinux"]
    if sel["enforced_denials"] or (sel["avc_denials"] and not sel["permissive_denials"]):
        out.append(f"{sel['enforced_denials'] or sel['avc_denials']} SELinux denials this boot that were enforced")
    if sel["permissive_denials"]:
        out.append(f"{sel['permissive_denials']} SELinux denials of permissive domains (logged and allowed)")
    if metrics["selinux"]["mode"] and metrics["selinux"]["mode"] != "Enforcing":
        out.append(f"SELinux is {metrics['selinux']['mode']}")
    if not metrics["secureboot"]["enabled"]:
        out.append("Secure Boot is not on")
    if metrics["boot"].get("system_state") == "degraded":
        out.append("systemd says degraded")
    if metrics["boot"].get("greeter_visible_s") is None:
        out.append("no frame of the screen settled into the login screen")
    up = metrics.get("updates") or {}
    for key, what in (("unsigned_candidate", "an unsigned image"), ("other_registry", "an image of another registry")):
        if up.get(key, "policy") not in ("policy", "ok"):
            out.append(f"update policy: asked to update to {what}, the answer was not the policy: {up[key]}")
    if up.get("stable", "ok") not in ("ok", "policy"):
        out.append(f"update policy: the signed stable image was not staged: {up['stable']}")
    elif up.get("stable") == "ok" and up.get("expected_stable") and up.get("stable_staged") not in (None, "none", up["expected_stable"]):
        out.append(f"update policy: what was staged ({up['stable_staged']}) is not what stable is now ({up['expected_stable']})")
    dns = metrics["dns"]
    if dns.get("ordinary_name") == "failed":
        out.append("the DNS routing check could not resolve an ordinary name (are the DoT servers reachable from here?)")
    if dns.get("vpn_claims_everything") not in (None, "vpn", "failed"):
        out.append("a VPN link that claims every name did not get them: " + dns["vpn_claims_everything"])
    for unit in metrics["units"]["not_clean"]:
        if unit not in EXPECTED_UNITS:
            out.append(f"{unit} is not cleanly running or stopped")
    for line in metrics["journal"]["unexpected_errors"]:
        out.append("journal error: " + re.sub(r"^\w{3} +\d+ [\d:]+ \S+ ", "", line)[:160])
    return out


def _f(value, unit="s"):
    return "n/a" if value is None else f"{value:.1f} {unit}"


def session_section(session):
    """the user's session: the login at the greeter and each key of the sway config that was pressed"""
    if not session:
        return []
    lines = ["### The session", "",
             f"Logged in as `{session['user']}` at the greeter, then every key of the image's sway config that starts a "
             "program was pressed on the virtual keyboard (read from the config, so it follows the image). "
             "Only what must work is judged: a window from a launcher, the lock and the screenshot.", "",
             "| step | result | seconds | screen |", "|---|---|---|---|"]
    for st in session["steps"]:
        mark = "" if st.get("judged") is False else ("ok" if st.get("ok") else "FAILED")
        result = st.get("result") or ("ok" if st.get("ok") else "FAILED")
        shots = ", ".join(f"`session/{st[k]}`" for k in ("shot", "shot2") if st.get(k))
        sec = st.get("seconds", "")
        lines.append(f"| {st['name'].replace('|', '/')} | {(mark + ' ' if mark and mark not in result else '')}{result} | {sec} | {shots} |")
    lines.append("")
    if session.get("memory"):
        lines += ["<details><summary>memory with the session</summary>", "", "```", session["memory"].strip(), "```", "", "</details>", ""]
    if session.get("session_errors", "").strip():
        lines += ["<details><summary>errors of the session in the journal</summary>", "", "```",
                  session["session_errors"].strip()[:3000], "```", "", "</details>", ""]
    return lines


def soak_section(soak):
    """the soak: what was done, how long, what the machine did, and the numbers to read"""
    if not soak:
        return []
    f, l = soak.get("first") or {}, soak.get("last") or {}
    mb = lambda kb: "?" if kb is None else f"{kb / 1024:.0f}"
    lines = ["### The soak", "",
             f"The session, used at random for **{soak['minutes']} of {soak['wanted_minutes']} minutes** (seed `{soak['seed']}`: the same "
             "seed gives the same actions). The keys are those of the image's sway config, in the order that a random generator picks; "
             "every minute the health of the machine was sampled, every five a screenshot was taken.", "",
             "| what | value |", "|---|---|",
             f"| actions | {', '.join(f'{k} {v}' for k, v in sorted((soak.get('actions') or {}).items())) or 'none'} (errors of the test: {soak.get('action_errors', 0)}) |",
             f"| samples / locks and unlocks / most windows at once | {soak.get('samples', 0)} / {soak.get('locks', 0)} / {soak.get('windows_max', 0)} |",
             f"| memory available at the start / at the end / the lowest | {mb(f.get('mem_avail_kb'))} MB / {mb(l.get('mem_avail_kb'))} MB / {mb(soak.get('mem_avail_min_kb'))} MB |",
             f"| sway memory at the start / at the end | {mb(f.get('rss_sway_kb'))} MB / {mb(l.get('rss_sway_kb'))} MB |",
             f"| open files of sway | {f.get('fds_sway', '?')} / {l.get('fds_sway', '?')} |",
             f"| processes | {f.get('procs', '?')} / {l.get('procs', '?')} |",
             f"| errors in the journal | {f.get('journal_errors', '?')} / {l.get('journal_errors', '?')} |", ""]
    if soak.get("failures"):
        lines += ["**What stopped it:**", ""] + [f"- {x}" for x in soak["failures"]] + [""]
    if soak.get("notes"):
        lines += ["**To look at:**", ""] + [f"- {x}" for x in soak["notes"]] + [""]
    if soak.get("series"):
        lines += ["<details><summary>the machine every 15 minutes</summary>", "", "| minute | memory free MB | sway MB | browser MB | terminals MB | windows | load |", "|---|---|---|---|---|---|---|"]
        for x in soak["series"]:
            lines.append(f"| {int((x.get('t') or 0) // 60)} | {mb(x.get('mem_avail_kb'))} | {mb(x.get('rss_sway_kb'))} | "
                         f"{mb(x.get('rss_brave_kb'))} | {mb(x.get('rss_terminals_kb'))} | {x.get('windows')} | {x.get('load1')} |")
        lines += ["", "</details>", ""]
    if soak.get("journal_errors_text", "").strip():
        lines += ["<details><summary>the errors in the journal of the whole boot, counted</summary>", "", "```", soak["journal_errors_text"].strip()[:3500], "```", "", "</details>", ""]
    lines += ["The whole series (`soak/timeseries.jsonl`), the log of every action (`soak/actions.log`) and a screenshot every five minutes (`soak/shots/`) are in the artifact.", ""]
    return lines


def updates_section(up):
    """what the installed system's policy let in when it was asked to update"""
    if not up or not any(k in up for k in ("unsigned_candidate", "other_registry", "stable")):
        return []
    word = {"ok": "accepted and staged", "policy": "rejected by the policy", "network": "not reached (the registry could not be contacted)"}
    rows = [("an unsigned image of the quarkos repository", "unsigned_candidate", "rejected by the policy"),
            ("an image of another registry (quay.io)", "other_registry", "rejected by the policy"),
            ("the signed `stable` image, the one that machines follow", "stable", "accepted and staged")]
    lines = ["### Updating the installed system", "",
             "`bootc switch` asked on the booted machine, with the policy that the image ships (reject everything, accept "
             "`ghcr.io/htcosta/quarkos` only when signed with the quarkos key).", "", "| asked to update to | answer | wanted |", "|---|---|---|"]
    for title, key, wanted in rows:
        got = up.get(key, "not asked")
        lines.append(f"| {title} | {word.get(got, got)} | {wanted} |")
    if up.get("stable_staged") not in (None, "none"):
        lines += ["", f"Staged after that: `{up['stable_staged']}`; `stable` is `{up.get('expected_stable') or 'unknown'}`."]
    return lines + [""]


def render_report(metrics, failures, notes, files, details=None):
    boot, an, mem = metrics["boot"], metrics["analyze"], metrics["memory"]
    verdict_line = "**PASS**" if not failures else "**FAIL**: " + "; ".join(failures)
    lines = [f"## Virtual machine test of {metrics['image']}", "", verdict_line, "",
             boot.get("how") or "Phase 1: the image installed to an unencrypted disk by `bootc install`, booted with Secure Boot on, a test overlay for the serial console (see build/testing).", "",
             "### Boot", "", "| step | time |", "|---|---|",
             *([f"| start of the machine to the disk being unlocked ({boot.get('unlock')}) | {_f(boot.get('unlock_typed_s'))} |"]
               if boot.get("unlock") not in (None, "none") and boot.get("unlock_typed_s") is not None else []),
             f"| start of the machine to the login on the serial console (the operating system is up) | {_f(boot.get('getty_up_s'))} |",
             f"| start of the machine to a shell on the serial console | {_f(boot.get('shell_ready_s'))} |",
             f"| start of the machine to the login screen on screen (frames) | {_f(boot.get('greeter_visible_s'))} |",
             f"| kernel start to greetd active (guest clock) | {_f(boot.get('greetd_active_s'))} |",
             f"| start of the machine to systemd settled ({boot.get('system_state')}) | {_f(boot.get('system_running_s'))} |",
             f"| poweroff command to the machine gone | {_f(boot.get('shutdown_s'))} |", "",
             f"`systemd-analyze`: kernel {_f(an.get('kernel'))}, initrd {_f(an.get('initrd'))}, userspace {_f(an.get('userspace'))}, total {_f(an.get('total'))}", "",
             "### The machine", "", "| what | value |", "|---|---|",
             f"| kernel | {metrics['kernel']} |",
             f"| packages (rpm) | {metrics['packages']['rpm_count']} |",
             f"| memory used after boot / after {boot.get('idle_s', 60)} s idle | {mem.get('used_mb', '?')} MB / {mem.get('idle_used_mb', '?')} MB (of {mem.get('total_mb', '?')} MB) |",
             f"| processes / open files | {metrics['processes']} / {metrics['open_files']} |",
             f"| size of /usr | {metrics['disk']['usr_kb'] / 1024:.0f} MB |",
             f"| listening sockets | {metrics['ports']['listening']} |",
             f"| setuid files | {metrics['suid']['count']} |",
             f"| enabled unit files / running services / failed | {metrics['units']['enabled_unit_files']} / {metrics['units']['running_services']} / {metrics['units']['failed_count']} |",
             f"| loaded kernel modules | {metrics['modules']['loaded']} |",
             f"| SELinux | {metrics['selinux']['mode']}, {metrics['selinux']['enforced_denials']} enforced and {metrics['selinux']['permissive_denials']} permissive denials |",
             f"| Secure Boot / kernel lockdown | {'on' if metrics['secureboot']['enabled'] else 'OFF'} / {metrics['secureboot']['lockdown'] or '?'} |",
             f"| journal errors / warnings this boot | {metrics['journal']['errors']} / {metrics['journal']['warnings']} |",
             *([f"| encrypted volume | {metrics['luks']['keyslots']} key slots, TPM2 token {'yes' if metrics['luks']['tpm2_token'] else 'no'} |"]
               if metrics["luks"]["devices"] else []),
             f"| quarkos check audit | {('%(ok)d OK, %(fail)d FAIL, %(skip)d SKIP' % metrics['audit']) if metrics['audit'] else 'no result'} |", ""]
    if notes:
        lines += ["### To look at", ""] + [f"- {n}" for n in notes] + [""]
    known = [f"`{u}`: {why}" for u, why in EXPECTED_UNITS.items() if u in metrics["units"]["not_clean"]]
    if known:
        lines += ["### Known and meant", ""] + [f"- {k}" for k in known] + [""]
    lines += session_section(metrics.get("session")) + soak_section(metrics.get("soak")) + updates_section(metrics.get("updates"))
    for title, body in (details or {}).items():
        if body.strip():
            lines += [f"<details><summary>{title}</summary>", "", "```", body.strip()[:4000], "```", "", "</details>", ""]
    lines += ["### Files", "", ", ".join(f"`{f}`" for f in files), "",
              "The times come from a virtual machine on a shared runner: compare them with the same numbers of the previous release, not with a real computer.", ""]
    return "\n".join(lines)
