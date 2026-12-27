#!/usr/bin/env python3
"""Boot a disk that has the image on it, in a virtual machine, and measure it.
    run_boot.py --disk disk.img --out vm-out --code OVMF_CODE.fd --vars OVMF_VARS.fd --image REF
The machine boots with Secure Boot on. A screenshot is taken all the time from the start, so that the time
to the login screen is read off the screen and not guessed. On the serial console a root shell (the test
overlay, ci/vm/overlay) runs ci/vm/guest-collect.sh. Written to --out: metrics.json, report.md, the serial
log, every screen that changed, the raw output of the guest, one file for each part of it.
Exit status 1 when the verdict has failures; whatever was measured is written in any case."""
import argparse
import json
import os
import shutil
import sys
import tempfile
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import report  # noqa: E402
import vmlib  # noqa: E402


def write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--disk", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--code", required=True, help="OVMF firmware code with Secure Boot")
    ap.add_argument("--vars", required=True, help="OVMF variables template with the Microsoft keys enrolled")
    ap.add_argument("--image", default="(unknown)")
    ap.add_argument("--unlock", default="none", choices=["none", "passphrase", "tpm", "tpm-pin"],
                    help="how the installed disk unlocks: the secret is typed at the prompt (none and tpm type nothing)")
    ap.add_argument("--secret", default="", help="the passphrase or the PIN to type")
    ap.add_argument("--tpm-socket", default=None, help="the control socket of a running swtpm")
    ap.add_argument("--keep-vars", action="store_true", help="use --vars as it is (the firmware state of an earlier run), not a copy")
    ap.add_argument("--session-user", default="", help="log in at the greeter as this user and press the keys of the sway config")
    ap.add_argument("--session-password", default="")
    ap.add_argument("--soak-minutes", type=int, default=0, help="after the session test, use the session at random for this long")
    ap.add_argument("--soak-seed", type=int, default=0)
    ap.add_argument("--update-checks", default="", help="an unsigned image of the quarkos repository: ask the installed system to update to it, to another registry and to stable")
    ap.add_argument("--how", default="", help="the sentence that says how this machine was made, for the report")
    ap.add_argument("--memory", type=int, default=4096)
    ap.add_argument("--cpus", type=int, default=2)
    ap.add_argument("--boot-timeout", type=int, default=420)
    ap.add_argument("--idle", type=int, default=60, help="seconds of rest before the second look at memory")
    args = ap.parse_args(argv)

    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    # a short path: unix sockets have a limit of about 100 characters
    work = tempfile.mkdtemp(prefix="vm")
    if args.keep_vars:
        varsfile = args.vars
    else:
        varsfile = os.path.join(work, "vars.fd")
        shutil.copy(args.vars, varsfile)
    vm = vmlib.Vm(args.disk, work, args.code, varsfile, args.memory, args.cpus, args.tpm_socket)
    session_result, soak_result = None, None
    boot, sections, idle_memory, raw_collect, error = {"idle_s": args.idle, "how": args.how, "unlock": args.unlock}, {}, None, "", None
    poller = None
    try:
        vm.start()
        poller = vmlib.FramePoller(vm.qmp, os.path.join(out, "frames"), vm.t0)
        poller.start()
        guest = vmlib.Guest(vm.serial)
        typed = vmlib.unlock(vm.serial, args.unlock, args.secret, args.boot_timeout)
        if typed is not None:
            boot["unlock_typed_s"] = typed - vm.t0
        boot["getty_up_s"] = guest.wait_up(args.boot_timeout) - vm.t0
        boot["shell_ready_s"] = guest.wait_ready(60) - vm.t0
        guest.setup()
        rc, state = guest.run("timeout 240 systemctl is-system-running --wait", 260)
        boot["system_state"], boot["system_running_s"] = state.strip().splitlines()[-1] if state.strip() else "", vm.elapsed()
        time.sleep(15)  # the login screen has been drawn by now
        raw = os.path.join(work, "final.ppm")
        vm.qmp.screendump(raw)
        with open(raw, "rb") as fh:
            ppm = fh.read()
        with open(os.path.join(out, "greeter.png"), "wb") as fh:
            fh.write(vmlib.ppm_to_png(ppm))
        ref = vmlib.frame_signature(ppm)
        poller.stop()
        boot["greeter_visible_s"] = vmlib.first_stable_match(poller.frames, ref)
        boot["greeter_brightness"] = round(vmlib.brightness(ref), 3)
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "guest-collect.sh"), "rb") as fh:
            guest.put("/tmp/collect.sh", fh.read())
        rc, raw_collect = guest.run("bash /tmp/collect.sh", 600)
        sections = vmlib.parse_sections(raw_collect)
        # who answers which kind of name: it makes two links for a moment and removes them again
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "dns-routing-check.sh"), "rb") as fh:
            guest.put("/tmp/dns-check.sh", fh.read())
        rc, sections["dnsrouting"] = guest.run("bash /tmp/dns-check.sh 2>&1", 120)
        if args.update_checks:
            # what the installed system lets update it: it stages the signed stable image at the end
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "update-checks.sh"), "rb") as fh:
                guest.put("/tmp/update-checks.sh", fh.read())
            rc, text = guest.run(f"bash /tmp/update-checks.sh {args.update_checks} 2>&1", 2700)
            sections["updates"] = text + f"\nexpected_stable={report.registry_digest('ghcr.io/htcosta/quarkos', 'stable') or ''}\n"
        if args.session_user:
            import session
            after = None
            if args.soak_minutes:
                import soak
                after = lambda s, config: soak.run(s, config, args.soak_minutes, args.soak_seed, out)  # noqa: E731
                # set before the login: sway has a file capability, so it is not dumpable, and the
                # kernel fixes that when it starts. Without this a crash leaves soak.py no core
                guest.run("sysctl -w fs.suid_dumpable=2", 30)
            session_result = session.run(vm, guest, out, args.session_user, args.session_password, after=after)
            soak_result = session_result.pop("after", None)
        time.sleep(args.idle)
        rc, idle_memory = guest.run("free -m", 30)
        t = time.monotonic()
        guest.serial.write("systemctl poweroff\n")
        try:
            vm.proc.wait(180)
            boot["shutdown_s"] = time.monotonic() - t
        except Exception:  # still running after three minutes: reported as no time
            boot["shutdown_s"] = None
    except Exception:
        error = traceback.format_exc()
        try:  # what the screen shows when it went wrong
            raw = os.path.join(work, "error.ppm")
            vm.qmp.screendump(raw)
            with open(raw, "rb") as fh:
                with open(os.path.join(out, "screen-at-failure.png"), "wb") as png:
                    png.write(vmlib.ppm_to_png(fh.read()))
        except Exception:
            pass
    finally:
        if poller:
            poller.stop()
        vm.stop()
        for name in ("serial.log", "qemu.log"):
            if os.path.exists(os.path.join(work, name)):
                shutil.copy(os.path.join(work, name), os.path.join(out, name))
        shutil.rmtree(work, ignore_errors=True)

    write(os.path.join(out, "collect.txt"), raw_collect)
    os.makedirs(os.path.join(out, "sections"), exist_ok=True)
    for name, body in sections.items():
        write(os.path.join(out, "sections", name + ".txt"), body + "\n")
    metrics = report.build_metrics(args.image, sections, boot, idle_memory, session_result, soak_result)
    failures = report.verdict(metrics)
    if error:
        failures.append("the test itself stopped: " + error.strip().splitlines()[-1])
        write(os.path.join(out, "error.txt"), error)
    notes = report.anomalies(metrics)
    files = sorted(f for f in os.listdir(out) if not f.startswith("."))
    write(os.path.join(out, "metrics.json"), json.dumps(dict(metrics, verdict=failures, notes=notes), indent=1, sort_keys=True) + "\n")
    details = {"disks and encryption": sections.get("storage", ""), "bootloader and the ESP": sections.get("bootloader", ""), "SELinux denials": sections.get("selinux-denials", ""), "setuid files": sections.get("suid", ""),
               "units that are not cleanly running or stopped": sections.get("units-not-clean", ""),
               "why those units are not clean": sections.get("units-not-clean-journal", ""), "DNS": sections.get("dns", ""),
               "journal errors this boot": sections.get("journal-errors", ""), "journal warnings this boot": sections.get("journal-warnings", ""),
               "kernel warnings": sections.get("kernel-messages", "")}
    write(os.path.join(out, "report.md"), report.render_report(metrics, failures, notes, files, details))
    print(open(os.path.join(out, "report.md"), encoding="utf-8").read())
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
