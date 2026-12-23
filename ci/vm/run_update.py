#!/usr/bin/env python3
"""The upgrade of an installed system, the way a person does it, with images that are made and signed
for the test (ci/stages/vmupdate.sh makes them and a registry on the runner).
    run_update.py --iso ISO --disk disk.img --out DIR --code CODE.fd --vars VARS.fd --pub KEY.pub
                  --digest-a sha256:... --digest-b sha256:... --digest-c ... --digest-d ...
The machine is installed from image A and follows the tag `stable` of the test registry. Then the
operator of the registry (this script, on the host) moves the tag, and the machine is asked to
`bootc upgrade` each time:
    an unsigned image C                     must be rejected by the policy
    an image D signed with another key      must be rejected by the policy
    an image E signed with the TESTING key  must be rejected on the tag stable
    the image B signed with the right key   must be staged, and the next boot must be B (a marker
                                            file of the overlay says which image it is), with A as
                                            the rollback; then `bootc rollback` and A boots again
Then the machine, back on A, switches to the tag `testing`, as `quarkos update channel testing` does:
C and D must be rejected, and E (the testing key) must be staged; then, following `testing`, the next
image of that tag, B (the stable key), is staged by `bootc upgrade`.
The scopes of the policy are the production ones: the machine's own policy.json (the one of the image
under test) is copied for the test registry, with the key files of the test in place of the real ones,
so that what is tested is the structure that ships (a key for the stable tag, two for the testing
tag). The production entries are not touched: the throwaway keys cannot be the real ones. Written to --out: report.md, metrics.json, the serial log of every boot and a
screenshot of the login screen after the upgrade. Exit status 1 when a step fails."""
import argparse
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_install  # noqa: E402
import session  # noqa: E402
import vmlib  # noqa: E402

HOST, PORT, REPO = "vmreg.test", 5000, "quarkos-vmtest"
CHANNEL = f"{HOST}:{PORT}/{REPO}:stable"
PROD = "ghcr.io/htcosta/quarkos"


def ref(tag):
    return f"{HOST}:{PORT}/{REPO}:{tag}"


def trust_script():
    """what the guest needs to pull from the test registry, as a shell script: the name of the host, the
    registry as an insecure one, the signatures read from the registry, and the scopes of the container policy
    for this registry: a copy of the production scopes of the image, with the keys of the test in place of the
    real ones (the stable key and the testing key). The entries of the policy for ghcr.io stay"""
    return f"""set -e
grep -q '{HOST}' /etc/hosts || echo '10.0.2.2 {HOST}' >> /etc/hosts
mkdir -p /etc/containers/registries.conf.d /etc/containers/registries.d /etc/pki/containers
cat > /etc/containers/registries.conf.d/50-vmtest.conf << 'EOF'
[[registry]]
location = "{HOST}:{PORT}"
insecure = true
EOF
cat > /etc/containers/registries.d/50-vmtest.yaml << 'EOF'
docker:
  {HOST}:{PORT}/{REPO}:
    use-sigstore-attachments: true
EOF
python3 - << 'PY'
import json
path = "/etc/containers/policy.json"
policy = json.load(open(path))
docker = policy["transports"]["docker"]
prod = "{PROD}"
made = []
for scope, rules in list(docker.items()):
    if scope == prod or scope.startswith(prod + ":"):
        text = json.dumps(rules)
        text = text.replace("/etc/pki/containers/quarkos-cosign-testing.pub", "/etc/pki/containers/vmtest-testing.pub")
        text = text.replace("/etc/pki/containers/quarkos-cosign.pub", "/etc/pki/containers/vmtest-stable.pub")
        mine = "{HOST}:{PORT}/{REPO}" + scope[len(prod):]
        docker[mine] = json.loads(text)
        made.append(mine)
json.dump(policy, open(path, "w"), indent=4)
print("scopes:", ", ".join(sorted(made)))
PY
restorecon -R /etc/containers /etc/pki/containers /etc/hosts
echo trust-ok
"""


def classify(rc, output):
    """the answer of bootc upgrade: ok, policy (rejected by the policy), network, or other: <first line>"""
    if rc == 0:
        return "ok"
    if re.search(r"rejected|policy|signature|sigstore|not accepted", output, re.I):
        return "policy"
    if re.search(r"dial tcp|no such host|timeout|timed out|connection refused|temporary failure|network|unreachable|EOF", output, re.I):
        return "network"
    first = next((ln for ln in output.splitlines() if ln.strip()), "")[:160]
    return f"other: {first}"


def bootc_status(guest):
    """booted, staged and rollback digests and the image that the machine follows, from bootc status"""
    rc, text = guest.run("bootc status --json 2> /dev/null", 60)
    try:
        s = json.loads(text.strip().splitlines()[-1])["status"]
    except (ValueError, KeyError, IndexError):
        return {}

    def digest(entry):
        return entry["image"]["imageDigest"] if entry and entry.get("image") else None
    booted = s.get("booted") or {}
    staged = s.get("staged") or {}
    return {"booted": digest(booted), "staged": digest(s.get("staged")), "rollback": digest(s.get("rollback")),
            "follows": (booted.get("image") or {}).get("image", {}).get("image"),
            "staged_follows": (staged.get("image") or {}).get("image", {}).get("image")}


def mark(guest):
    rc, text = guest.run("cat /usr/share/quarkos/vmtest-mark", 20)
    return text.strip().splitlines()[-1] if text.strip() else ""


def retag(src, dst):
    """what the operator of the registry does: a tag is moved to another image (a copy of the manifest)"""
    subprocess.run(["skopeo", "copy", "--src-tls-verify=false", "--dest-tls-verify=false", "--preserve-digests",
                    f"docker://{ref(src)}", f"docker://{ref(dst)}"], check=True, capture_output=True)


class Steps:
    def __init__(self):
        self.rows, self.failed = [], False

    def add(self, name, ok, detail=""):
        self.rows.append({"name": name, "ok": bool(ok), "detail": detail})
        self.failed = self.failed or not ok
        return ok


def render(image, steps, notes=()):
    verdict = "**PASS**" if not steps.failed else "**FAIL**: " + "; ".join(r["name"] for r in steps.rows if not r["ok"])
    lines = [f"## Upgrade test of {image}", "", verdict, "",
             "An installed system, asked to `bootc upgrade` while the tag that it follows is moved by the operator of a test "
             "registry, with images made for the test and signed with a throwaway key (a scope for that registry and key is "
             "added to the container policy inside the machine; the production entries are untouched).", "",
             "| step | result | what |", "|---|---|---|"]
    for r in steps.rows:
        lines.append(f"| {r['name']} | {'ok' if r['ok'] else '**FAILED**'} | {r['detail'].replace('|', '/')} |")
    if notes:
        lines += ["", "To look at:", ""] + [f"- {n}" for n in notes]
    return "\n".join(lines) + "\n"


def boot(args, out, label, secret):
    """start the machine on the disk, type the passphrase at its prompt and get the shell of the serial console"""
    work = tempfile.mkdtemp(prefix="vu")
    vm = vmlib.Vm(args.disk, work, args.code, args.vars, 4096, 2, None)
    vm.start()
    guest = vmlib.Guest(vm.serial)
    vmlib.unlock(vm.serial, "passphrase", secret, args.boot_timeout)
    guest.wait_up(args.boot_timeout)
    guest.wait_ready(60)
    guest.setup()
    session.stay_on_this_image(guest)
    return vm, guest, work


def finish_boot(vm, work, out, label, screenshot=None):
    """keep the log of this boot (and a screenshot) and stop the machine"""
    if screenshot:
        try:
            raw = os.path.join(work, "shot.ppm")
            vm.qmp.screendump(raw)
            with open(raw, "rb") as fh, open(os.path.join(out, screenshot), "wb") as png:
                png.write(vmlib.ppm_to_png(fh.read()))
        except Exception:
            pass
    vm.stop()
    if os.path.exists(os.path.join(work, "serial.log")):
        shutil.copy(os.path.join(work, "serial.log"), os.path.join(out, f"serial-{label}.log"))
    shutil.rmtree(work, ignore_errors=True)


def leave(vm, guest, how="reboot"):
    """the command, and wait until QEMU has ended (the machine runs with -no-reboot, so a reboot ends it)"""
    guest.serial.write(f"systemctl {how}\n")
    try:
        vm.proc.wait(240)
    except subprocess.TimeoutExpired:
        vm.stop()


def upgrade(guest, steps, name, want, staged_digest=None, cmd="bootc upgrade", staged_follows=None):
    """`cmd` is bootc upgrade, or bootc switch REF (the way to follow another channel). When it is accepted the
    staged image must be the digest, and, if it is said, must come from that reference"""
    rc, text = guest.run(f"{cmd} 2>&1", 1200)
    got = classify(rc, text)
    st = bootc_status(guest)
    ok = got == want and (st.get("staged") == staged_digest if want == "ok" else st.get("staged") in (None, ""))
    if ok and want == "ok" and staged_follows:
        ok = st.get("staged_follows") == staged_follows
    # why it was answered so: the first line that says something, so that a rejection for the wrong
    # reason shows
    why = next((ln.strip() for ln in text.splitlines() if re.search(r"error|reject|signature|sigstore|policy|no changes", ln, re.I)), "")
    detail = f"{cmd.replace(HOST + ':' + str(PORT) + '/' + REPO, 'REG')}: {got}; staged: {st.get('staged') or 'none'}" \
        + (f" from {st['staged_follows'].rsplit(':', 1)[-1]}" if st.get("staged_follows") else "") + (f"; {why[:150]}" if why else "")
    steps.add(name, ok, detail)
    return ok


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--iso", required=True)
    ap.add_argument("--disk", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--code", required=True)
    ap.add_argument("--vars", required=True)
    ap.add_argument("--pub", required=True, help="the public key that stands for the STABLE key: the good image is signed with it")
    ap.add_argument("--pub-testing", required=True, help="the public key that stands for the TESTING key")
    for d in "abcde":
        ap.add_argument(f"--digest-{d}", required=True)
    ap.add_argument("--image", default="(unknown)")
    ap.add_argument("--boot-timeout", type=int, default=420)
    ap.add_argument("--install-timeout", type=int, default=2400)
    args = ap.parse_args(argv)
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    state = tempfile.mkdtemp(prefix="vs")
    varsfile = os.path.join(state, "vars.fd")
    shutil.copy(args.vars, varsfile)
    args.vars = varsfile
    # what run_install.install reads
    args.keep_vars, args.memory, args.cpus, args.tpm_socket = True, 6144, 4, None
    args.unlock, args.interactive, args.secure_boot, args.image_target = "passphrase", False, "on", CHANNEL
    args.iso_as = "cdrom"  # the update test is not about the medium: it stays as it was
    passphrase, pin, password = (secrets.token_urlsafe(18) for _ in range(3))
    steps, notes = Steps(), []
    try:
        facts, _ = run_install.install(args, out, (passphrase, pin, password))
        if not steps.add("the system is installed from image A, following the tag stable", facts["ok"],
                         f"quarkos-install: {facts.get('install_s', 0):.0f} s" + (f"; {facts.get('error', '').strip().splitlines()[-1]}" if facts.get("error") else "")):
            raise RuntimeError("the install failed")
        # boot 1: image A
        vm, guest, work = boot(args, out, "a", passphrase)
        try:
            st = bootc_status(guest)
            steps.add("it boots image A", mark(guest) == "A" and st.get("booted") == args.digest_a,
                      f"mark {mark(guest)!r}; booted {st.get('booted')}; follows {st.get('follows')}")
            for src, dst in ((args.pub, "vmtest-stable.pub"), (args.pub_testing, "vmtest-testing.pub")):
                with open(src, "rb") as fh:
                    guest.put(f"/etc/pki/containers/{dst}", fh.read())
            guest.put("/tmp/trust.sh", trust_script().encode())
            rc, text = guest.run("bash /tmp/trust.sh 2>&1", 60)
            scopes = next((ln for ln in text.splitlines() if ln.startswith("scopes:")), "no scopes")
            steps.add("the test registry and the keys are known, with a scope for each tag of the production policy",
                      rc == 0 and "trust-ok" in text and f"{REPO}:testing" in scopes, scopes[:200])
            upgrade(guest, steps, "nothing changed: bootc upgrade finds nothing to stage", "ok", None)
            retag("unsigned", "stable")
            upgrade(guest, steps, "the tag moves to an unsigned image: the upgrade is rejected by the policy", "policy")
            retag("wrongkey", "stable")
            upgrade(guest, steps, "the tag moves to an image signed with another key: rejected by the policy", "policy")
            retag("candidate", "stable")
            upgrade(guest, steps, "the tag stable moves to an image signed only with the testing key: rejected by the policy", "policy")
            retag("good", "stable")
            upgrade(guest, steps, "the tag moves to the image signed with the right key: it is staged", "ok", args.digest_b)
            leave(vm, guest)
        finally:
            finish_boot(vm, work, out, "a")
        # boot 2: image B, with A as the rollback
        vm, guest, work = boot(args, out, "b", passphrase)
        try:
            st = bootc_status(guest)
            steps.add("after the reboot the machine is image B, and A is the rollback",
                      mark(guest) == "B" and st.get("booted") == args.digest_b and st.get("rollback") == args.digest_a,
                      f"mark {mark(guest)!r}; booted {st.get('booted')}; rollback {st.get('rollback')}")
            rc, state_text = guest.run("timeout 240 systemctl is-system-running --wait", 260)
            steps.add("the upgraded system settles (running)", state_text.strip().splitlines()[-1:] in (["running"], ["degraded"]),
                      state_text.strip().splitlines()[-1] if state_text.strip() else "")
            time.sleep(15)
            rc, text = guest.run("bootc rollback 2>&1", 120)
            steps.add("bootc rollback queues image A", rc == 0, text.strip().splitlines()[-1] if text.strip() else "")
            leave(vm, guest)
        finally:
            finish_boot(vm, work, out, "b", "greeter-after-upgrade.png")
        # boot 3: A again
        vm, guest, work = boot(args, out, "c", passphrase)
        try:
            st = bootc_status(guest)
            steps.add("after the rollback the machine is image A again", mark(guest) == "A" and st.get("booted") == args.digest_a,
                      f"mark {mark(guest)!r}; booted {st.get('booted')}")
            # the channel testing, as `quarkos update channel testing` is to follow it
            switch = f"bootc switch {ref('testing')}"
            retag("unsigned", "testing")
            upgrade(guest, steps, "switching to the tag testing, which holds an unsigned image: rejected by the policy", "policy", cmd=switch)
            retag("wrongkey", "testing")
            upgrade(guest, steps, "the tag testing holds an image signed with another key: rejected by the policy", "policy", cmd=switch)
            retag("candidate", "testing")
            upgrade(guest, steps, "the tag testing holds an image signed with the testing key: it is staged", "ok", args.digest_e,
                    cmd=switch, staged_follows=ref("testing"))
            # the machine follows testing now: the next image of that tag comes with bootc upgrade
            # (a second switch to the same tag does not pull again); after a promotion it carries
            # the stable key's signature
            retag("good", "testing")
            upgrade(guest, steps, "testing moves on to an image signed with the stable key: bootc upgrade stages it", "ok", args.digest_b,
                    staged_follows=ref("testing"))
            leave(vm, guest, "poweroff")
        finally:
            finish_boot(vm, work, out, "c")
    except Exception:
        err = traceback.format_exc()
        steps.add("the test ran to its end", False, err.strip().splitlines()[-1][:200])
        with open(os.path.join(out, "error.txt"), "w", encoding="utf-8") as fh:
            fh.write(err)
    finally:
        shutil.rmtree(state, ignore_errors=True)
    page = render(args.image, steps, notes)
    with open(os.path.join(out, "report.md"), "w", encoding="utf-8") as fh:
        fh.write(page)
    with open(os.path.join(out, "metrics.json"), "w", encoding="utf-8") as fh:
        json.dump({"steps": steps.rows, "ok": not steps.failed}, fh, indent=1)
    print(page)
    return 1 if steps.failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
