#!/usr/bin/env python3
"""Boot an installed quarkos disk and check the add-ons on it, by one of three plans:
  all       every add-on: install, the 1Password app on the desktop, reboot, update, remove
  package   the signed add-ons package, from the registry that ci/stages/vmaddons.sh serves
  upgrade   the disk holds a release: install add-ons, upgrade to the image under test, roll back
The checks run in the guest (ci/vm/addon-*.sh) and print one line each. Writes addons-PLAN.md and
addons-PLAN.json to --out; the exit status is 1 on a failure.
    run_addons.py --plan all --disk disk.img --out vm-out --code OVMF_CODE --vars OVMF_VARS
The disk is changed: give it one of its own."""
import argparse
import contextlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import session  # noqa: E402
import vmlib  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
USER, PASSWORD = "vmuser", "Vm-test-pass-42"
PACKAGES = "vmreg.test:5000/quarkos-addons"
JOURNAL = "journalctl -b --no-pager -u 'quarkos-*' -u netbird -u tailscaled -u twingate | tail -200"


class Report:
    def __init__(self):
        self.rows, self.log, self.done, self.expected = [], [], [], []

    def take(self, where, text):
        """the lines of a phase in the guest"""
        self.expected.append(where)
        for line in text.replace("\r", "").splitlines():
            kind, sep, rest = line.partition(": ")
            if not sep:
                continue
            if kind in ("ok", "FAIL", "net"):
                self.rows.append((where, kind, rest.strip().rstrip(":")))
            elif kind == "done":
                self.done.append(where)
            elif kind == "log":
                self.log.append(f"[{where}] {rest}")

    def add(self, where, name, good, detail=""):
        self.rows.append((where, "ok" if good else "FAIL", name if good or not detail else f"{name}: {detail}"))

    def failures(self):
        failed = [f"{where}: {text}" for where, kind, text in self.rows if kind == "FAIL"]
        failed += [f"{where}: the phase did not finish" for where in self.expected if where not in self.done]
        if not self.expected:
            failed.append("no phase ran")
        return failed

    def notes(self):
        return [f"{where}: the vendor's server did not answer for {text}" for where, kind, text in self.rows if kind == "net"]

    def markdown(self, plan):
        failed, notes = self.failures(), self.notes()
        passed = sum(1 for _, kind, _ in self.rows if kind == "ok")
        lines = [f"## Add-on checks: {plan}", "", f"{'FAILED' if failed else 'passed'}: {passed} checks ok, {len(failed)} failed", ""]
        lines += [f"- {f}" for f in failed] + [f"- note: {n}" for n in notes]
        lines += ["", "<details><summary>Every check</summary>", ""]
        lines += [f"- {kind} [{where}] {text}" for where, kind, text in self.rows]
        lines += ["", "</details>"]
        if self.log:
            lines += ["", "```", *self.log, "```"]
        return "\n".join(lines) + "\n"


class Machine:
    def __init__(self, args, report, varsfile):
        self.args, self.report, self.varsfile = args, report, varsfile
        self.vm = self.guest = None

    @contextlib.contextmanager
    def boot(self, label):
        """one boot of the disk, ended by a power off"""
        work = tempfile.mkdtemp(prefix="vm")
        self.vm = vmlib.Vm(self.args.disk, work, self.args.code, self.varsfile, self.args.memory, self.args.cpus)
        try:
            self.vm.start()
            self.guest = vmlib.Guest(self.vm.serial)
            self.guest.wait_up(self.args.boot_timeout)
            self.guest.wait_ready(60)
            self.guest.setup()
            self.guest.run("timeout 240 systemctl is-system-running --wait", 260)
            # an update of the system by itself would change the image under the test
            session.stay_on_this_image(self.guest)
            yield
            _, journal = self.guest.run(JOURNAL, 60)
            with open(os.path.join(self.args.out, f"addons-journal-{label}.txt"), "w", encoding="utf-8") as fh:
                fh.write(journal)
            self.guest.serial.write("systemctl poweroff\n")
            self.vm.proc.wait(300)
        finally:
            self.vm.stop()
            if os.path.exists(os.path.join(work, "serial.log")):
                shutil.copy(os.path.join(work, "serial.log"), os.path.join(self.args.out, f"addons-serial-{label}.log"))
            shutil.rmtree(work, ignore_errors=True)

    def put(self, name, path=None):
        with open(path or os.path.join(HERE, name), "rb") as fh:
            self.guest.put(f"/tmp/{name}", fh.read())

    def phase(self, where, script, *words, timeout=3000):
        self.put("addon-lib.sh")
        self.put(script)
        _, text = self.guest.run(f"bash /tmp/{script} {' '.join(words)} 2>&1", timeout)
        self.report.take(where, text)
        print(f"== {where}\n{text}", flush=True)


def onepassword_app(machine):
    """log in on the desktop and start the 1Password app: a window, in its own SELinux domain"""
    guest, report, where = machine.guest, machine.report, "desktop"
    desktop = session.Session(machine.vm, guest, machine.args.out, USER, PASSWORD)
    if not desktop.log_in():
        report.add(where, "log in at the greeter", False, "the session did not start")
        return
    _, since = guest.run("date +%s", 20)
    desktop.niri("action spawn -- 1password")
    window, deadline = None, time.monotonic() + 120
    while window is None and time.monotonic() < deadline:
        time.sleep(3)
        window = next((w for w in desktop.windows() or [] if "1password" in f"{w['app_id']} {w['name']}".lower()), None)
    report.add(where, "the 1Password app opens a window", window, "no window after 120 s")
    time.sleep(10)
    desktop.shot("1password")
    _, labels = guest.run("ps -eo label=,comm= | grep -i ' 1password' | head -3", 30)
    report.add(where, "the app runs in its SELinux domain", "quarkos_addonapp_t" in labels, labels.strip()[:160] or "no process")
    _, text = guest.run(f"bash -c '. /tmp/addon-lib.sh; no_denials \"the app: no SELinux denials\" @{since.split()[-1]}'", 60)
    report.take(where, text + "\ndone: desktop")


def plan_all(machine):
    with machine.boot("install"):
        machine.phase("install", "addon-checks.sh", "install")
        onepassword_app(machine)
    with machine.boot("after"):
        for phase in ("after", "lifecycle", "remove"):
            machine.phase(phase, "addon-checks.sh", phase)


def retag(tag):
    """what the publisher does: "latest" is moved to another package (a copy of the manifest)"""
    subprocess.run(["skopeo", "copy", "--src-tls-verify=false", "--dest-tls-verify=false", "--preserve-digests",
                    f"docker://{PACKAGES}:{tag}", f"docker://{PACKAGES}:latest"], check=True, capture_output=True)


def plan_package(machine):
    retag("s10")
    with machine.boot("package"):
        machine.put("test.pub", machine.args.pub)
        machine.phase("trust", "addon-package-checks.sh", "trust", "/tmp/test.pub")
        for tag, why in (("u11", "unsigned"), ("w12", "wrong-key"), ("o9", "older")):
            retag(tag)
            machine.phase(why, "addon-package-checks.sh", "refused", why)
        retag("s13")
        machine.phase("change", "addon-package-checks.sh", "change")
        retag("s14")
        machine.phase("gone", "addon-package-checks.sh", "gone")
    with machine.boot("package-after"):
        machine.phase("after", "addon-package-checks.sh", "after")


def plan_upgrade(machine):
    for label, phase in (("release", "old"), ("upgraded", "new"), ("rolled-back", "rolledback")):
        with machine.boot(label):
            machine.phase(label, "addon-upgrade-checks.sh", phase)


PLANS = {"all": plan_all, "package": plan_package, "upgrade": plan_upgrade}


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True, choices=sorted(PLANS))
    ap.add_argument("--disk", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--code", required=True)
    ap.add_argument("--vars", required=True)
    ap.add_argument("--pub", help="the public key of the test packages (plan package)")
    ap.add_argument("--memory", type=int, default=4096)
    ap.add_argument("--cpus", type=int, default=2)
    ap.add_argument("--boot-timeout", type=int, default=420)
    args = ap.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    state = tempfile.mkdtemp(prefix="vmvars")
    varsfile = os.path.join(state, "vars.fd")
    shutil.copy(args.vars, varsfile)
    report, error = Report(), ""
    try:
        PLANS[args.plan](Machine(args, report, varsfile))
    except Exception:
        error = traceback.format_exc()
        print(error)
    finally:
        shutil.rmtree(state, ignore_errors=True)
    if error:
        report.add(args.plan, "the check itself stopped", False, error.strip().splitlines()[-1])
        report.expected.append(args.plan)
        report.done.append(args.plan)
    text = report.markdown(args.plan)
    with open(os.path.join(args.out, f"addons-{args.plan}.md"), "w", encoding="utf-8") as fh:
        fh.write(text)
    with open(os.path.join(args.out, f"addons-{args.plan}.json"), "w", encoding="utf-8") as fh:
        json.dump({"checks": report.rows, "failures": report.failures(), "notes": report.notes()}, fh, indent=1)
    print(text)
    return 1 if report.failures() else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
