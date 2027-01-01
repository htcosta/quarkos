#!/usr/bin/env python3
"""Boot an installed quarkos disk twice and check an add-on on it (ci/vm/addon-checks.sh): install it,
reboot, and look again. Writes addons.md and addons.json to --out; the exit status is 1 on a failure.
A vendor server that does not answer is a note and not a failure.
    run_addons.py --disk disk.img --out vm-out --code OVMF_CODE --vars OVMF_VARS
The disk is changed: give it a copy."""
import argparse
import json
import os
import shutil
import sys
import tempfile
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vmlib  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DROPINS = "quarkos-dns quarkos-firewall quarkos-setup"
# what each phase must answer: key -> the only good value
INSTALL = {"libraries_missing": "000", "command_runs": "yes", "image_link_twingated": "yes", "image_link_notifier": "yes",
           "notifier_wanted": "yes", "boot_on": "yes", "dropins": DROPINS, "dns_unit_loaded": "loaded",
           "dns_unit_state": "active", "restart_loop": "no", "fwshim_bound": "yes", "fwshim_says": "running", "namespace_errors": "0", "status_check": "yes", "verify": "yes", "audit_fail": "0", "denials": "0", "old_layout": "yes"}
AFTER = {"boot_sync": "0", "support_back": "yes", "dropins": DROPINS, "dns_unit_loaded": "loaded", "dns_unit_state": "active",
         "restart_loop": "no", "fwshim_bound": "yes", "fwshim_says": "running", "namespace_errors": "0", "status_check": "yes",
         "verify": "yes", "update_runs": "yes", "denials": "0", "removed": "yes", "left_behind": "0", "unit_gone": "not-found"}


def parse(text):
    """the key=value lines of a phase; other lines (a log) are kept apart"""
    values, log = {}, []
    for line in text.replace("\r", "").splitlines():
        key, eq, value = line.partition("=")
        if eq and key.replace("_", "").isalnum() and key.islower():
            values[key] = value.strip()
        elif line.startswith("log: "):
            log.append(line[5:])
    return values, log


def verdict(install, after):
    """(failures, notes)"""
    if install.get("install") == "network":
        return [], ["the vendor's server did not answer: the add-on was not checked"]
    if install.get("install") != "ok":
        return ["the add-on did not install"], []
    failures, notes = [], []
    for phase, want, got in (("after the install", INSTALL, install), ("after the reboot", AFTER, after)):
        for key, value in want.items():
            if got.get(key) != value:
                failures.append(f"{phase}: {key} is {got.get(key, 'not reported')!r}, not {value!r}")
        # no account: twingated need not stay up. Said, not failed
        if got.get("service_state") != "active":
            notes.append(f"{phase}: twingate.service is {got.get('service_state', 'not reported')} (no account is signed in)")
    return failures, notes


def report(install, after, failures, notes):
    lines = ["## Add-on check: Twingate", "", "FAILED" if failures else "passed", ""]
    lines += [f"- {f}" for f in failures] + [f"- note: {n}" for n in notes]
    lines += ["", "| check | after the install | after the reboot |", "|---|---|---|"]
    for key in list(install) + [k for k in after if k not in install]:
        lines.append(f"| {key} | {install.get(key, '')} | {after.get(key, '')} |")
    return "\n".join(lines) + "\n"


def boot(args, varsfile, phase):
    """one boot of the disk: the checks of a phase, then power off"""
    work = tempfile.mkdtemp(prefix="vm")
    vm = vmlib.Vm(args.disk, work, args.code, varsfile, args.memory, args.cpus)
    try:
        vm.start()
        guest = vmlib.Guest(vm.serial)
        guest.wait_up(args.boot_timeout)
        guest.wait_ready(60)
        guest.setup()
        guest.run("timeout 240 systemctl is-system-running --wait", 260)
        with open(os.path.join(HERE, "addon-checks.sh"), "rb") as fh:
            guest.put("/tmp/addon-checks.sh", fh.read())
        _, text = guest.run(f"bash /tmp/addon-checks.sh {phase} 2>&1", 1800)
        _, journal = guest.run("journalctl -b --no-pager -u 'quarkos-*' -u twingate.service | tail -150", 60)
        with open(os.path.join(args.out, f"addons-journal-{phase}.txt"), "w", encoding="utf-8") as fh:
            fh.write(journal)
        guest.serial.write("systemctl poweroff\n")
        vm.proc.wait(240)
        return text
    finally:
        vm.stop()
        if os.path.exists(os.path.join(work, "serial.log")):
            shutil.copy(os.path.join(work, "serial.log"), os.path.join(args.out, f"addons-serial-{phase}.log"))
        shutil.rmtree(work, ignore_errors=True)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--disk", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--code", required=True)
    ap.add_argument("--vars", required=True)
    ap.add_argument("--memory", type=int, default=4096)
    ap.add_argument("--cpus", type=int, default=2)
    ap.add_argument("--boot-timeout", type=int, default=420)
    args = ap.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    state = tempfile.mkdtemp(prefix="vmvars")
    varsfile = os.path.join(state, "vars.fd")
    shutil.copy(args.vars, varsfile)
    install, after, log, error = {}, {}, [], ""
    try:
        install, log = parse(boot(args, varsfile, "install"))
        if install.get("install") == "ok":
            after, more = parse(boot(args, varsfile, "after"))
            log += more
    except Exception:
        error = traceback.format_exc()
    finally:
        shutil.rmtree(state, ignore_errors=True)
    failures, notes = verdict(install, after)
    if error:
        failures.append("the check itself stopped: " + error.strip().splitlines()[-1])
    text = report(install, after, failures, notes) + ("\n```\n" + "\n".join(log) + "\n```\n" if log else "")
    with open(os.path.join(args.out, "addons.md"), "w", encoding="utf-8") as fh:
        fh.write(text)
    with open(os.path.join(args.out, "addons.json"), "w", encoding="utf-8") as fh:
        json.dump({"install": install, "after": after, "failures": failures, "notes": notes}, fh, indent=1)
    print(text)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
