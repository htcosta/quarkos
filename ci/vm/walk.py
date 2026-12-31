"""The interactive installer, on the keyboard of the virtual machine: quarkos-install without an answers file, page by
page, the way a person uses it. What is on the screen is read from the text of the first console (/dev/vcs1, from the
root shell on the serial console), the keys go through QEMU's keyboard, and every page is photographed. A page is told
by its title, which the installer's own tests (installer/internal/ui/ui_test.go) also look for. A page that comes
twice in a row has refused an answer: the walk stops there, with the screen."""
import os
import re
import time

import session
import vmlib

RECOVERY_KEY = re.compile(r"\b[0-9A-Z]{4}(?:-[0-9A-Z]{4}){3,}\b")


def pages(user, password, passphrase, disk):
    """(a pattern of the screen, a name, the keys): the first that matches the screen is the page. A key is text to type,
    or one of enter, down, up, backspace, y, n"""
    return [
        # the welcome page lists what will be asked, with the names of the pages: told first
        (r"Welcome to quarkos", "welcome", ["enter"]),
        (r"quarkos is installed", "done", []),
        (r"Summary", "summary", [("type", disk), "enter"]),
        # the optional software (add-ons): nothing ticked skips it, as the page says
        (r"Tick nothing to skip", "software", ["enter"]),
        # the second question of that page; nothing ticked, as before
        (r"Brave extensions", "brave extensions", ["enter"]),
        (r"Time servers", "time servers", ["enter"]),
        (r"DNS protection", "dns protection", ["enter"]),
        (r"DNS servers", "dns servers", ["enter"]),
        (r"Wired network", "network", ["enter"]),
        (r"Time zone", "time zone", [("type", "amsterd"), "enter"]),
        (r"Name of this computer", "computer name", ["enter"]),
        (r"Make a recovery key", "recovery key", ["y"]),
        (r"Disk passphrase", "disk passphrase", [("type", passphrase), "enter", ("type", passphrase), "enter"]),
        (r"Unlock the disk with", "unlock", ["enter"]),
        (r"Your account", "account", [("type", user), "enter", ("type", password), "enter", ("type", password), "enter"]),
        (r"Try the keys", "keyboard try", ["enter"]),
        (r"Keyboard layout", "keyboard", [("type", "us"), "enter"]),
        (r"Which disk|step 2 of", "disk", ["enter"]),
    ]


def press(qmp, key, delay=0.25):
    if isinstance(key, tuple):  # ("type", text)
        session.type_text(qmp, key[1])
    else:
        qmp.send_keys({"enter": "ret", "down": "down", "up": "up", "backspace": "backspace"}.get(key, key))
    time.sleep(delay)


def screen_text(guest):
    """the text on the first console, as rows: what the installer shows"""
    rc, out = guest.run("c=$(stty -F /dev/tty1 size | cut -d' ' -f2); fold -w \"${c:-100}\" /dev/vcs1", 30)
    return out if rc == 0 else ""


# the list of steps on the left of every page names every step, so its words are on every page:
# it is taken out before a page is told
STEPS = re.compile(r"\[[^\]]?\]\s+(?:Keyboard|Disk|Account|Encryption|Computer name|Time zone|Network|DNS|Time|Software|Summary)\b")


def match(rules, text):
    text = STEPS.sub(" ", text)
    for pattern, name, keys in rules:
        if re.search(pattern, text):
            return name, keys
    return None, None


def run(vm, guest, out, user, password, passphrase, disk="vda", timeout=1800):
    """walk through the installer until quarkos is installed. Returns the facts: the pages and when, the recovery key,
    the error if there is one"""
    shots = os.path.join(out, "installer-pages")
    os.makedirs(shots, exist_ok=True)
    facts = {"ok": False, "pages": [], "recovery_key": None}
    rules = pages(user, password, passphrase, disk)
    t0 = time.monotonic()
    last, n = None, 0

    def shot(label):
        raw = os.path.join(shots, ".p.ppm")
        vm.qmp.screendump(raw)
        with open(raw, "rb") as fh:
            png = vmlib.ppm_to_png(fh.read())
        os.remove(raw)
        name = f"{n:02d}-{re.sub(r'[^a-z0-9]+', '-', label.lower()).strip('-')}.png"
        with open(os.path.join(shots, name), "wb") as fh:
            fh.write(png)
        return name

    # the console of the installer is up when its first page is on the screen
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline and "Welcome to quarkos" not in STEPS.sub(" ", screen_text(guest)):
        time.sleep(3)
    while time.monotonic() - t0 < timeout:
        text = screen_text(guest)
        name, keys = match(rules, text)
        if name is None:
            time.sleep(2)
            continue
        if name == last and name != "done":
            facts["error"] = f"the page '{name}' came twice in a row: it did not take the answer"
            facts["screen"] = shot("stuck on " + name)
            facts["text"] = text[-1500:]
            return facts
        n += 1
        if name == "done":
            key = RECOVERY_KEY.search(text)
            facts["recovery_key"] = key.group(0) if key else None
            facts["pages"].append({"name": name, "at_s": round(time.monotonic() - t0, 1), "shot": shot(name)})
            facts["ok"] = True
            return facts
        time.sleep(1)  # the page has been drawn
        facts["pages"].append({"name": name, "at_s": round(time.monotonic() - t0, 1), "shot": shot(name)})
        for k in keys:
            press(vm.qmp, k)
        last = name
        if name == "summary":  # the install itself: it is long, and its screen is the progress
            deadline = time.monotonic() + timeout
            installing_shot = 0
            while time.monotonic() < deadline:
                time.sleep(20)
                if "quarkos is installed" in screen_text(guest):
                    break
                installing_shot += 1
                if installing_shot in (1, 6, 12):
                    n += 1
                    facts["pages"].append({"name": f"installing ({installing_shot * 20} s)", "at_s": round(time.monotonic() - t0, 1),
                                           "shot": shot("installing")})
            last = None
            continue
        # the next page: wait until the screen is no longer this page
        wait_until = time.monotonic() + 60
        while time.monotonic() < wait_until:
            time.sleep(1.5)
            now, _ = match(rules, screen_text(guest))
            if now != name:
                break
    facts["error"] = f"the installer did not finish in {timeout} s"
    facts["screen"] = shot("timeout")
    return facts
