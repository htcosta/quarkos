#!/usr/bin/env python3
"""Install the image from the installer ISO in a virtual machine, and boot what was installed.
    run_install.py --iso quarkos-installer.iso --disk disk.img --out vm-out --code CODE.fd --vars VARS.fd
The machine boots the ISO with Secure Boot on. On the serial console of the live system (the test
additions of ci/stages/vminstall.sh) a root shell runs the real installer, quarkos-install, from an answers
file: the disk is partitioned and encrypted, the image is unpacked and installed, the account is made. Then
the machine is turned off, and the disk is booted without the ISO (run_boot.py), the same way as the
installed system is measured in phase 1; with a passphrase or a PIN typed at the prompt, and with the
TPM that the installer sealed the key to. Written to --out: the report of the boot, with the install on
top of it, the log of the installer, the serial log of both runs, and every screen that changed.
Exit status 1 when the install or the boot fails."""
import argparse
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_boot  # noqa: E402
import vmlib  # noqa: E402
import walk  # noqa: E402


def write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def answers_file(unlock, passphrase, pin, password, target=""):
    """what a person would answer, in the answers file of quarkos-install (installer/internal/answers).
    target is the image that the installed system follows for updates (empty: the one of the release)"""
    lines = (['[image]', f'target = "{target}"', ""] if target else []) + ['[disk]', 'device = "/dev/vda"', "",
             "[encryption]", f'passphrase = "{passphrase}"', f'unlock = "{unlock if unlock != "none" else "passphrase"}"',
             "recovery_key = false"]
    if unlock == "tpm-pin":
        lines.append(f'pin = "{pin}"')
    lines += ["", "[user]", 'name = "tester"', f'password = "{password}"', "",
              "[host]", 'name = "quarkos"', "", "[locale]", 'keymap = "us"', 'timezone = "UTC"', ""]
    return "\n".join(lines)


def install(args, out, secrets_):
    """the first machine: the live system of the ISO, and the installer in it. Returns the facts of the run"""
    work = tempfile.mkdtemp(prefix="vi")
    varsfile = args.vars if args.keep_vars else os.path.join(work, "vars.fd")
    if not args.keep_vars:
        shutil.copy(args.vars, varsfile)
    # the update test uses this function too, with arguments of its own: it keeps the CD
    iso_as = getattr(args, "iso_as", "cdrom")
    vm = vmlib.Vm(args.disk, work, args.code, varsfile, args.memory, args.cpus, args.tpm_socket, cdrom=args.iso, iso_as=iso_as)
    facts, poller = {"ok": False, "iso_as": iso_as}, None
    try:
        vm.start()
        poller = vmlib.FramePoller(vm.qmp, os.path.join(out, "frames-install"), vm.t0, interval=3)
        poller.start()
        guest = vmlib.Guest(vm.serial)
        facts["live_up_s"] = guest.wait_up(args.boot_timeout) - vm.t0
        facts["live_shell_s"] = guest.wait_ready(60) - vm.t0
        guest.setup()
        time.sleep(5)
        raw = os.path.join(work, "live.ppm")
        vm.qmp.screendump(raw)
        with open(raw, "rb") as fh, open(os.path.join(out, "installer-screen.png"), "wb") as png:
            png.write(vmlib.ppm_to_png(fh.read()))
        if args.interactive:
            # the installer as a person uses it: its pages on the console keyboard, no answers file
            t = time.monotonic()
            walked = walk.run(vm, guest, out, "tester", secrets_[2], secrets_[0], timeout=args.install_timeout)
            facts.update(install_s=time.monotonic() - t, install_rc=0 if walked["ok"] else 1, walk=walked)
            if not walked["ok"]:
                raise RuntimeError(walked.get("error", "the walk through the installer failed"))
            if not walked["recovery_key"]:
                raise RuntimeError("the page at the end of the install shows no recovery key")
            facts["recovery_key"] = walked["recovery_key"]
            rc2, log = guest.run("cat /run/quarkos-install.log", 60)
            write(os.path.join(out, "install.log"), log + "\n")
        else:
            guest.put("/root/answers.toml", answers_file(args.unlock, *secrets_, getattr(args, "image_target", "")).encode())
            rc, check = guest.run("quarkos-install check /root/answers.toml", 60)
            facts["check"] = check
            if rc != 0:
                raise RuntimeError("the installer does not accept the answers file: " + check)
            t = time.monotonic()
            rc, text = guest.run("quarkos-install --answers /root/answers.toml --yes --log /root/install.log", args.install_timeout)
            facts["install_s"] = time.monotonic() - t
            facts["install_rc"] = rc
            write(os.path.join(out, "install-output.txt"), text + "\n")
            rc2, log = guest.run("cat /root/install.log", 60)
            write(os.path.join(out, "install.log"), log + "\n")
            if rc != 0:
                raise RuntimeError(f"quarkos-install ended with status {rc}")
        guest.run("sync", 60)
        guest.serial.write("systemctl poweroff\n")
        vm.proc.wait(180)
        facts["ok"] = True
    except Exception:
        facts["error"] = traceback.format_exc()
        try:
            raw = os.path.join(work, "error.ppm")
            vm.qmp.screendump(raw)
            with open(raw, "rb") as fh, open(os.path.join(out, "screen-at-install-failure.png"), "wb") as png:
                png.write(vmlib.ppm_to_png(fh.read()))
        except Exception:
            pass
    finally:
        if poller:
            poller.stop()
        vm.stop()
        if os.path.exists(os.path.join(work, "serial.log")):
            shutil.copy(os.path.join(work, "serial.log"), os.path.join(out, "serial-install.log"))
        shutil.rmtree(work, ignore_errors=True)
    return facts, varsfile


def install_section(facts, unlock):
    ok = "ok" if facts["ok"] else "FAILED"
    lines = ["### The install (the installer ISO and `quarkos-install`)", "", f"- unlock way: **{unlock}**; install **{ok}**",
             f"- ISO attached as {'a USB stick (xHCI), so the firmware booted its GPT' if facts.get('iso_as') == 'usb' else 'a CD (El Torito boot record)'}; "
             f"booted to the login on the serial console: {facts.get('live_up_s', float('nan')):.1f} s",
             f"- {'`quarkos-install` on the keyboard' if facts.get('walk') else '`quarkos-install --answers`'}: "
             f"{facts.get('install_s', float('nan')):.0f} s, status {facts.get('install_rc')}", ""]
    walked = facts.get("walk")
    if walked:
        lines += ["The pages, on the keyboard (a screenshot of each is in `installer-pages/`):", "", "| page | seconds from the first page | screen |", "|---|---|---|"]
        lines += [f"| {p['name']} | {p['at_s']} | `installer-pages/{p['shot']}` |" for p in walked["pages"]]
        lines += ["", "The disk is then unlocked with the **recovery key** that the last page showed, which proves that the key is real.", ""]
    if facts.get("error"):
        lines += ["```", facts["error"].strip()[-1500:], "```", ""]
    return "\n".join(lines)


def dump_boot(disk, out, label):
    """What is on the boot partition of the disk (the loader entries, the GRUB configuration and its
    environment), read from the file of the disk on the host, with the machine stopped. For whoever
    reads a boot that went wrong; it never fails the test"""
    folder = os.path.join(out, "boot-partition", label)
    os.makedirs(folder, exist_ok=True)
    mnt = tempfile.mkdtemp(prefix="vb")
    loop = subprocess.run(["sudo", "losetup", "-fP", "--show", "-r", disk], capture_output=True, text=True).stdout.strip()
    if not loop:
        return
    try:
        # the second partition of the layout that the installer makes is /boot
        if subprocess.run(["sudo", "mount", "-o", "ro", f"{loop}p2", mnt], capture_output=True).returncode != 0:
            return
        listing = subprocess.run(["sudo", "ls", "-laR", mnt], capture_output=True, text=True).stdout
        write(os.path.join(folder, "listing.txt"), listing[:20000])
        for rel in ("loader/entries", "loader.0/entries", "loader.1/entries", "grub2/grub.cfg", "grub2/grubenv", "grub2/user.cfg", "grub2/bootuuid.cfg"):
            src = os.path.join(mnt, rel)
            subprocess.run(["sudo", "bash", "-c", f"if [ -d '{src}' ]; then cp -rL '{src}' '{folder}/'; elif [ -f '{src}' ]; then mkdir -p '{folder}/{os.path.dirname(rel)}'; cp '{src}' '{folder}/{rel}'; fi"],
                           capture_output=True)
        subprocess.run(["sudo", "chown", "-R", f"{os.getuid()}:{os.getgid()}", folder], capture_output=True)
        subprocess.run(["sudo", "umount", mnt], capture_output=True)
    finally:
        subprocess.run(["sudo", "losetup", "-d", loop], capture_output=True)
        shutil.rmtree(mnt, ignore_errors=True)


def refusal_report(args, out, facts):
    """a TPM way on a machine without Secure Boot: the installer has to say no, and say why"""
    path = os.path.join(out, "install-output.txt")
    said = open(path, encoding="utf-8").read() if os.path.exists(path) else ""
    refused = not facts["ok"] and facts.get("install_rc") not in (0, None) and "Secure Boot is off" in said
    verdict = "**PASS**: the installer refused, as it must" if refused else "**FAIL**: the installer did not refuse a TPM way without Secure Boot"
    write(os.path.join(out, "report.md"), f"## Virtual machine test of {args.image}\n\n{verdict}\n\n"
          f"Phase 2, a negative test: a machine without Secure Boot, disk unlock **{args.unlock}**. The key would be sealed to nothing, "
          "so the installer must stop before it writes anything.\n\n" + install_section(facts, args.unlock)
          + "\nWhat the installer said:\n\n```\n" + said.strip()[-800:] + "\n```\n")
    write(os.path.join(out, "metrics.json"), json.dumps({"install": facts, "refused": refused}, indent=1) + "\n")
    print(open(os.path.join(out, "report.md"), encoding="utf-8").read())
    return 0 if refused else 1


def secure_boot_off_check(args, state, out, passphrase, pin):
    """The key that the installer sealed to the TPM must not come out when Secure Boot has been turned
    off after the install: the Secure Boot state is what it is sealed to. The disk then asks for the
    passphrase (a PIN first, in the PIN way), and the passphrase has to work: it is the key that is
    always there"""
    work = tempfile.mkdtemp(prefix="vo")
    varsfile = os.path.join(work, "vars.fd")
    shutil.copy(args.vars_nosb, varsfile)
    swtpm, sock = vmlib.start_swtpm(os.path.join(state, "tpm"))
    # fresh firmware variables have no boot entry: shim's fallback writes one and resets once
    vm = vmlib.Vm(args.disk, work, args.code_nosb, varsfile, 4096, 2, sock, no_reboot=False)
    result = {"refused": None, "fallback_works": False, "prompts": []}
    try:
        vm.start()
        m = vm.serial.wait(vmlib.prompt_or_up(), args.boot_timeout)
        first = m.group(1)
        if vmlib.Guest.UP in first:
            # the machine started without asking: the TPM released the key
            result["refused"] = False
            return result
        result["refused"] = True
        raw = os.path.join(work, "prompt.ppm")
        vm.qmp.screendump(raw)
        with open(raw, "rb") as fh, open(os.path.join(out, "secure-boot-off-prompt.png"), "wb") as png:
            png.write(vmlib.ppm_to_png(fh.read()))
        # the PIN way asks the PIN first, the TPM then refuses, and the passphrase is asked
        mark = vm.serial.mark()
        result["prompts"].append(first.lower())
        time.sleep(1)
        if "pin" in first.lower() and "passphrase" not in first.lower():
            vm.serial.write(pin + "\n")
            vm.serial.wait(r"(?i)passphrase for", 120, start=mark)
            result["prompts"].append("passphrase for")
            time.sleep(1)
        vm.serial.write(passphrase + "\n")
        guest = vmlib.Guest(vm.serial)
        guest.wait_up(args.boot_timeout)
        result["fallback_works"] = True
        guest.wait_ready(60)
        guest.serial.write("systemctl poweroff\n")
        try:
            vm.proc.wait(120)
        except subprocess.TimeoutExpired:
            pass  # the check has its answer; the machine is stopped below
    except Exception:
        result["error"] = traceback.format_exc().strip().splitlines()[-1]
        try:  # what the machine shows and what QEMU says it is doing, for whoever reads the failure
            raw = os.path.join(work, "failure.ppm")
            vm.qmp.screendump(raw)
            with open(raw, "rb") as fh, open(os.path.join(out, "secure-boot-off-failure.png"), "wb") as png:
                png.write(vmlib.ppm_to_png(fh.read()))
            write(os.path.join(out, "secure-boot-off-qemu-status.json"), json.dumps(vm.qmp.execute("query-status")) + "\n")
        except Exception:
            pass
    finally:
        vm.stop()
        swtpm.terminate()
        if os.path.exists(os.path.join(work, "serial.log")):
            shutil.copy(os.path.join(work, "serial.log"), os.path.join(out, "serial-secure-boot-off.log"))
        shutil.rmtree(work, ignore_errors=True)
    return result


def sb_off_verdict(check):
    if check["refused"] is None:
        return "the Secure Boot off check got no answer: the machine neither asked for a secret nor started" + (
            f" ({check['error']})" if check.get("error") else "")
    if check["refused"] is False:
        return "the disk unlocked by the TPM with Secure Boot turned off: the key is not tied to the Secure Boot state"
    if not check["fallback_works"]:
        return "with Secure Boot off the disk asked for the passphrase, but the passphrase did not unlock it" + (
            f" ({check['error']})" if check.get("error") else "")
    return ""


def sb_off_section(check):
    lines = ["### Secure Boot turned off after the install", "",
             "The same disk and the same TPM, started on firmware without Secure Boot. The key sealed to the TPM must not come out.", ""]
    if check["refused"] is None:
        lines.append("- **no answer**: the machine neither asked for a secret nor started")
    elif check["refused"] is False:
        lines.append("- **the TPM released the key**: the machine started without asking anything")
    else:
        lines.append(f"- the TPM refused (it asked: {', '.join(check['prompts']) or 'nothing'})")
        lines.append(f"- the passphrase unlocked the disk as the way in that is always there: **{'yes' if check['fallback_works'] else 'NO'}**")
    if check.get("error"):
        lines.append(f"- the check stopped: `{check['error']}`")
    return "\n".join(lines) + "\n"


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--iso", required=True)
    ap.add_argument("--iso-as", default="usb", choices=["usb", "cdrom"],
                    help="how the ISO is attached: a USB stick (dd'd ISO, boots through its GPT) or a CD (its boot record)")
    ap.add_argument("--disk", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--code", required=True)
    ap.add_argument("--vars", required=True)
    ap.add_argument("--image", default="(unknown)")
    ap.add_argument("--unlock", default="passphrase", choices=["passphrase", "tpm", "tpm-pin"])
    ap.add_argument("--secure-boot", default="on", choices=["on", "off"],
                    help="off: the machine has no Secure Boot at all (a TPM way is then expected to be refused by the installer)")
    ap.add_argument("--code-nosb", default="/usr/share/OVMF/OVMF_CODE_4M.fd", help="firmware without Secure Boot")
    ap.add_argument("--vars-nosb", default="/usr/share/OVMF/OVMF_VARS_4M.fd")
    ap.add_argument("--interactive", action="store_true", help="install through the pages of the interface on the keyboard, not an answers file")
    ap.add_argument("--soak-minutes", type=int, default=0, help="after the session test, use the session at random for this long")
    ap.add_argument("--soak-seed", type=int, default=0)
    ap.add_argument("--session", action="store_true", help="after the boot, log in at the greeter and press the keys of the sway config")
    ap.add_argument("--memory", type=int, default=6144)
    ap.add_argument("--cpus", type=int, default=4)
    ap.add_argument("--boot-timeout", type=int, default=420)
    ap.add_argument("--install-timeout", type=int, default=2400)
    ap.add_argument("--idle", type=int, default=60)
    ap.add_argument("--workdir", default=None, help="where the TPM state and the firmware variables are kept between the two runs")
    args = ap.parse_args(argv)
    args.session = args.session or args.soak_minutes > 0  # a soak is a session that goes on
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    state = args.workdir or tempfile.mkdtemp(prefix="vs")
    args.keep_vars = True
    varsfile = os.path.join(state, "vars.fd")
    if args.secure_boot == "off":  # the whole test on firmware without Secure Boot
        args.code = args.code_nosb
        args.vars = args.vars_nosb
    shutil.copy(args.vars, varsfile)
    args.vars = varsfile
    swtpm, args.tpm_socket = None, None
    uses_tpm = args.unlock in ("tpm", "tpm-pin")
    if uses_tpm:
        swtpm, args.tpm_socket = vmlib.start_swtpm(os.path.join(state, "tpm"))
    # every secret is made for this run and only protects the disk of this machine
    passphrase, pin, password = (secrets.token_urlsafe(18) for _ in range(3))
    pin = pin.replace("-", "").replace("_", "")[:8] + "7"
    try:
        facts, _ = install(args, out, (passphrase, pin, password))
        dump_boot(args.disk, out, "after-install")
        if uses_tpm and args.secure_boot == "off":
            return refusal_report(args, out, facts)
        if not facts["ok"]:
            write(os.path.join(out, "report.md"), f"## Virtual machine test of {args.image}\n\n**FAIL**: the install did not finish\n\n" + install_section(facts, args.unlock))
            write(os.path.join(out, "metrics.json"), json.dumps({"install": facts}, indent=1) + "\n")
            print(open(os.path.join(out, "report.md"), encoding="utf-8").read())
            return 1
        # the swtpm of the install ended with its machine: the same TPM (its state) for the boot
        if uses_tpm:
            swtpm.terminate()
            swtpm.wait(10)
            swtpm, args.tpm_socket = vmlib.start_swtpm(os.path.join(state, "tpm"))
        dump_boot(args.disk, out, "after-first-boot")
        how = ("Phase 2: the installer ISO booted with Secure Boot on, installed with `quarkos-install --answers` (disk unlock: "
               f"**{args.unlock}**, {'a virtual TPM' if args.tpm_socket else 'no TPM'}), then the installed disk booted without the ISO.")
        rc = run_boot.main(["--disk", args.disk, "--out", out, "--code", args.code, "--vars", args.vars, "--keep-vars",
                            "--image", args.image, "--memory", "6144" if args.session else "4096", "--cpus", "4" if args.session else "2",
                            "--idle", str(args.idle),
                            # --opt=value, not --opt value: a random secret can begin with "-" and
                            # argparse would then read it as a flag ("expected one argument")
                            *(["--session-user", "tester", f"--session-password={password}"] if args.session else []),
                            *(["--soak-minutes", str(args.soak_minutes), "--soak-seed", str(args.soak_seed)] if args.soak_minutes else []),
                            "--unlock", args.unlock, f"--secret={pin if args.unlock == 'tpm-pin' else (facts.get('recovery_key') or passphrase)}",
                            *(["--tpm-socket", args.tpm_socket] if args.tpm_socket else []), "--how", how])
        page = os.path.join(out, "report.md")
        text = open(page, encoding="utf-8").read()
        head, _, rest = text.partition("\n### Boot")
        extra = ""
        if uses_tpm and rc == 0:
            swtpm.terminate()
            swtpm.wait(10)
            swtpm = None
            dump_boot(args.disk, out, "before-secure-boot-off-check")
            check = secure_boot_off_check(args, state, out, passphrase, pin)
            dump_boot(args.disk, out, "after-secure-boot-off-check")
            extra = sb_off_section(check)
            if not check["refused"] or not check["fallback_works"]:
                rc = 1
                head = head.replace("**PASS**", "**FAIL**: " + sb_off_verdict(check))
        write(page, head + "\n" + install_section(facts, args.unlock) + "\n### Boot" + rest + "\n" + extra)
        return rc
    finally:
        if swtpm:
            swtpm.terminate()
        if not args.workdir:
            shutil.rmtree(state, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
