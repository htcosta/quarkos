"""The user's session in the virtual machine: log in at the greeter, and press the keys that the image's own niri
config binds. What is tested is read from the image (/usr/share/quarkos/niri/config.kdl), so a new terminal, a new key,
or a new colour needs no change here: a key that is bound to a program that is meant to show a window must show one,
the lock key must lock and unlock, the screenshot key must make a file. Every other key is pressed and photographed
and not judged. Everything is done the way a person does it: the keys go through QEMU's keyboard, and the answers
come from niri's own IPC, asked by a root shell on the serial console as the user."""
import json
import os
import re
import shlex
import time

import vmlib

# niri's names for keys, and QEMU's (qcodes) for the same keys
QCODE = {"mod": "meta_l", "super": "meta_l", "alt": "alt", "ctrl": "ctrl", "control": "ctrl",
         "shift": "shift", "space": "spc", "return": "ret", "escape": "esc", "tab": "tab", "minus": "minus",
         "equal": "equal", "bracketleft": "bracket_left", "bracketright": "bracket_right", "print": "print",
         "left": "left", "right": "right", "up": "up", "down": "down", "comma": "comma", "period": "dot",
         "slash": "slash", "backslash": "backslash", "semicolon": "semicolon", "apostrophe": "apostrophe",
         "grave": "grave_accent", "backspace": "backspace", "delete": "delete", "home": "home", "end": "end"}
# the launchers of the image that are meant to open a window: a key bound to one of these must open
# one. A terminal is any of these, so a change of terminal needs no change here
WINDOW_PROGRAMS = {"kitty", "alacritty", "foot", "wezterm", "xterm", "xdg-terminal-exec", "brave-origin", "brave",
                   "quarkos-control"}
LOCK_PROGRAMS = {"quarkos-lock"}
SKIPPED = {"quarkos-theme": "it changes the theme and asks for the administrator password",
           "quarkos-osd": "it needs the sound or the screen's light, which the machine does not have"}


# Window operations, each list on its own: niri has to take every one and still be there. "open"
# starts a terminal and waits for it, the rest are actions of `niri msg action`.
WINDOW_WORK = (
    ("a fullscreen window in a column of tabs",
     ("open", "open", "consume-or-expel-window-left", "toggle-column-tabbed-display", "fullscreen-window",
      "focus-window-up", "toggle-column-tabbed-display", "fullscreen-window", "close-window")),
    ("a fullscreen window moves to another workspace",
     ("open", "open", "fullscreen-window", "move-window-to-workspace-down", "toggle-overview",
      "focus-workspace-up", "toggle-overview", "focus-workspace-down", "close-window")),
    ("a floating window goes back into the row",
     ("open", "open", "toggle-window-floating", "fullscreen-window", "fullscreen-window",
      "switch-focus-between-floating-and-tiling", "maximize-column", "set-column-width 10%",
      "switch-focus-between-floating-and-tiling", "toggle-window-floating", "close-window")),
)


# What confine_probe.py must find: what a browser domain may reach and what it may not. What it may
# not reach has to be in reach of an ordinary program, or the test shows nothing.
BROWSER_MAY = {"the browser's wayland socket", "a window on the browser's socket", "the browser's bus",
               "pipewire", "pulseaudio", "the mode of pulseaudio's folder", "memory that the session shares"}
BROWSER_MAY_NOT = {"niri ipc", "systemd user manager", "session bus", "niri's wayland socket",
                   "virtual keyboard", "gpg agent", "ssh agent", "podman socket",
                   "a unit in the runtime folder", "a file in the runtime folder", "a terminal", "podman"}
# there on every machine: a null for one of these is a fault of the test
PROBE_NEEDS = {"niri ipc", "systemd user manager", "session bus", "niri's wayland socket", "a terminal",
               "virtual keyboard", "podman", "a unit in the runtime folder",
               "a file in the runtime folder", *BROWSER_MAY}


def judge_probe(domain, found, control):
    """the problems of one browser domain, given what it reached and what an ordinary program did"""
    problems = []
    if found.get("domain") != domain:
        return [f"the probe ran in {found.get('domain')}"]
    problems += [f"nothing to try for {n}" for n in sorted(PROBE_NEEDS) if control.get(n) is None]
    problems += [f"an ordinary program does not reach {n} either" for n in sorted(BROWSER_MAY_NOT)
                 if control.get(n) is False]
    problems += [f"it reaches {n}" for n in sorted(BROWSER_MAY_NOT) if found.get(n)]
    problems += [f"it does not reach {n}" for n in sorted(BROWSER_MAY) if not found.get(n)]
    if found.get("virtual keyboard on the browser's socket"):
        problems.append("its wayland socket has a virtual keyboard")
    return problems


def qcodes(combo):
    """'Mod+Shift+L' -> ['meta_l', 'shift', 'l']; None for a key that this does not know"""
    out = []
    for part in combo.split("+"):
        p = part.lower()
        if p in QCODE:
            out.append(QCODE[p])
        elif re.fullmatch(r"[a-z0-9]", p):
            out.append(p)
        elif re.fullmatch(r"f([1-9]|1[0-2])", p):
            out.append(p)
        else:
            return None
    return out


def parse_config(text):
    """the key bindings of a niri config that start a program: {combo, command, flags, keys}, with the words of the
    program as the command"""
    return [b for b in parse_all(text) if b["exec"]]


def parse_all(text):
    """every key binding of a niri config, one that starts a program or not: {combo, command, flags, keys, exec}"""
    bindings, inside = [], False
    for raw in text.splitlines():
        if raw.startswith("binds {"):
            inside = True
        elif raw.startswith("}"):
            inside = False
        m = re.match(r"\s+([A-Za-z0-9_+]+)((?:\s+[a-z-]+=\S+)*)\s*\{\s*(.+?);?\s*\}$", raw) if inside else None
        if not m:
            continue
        words = shlex.split(m.group(3))
        is_exec = words[0] in ("spawn", "spawn-sh")
        bindings.append({"combo": m.group(1), "command": " ".join(words[1:] if is_exec else words),
                         "flags": m.group(2).split(), "keys": qcodes(m.group(1)), "exec": is_exec})
    return bindings


def program_of(command):
    """the programme a bound command starts: the first word, without a path, after 'sh -c' and the like.
    The quarkos command is the program of its area ('quarkos lock' is quarkos-lock), and a program of
    /usr/libexec/quarkos has the name that it had before it moved (osd is quarkos-osd)"""
    words = command.replace("'", " ").replace('"', " ").split()
    while words and words[0] in ("exec", "env", "sh", "bash", "-c", "systemd-run", "--user"):
        words = words[1:]
    if not words:
        return ""
    if os.path.basename(words[0]) == "quarkos" and len(words) > 1:
        return "quarkos-" + words[1]
    if words[0].startswith("/usr/libexec/quarkos/"):
        return "quarkos-" + os.path.basename(words[0])
    return os.path.basename(words[0])


def classify(binding):
    """what to expect of a binding: ('window', why) a window must open; ('lock', ..) ; ('screenshot', ..) a file must be
    made; ('skip', why) not pressed; ('press', ..) pressed and photographed, not judged"""
    if binding["keys"] is None:
        return "skip", "a key that the test does not know"
    prog = program_of(binding["command"])
    if prog in SKIPPED:
        return "skip", SKIPPED[prog]
    if prog in LOCK_PROGRAMS:
        return "lock", "the screen must lock, and unlock with the password"
    if prog == "quarkos-screenshot":
        mode = binding["command"].split()[-1]
        if mode == "screen":
            return "screenshot", "a file must appear in the screenshots folder"
        return "skip", ("window_screenshot tries it" if mode == "window" else f"'{mode}' needs a selection by hand")
    if prog == "quarkos-control" and "headset" in binding["command"].split():
        return "press", "it switches a headset's microphone and opens no window"
    if prog in WINDOW_PROGRAMS or "quarkos-control" in binding["command"]:
        return "window", "a window must open"
    return "press", "pressed, not judged"


# the punctuation that a command or an address needs: the keys of a US keyboard
PUNCTUATION = {":": ["shift", "semicolon"], "/": ["slash"], ",": ["comma"], ".": ["dot"], "=": ["equal"],
               "~": ["shift", "grave_accent"], ";": ["semicolon"], "$": ["shift", "4"], "|": ["shift", "backslash"],
               "<": ["shift", "comma"], ">": ["shift", "dot"], "'": ["apostrophe"], '"': ["shift", "apostrophe"],
               "&": ["shift", "7"], "#": ["shift", "3"], "*": ["shift", "8"], "(": ["shift", "9"], ")": ["shift", "0"],
               "+": ["shift", "equal"], "?": ["shift", "slash"], "!": ["shift", "1"], "%": ["shift", "5"]}


def type_text(qmp, text, delay=0.12):
    """text on the keyboard of the machine, one key at a time (letters, digits, - and _ are what the test uses)"""
    for ch in text:
        if ch.isupper():
            keys = ["shift", ch.lower()]
        elif ch == "_":
            keys = ["shift", "minus"]
        elif ch == "-":
            keys = ["minus"]
        elif ch == " ":
            keys = ["spc"]
        elif ch in PUNCTUATION:
            keys = PUNCTUATION[ch]
        elif ch == "\n":
            keys = ["ret"]
        elif ch.isalnum() and ch.isascii():
            keys = [ch]
        else:
            raise ValueError(f"the test cannot type {ch!r}")
        qmp.send_keys(*keys)
        time.sleep(delay)


class Session:
    def __init__(self, vm, guest, out, user, password, uid=1000):
        self.vm, self.guest, self.out, self.user, self.password, self.uid = vm, guest, out, user, password, uid
        self.shots = os.path.join(out, "session")
        os.makedirs(self.shots, exist_ok=True)
        self.n = 0
        self.steps = []
        self.failures = []

    def shot(self, name):
        self.n += 1
        raw = os.path.join(self.shots, ".shot.ppm")
        self.vm.qmp.screendump(raw)
        with open(raw, "rb") as fh:
            png = vmlib.ppm_to_png(fh.read())
        os.remove(raw)
        fname = f"{self.n:02d}-{re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')}.png"
        with open(os.path.join(self.shots, fname), "wb") as fh:
            fh.write(png)
        return fname

    def niri(self, args, timeout=30):
        """niri msg as the user, from the root shell"""
        return self.guest.run(f'runuser -u {self.user} -- env XDG_RUNTIME_DIR=/run/user/{self.uid} '
                              f'NIRI_SOCKET="$S" niri msg {args}', timeout)

    def ask(self, what):
        """an answer of niri, or None"""
        rc, text = self.niri(f"--json {what}")
        try:
            return json.loads(text.strip().splitlines()[-1]) if rc == 0 else None
        except (ValueError, IndexError):
            return None

    def windows(self):
        found = self.ask("windows")
        return None if found is None else [{"id": w["id"], "app_id": w["app_id"] or "", "name": w["title"], "pid": w["pid"]}
                                           for w in found]

    def step(self, name, **fields):
        fields["name"] = name
        self.steps.append(fields)
        return fields

    def fail(self, text):
        self.failures.append(text)

    def log_in(self, timeout=120):
        g = self.guest
        t = time.monotonic()
        type_text(self.vm.qmp, self.user + "\n")
        time.sleep(1.5)
        type_text(self.vm.qmp, self.password + "\n")
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            # a glob, not ls: the image's ls is eza, which prints a long listing
            rc, out = g.run(f"pgrep -u {self.user} -x niri > /dev/null && for f in /run/user/{self.uid}/niri.*.sock; do "
                            '[ -S "$f" ] && echo "$f"; done', 30)
            sock = out.strip().splitlines()[-1] if out.strip() else ""
            if rc == 0 and re.fullmatch(rf"/run/user/{self.uid}/niri\.wayland-[0-9]+\.[0-9]+\.sock", sock):
                g.run(f"S={sock}", 10)
                logged = time.monotonic() - t
                # waybar, mako and the output settings (quarkos-control apply waits 8 s) are up
                time.sleep(12)
                self.step("login at the greeter", ok=True, seconds=round(logged, 1), shot=self.shot("desktop after login"))
                return True
            time.sleep(2)
        self.step("login at the greeter", ok=False, shot=self.shot("login failed"))
        self.fail("the session did not start after the name and the password were typed at the greeter")
        self.why_no_session()
        return False

    def why_no_session(self):
        """what the machine knows about a session that did not start: in the folder of the shots and in the log"""
        parts = []
        for title, cmd in (
                ("the session and the greeter", "journalctl -b --no-pager -o short-monotonic -t quarkos-session -t greetd -t niri | tail -120"),
                ("the whole journal since the login", "journalctl -b --no-pager -o short-monotonic --since=-4min | tail -250"),
                ("SELinux denials", "journalctl -b --no-pager _TRANSPORT=audit | grep -i avc | tail -40"),
                ("processes", f"ps -eo user,pid,label,etimes,args | grep -E '^{self.user}|greet|niri' | tail -30"),
                ("graphics devices", "command ls -lZ /dev/dri /dev/udmabuf; head -n 1 /sys/class/drm/*/status"),
                ("the config, as the user", f"runuser -u {self.user} -- env HOME=/home/{self.user} niri validate")):
            _, text = self.guest.run(f"{cmd} 2>&1", 60)
            parts.append(f"== {title}\n{text.strip()}\n")
        with open(os.path.join(self.shots, "login-failed.txt"), "w", encoding="utf-8") as fh:
            fh.write("\n".join(parts))
        print("\n".join(parts), flush=True)

    def basics(self):
        g = self.guest
        outputs = json.dumps({n: o["logical"] for n, o in (self.ask("outputs") or {}).items()})
        for prog in ("waybar", "mako", "swaybg", "swayidle"):
            rc, _ = g.run(f"pgrep -u {self.user} -x {prog} > /dev/null", 15)
            self.step(f"{prog} is running", ok=rc == 0, detail=outputs if prog == "waybar" else "")
            if rc != 0:
                self.fail(f"{prog} is not running in the session")

    def press(self, keys):
        self.vm.qmp.send_keys(*keys)

    def new_window(self, before, timeout):
        known = {w["id"] for w in before or []}
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            now = self.windows()
            fresh = [w for w in now or [] if w["id"] not in known]
            if fresh:
                return fresh[0], round(timeout - (deadline - time.monotonic()), 1)
            time.sleep(0.4)
        return None, timeout

    def close(self, win):
        self.niri(f"action close-window --id {win['id']}")
        for _ in range(10):
            time.sleep(1)
            now = self.windows()
            if now is not None and win["id"] not in {w["id"] for w in now}:
                return True
        return False

    def press_binding(self, b, kind, why):
        name = f"{b['combo']} -> {b['command']}"
        if kind == "skip":
            self.step(name, judged=False, result=f"not pressed: {why}")
            return
        before = self.windows()
        self.press(b["keys"])
        if kind == "window":
            # a browser starts slowly on a machine without a graphics card
            win, seconds = self.new_window(before, 120 if "brave" in b["command"] else 45)
            shot = self.shot(name)
            if win is None:
                self.step(name, judged=True, ok=False, result="no window opened", seconds=seconds, shot=shot)
                self.fail(f"{b['combo']} ({b['command']}) opened no window")
                return
            closed = self.close(win)
            self.step(name, judged=True, ok=True, result=f"a window opened: {win['app_id']}", seconds=seconds,
                      shot=shot, closed=closed)
        elif kind == "screenshot":
            self.screenshot_key(b, name, before)
        elif kind == "lock":
            self.lock_key(b, name)
        else:
            time.sleep(4)
            shot = self.shot(name)
            now = self.windows()
            extra = [w["app_id"] for w in now or [] if w["id"] not in {x["id"] for x in before or []}]
            for w in [w for w in now or [] if w["app_id"] in extra][:3]:
                self.close(w)
            self.step(name, judged=False, result="pressed" + (f"; a window opened: {', '.join(extra)}" if extra else ""), shot=shot)

    def screenshot_key(self, b, name, before):
        g = self.guest
        folder = f"/home/{self.user}/inbox/screenshots"
        count = f"find {folder} -type f 2> /dev/null | wc -l"
        rc, n0 = g.run(count, 15)
        ok, seconds = False, 0
        t = time.monotonic()
        while time.monotonic() - t < 25:
            rc, n1 = g.run(count, 15)
            if n1.strip().isdigit() and n0.strip().isdigit() and int(n1) > int(n0):
                ok = True
                break
            time.sleep(1.5)
        seconds = round(time.monotonic() - t, 1)
        self.step(name, judged=True, ok=ok, result="a file was made" if ok else "no file was made", seconds=seconds)
        if not ok:
            self.fail(f"{b['combo']} ({b['command']}) made no screenshot file in {folder}")

    def lock_key(self, b, name):
        g = self.guest
        t = time.monotonic()
        locked = False
        while time.monotonic() - t < 25:
            if self.lockers():
                locked = True
                break
            time.sleep(1.5)
        time.sleep(2)
        shot = self.shot(name + " (locked)")
        if not locked:
            self.step(name, judged=True, ok=False, result="the screen did not lock", shot=shot)
            self.fail(f"{b['combo']} ({b['command']}) did not lock the screen")
            return
        unlocked = self.unlock()
        shot2 = self.shot(name + " (after the password)")
        self.step(name, judged=True, ok=unlocked, result="locked, and unlocked with the password" if unlocked
                  else "locked, but the password did not unlock it", shot=shot, shot2=shot2)
        if not unlocked:
            self.fail("the lock screen did not unlock with the account's password")

    def lockers(self):
        """the processes that hold the lock, the newest last"""
        rc, out = self.guest.run(f"pgrep -u {self.user} -f '^/usr/bin/python3 -I [^ ]*/quarkos-lock'", 15)
        return [int(p) for p in out.split() if p.isdigit()] if rc == 0 else []

    def unlock(self):
        """the password on the keyboard; True when no locker is left"""
        type_text(self.vm.qmp, self.password + "\n")
        t = time.monotonic()
        while time.monotonic() - t < 40:
            if not self.lockers():
                return True
            time.sleep(1.5)
        return False

    def outputs(self):
        """the names of the monitors that are on"""
        return sorted(n for n, o in (self.ask("outputs") or {}).items() if o["logical"])

    def cable(self, name, state):
        """The cable of a monitor: "off" pulls it, "on" plugs one in, "detect" leaves it to the machine, which has
        one monitor. niri then destroys the monitor and makes it anew, as with a real cable. The kernel sends no
        event for a state set by hand, so one is made."""
        self.guest.run(f"for c in /sys/class/drm/card*-{name}; do echo {state} > $c/status; done; "
                       "udevadm trigger --action=change --subsystem-match=drm; udevadm settle", 40)
        time.sleep(4)

    def lock_handling(self):
        """What would lock a person out: a monitor goes away while the screen is locked, or the locker
        crashes. The password must still unlock."""
        real = self.outputs()[0]
        other = real[:-1] + "2"  # the second socket of the same card (vmlib.py)

        def dropout():
            self.cable(real, "off")
            gone = not self.outputs()
            self.cable(real, "detect")
            return "" if gone and self.outputs() else "the monitor did not go and come back"

        def first():
            self.cable(real, "off")
            return "" if self.outputs() and real not in self.outputs() else "the monitor did not go"

        def second():
            self.cable(other, "detect")
            return "" if self.outputs() == [real] else "the monitor did not go"

        def crash():
            before = self.lockers()
            self.guest.run(f"kill -SEGV {before[-1]}", 15)
            time.sleep(4)
            now = self.lockers()
            return "" if now and now[-1] != before[-1] else "no new locker was started"

        # the field can be on either of two monitors, so each of them is taken away once
        for title, action in (("the monitor drops out and comes back", dropout),
                              ("the first of two monitors is unplugged", first),
                              ("the second of two monitors is unplugged", second),
                              ("the locker crashes", crash)):
            if action in (first, second) and len(self.outputs()) < 2:
                self.cable(other, "on")
            self.niri("action spawn -- quarkos lock")
            time.sleep(4)
            problem = "" if self.lockers() else "the screen did not lock"
            if action in (first, second) and len(self.outputs()) < 2:
                problem = "there is no second monitor"
            problem = problem or action()
            shot = self.shot(f"locked, {title}")
            if not problem and not self.unlock():
                problem = "the password did not unlock it"
            if real not in self.outputs():
                self.cable(real, "detect")
            self.step(f"locked: {title}", judged=True, ok=not problem,
                      result=problem or "the password unlocks it", shot=shot)
            if problem:
                self.fail(f"locked, {title}: {problem}")
                return  # the screen may still be locked: nothing after this would be a fair test

    def confinement(self):
        """what the two browser domains reach in the session (confine_probe.py), and what the filter
        of their bus lets through"""
        g, folder = self.guest, "/var/lib/quarkos-probe"
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "confine_probe.py"), "rb") as fh:
            probe = fh.read()
        g.run(f"mkdir -p {folder} && cp /usr/bin/python3 {folder}/python3 && chmod -R a+rX {folder} "
              f"&& chcon -t brave_exec_t {folder}/python3")
        g.put(f"{folder}/probe.py", probe)
        g.run(f"chmod a+r {folder}/probe.py")
        before = self.windows()
        # a terminal of the user, for the probe to try to open
        self.niri("action spawn -- alacritty")
        win, _ = self.new_window(before, 60)
        found = {}
        for domain, start in (("unconfined_t", "/usr/bin/python3"), ("brave_t", f"{folder}/python3"),
                              ("quarkos_viewer_t", f"runcon -t quarkos_viewer_t -- {folder}/python3")):
            out = f"/tmp/probe-{domain}"
            g.run(f"rm -f {out}")
            # through niri, so that it is a program of the session, and through a pipe, because the
            # browser domains may not write to a file of the user in /tmp
            shared = f"/run/user/{self.uid}/quarkos-probe"
            self.niri(f"action spawn-sh -- 'PYTHONHOME=/usr {start} {folder}/probe.py 2>&1 9<>{shared} | cat > {out}'")
            text = ""
            for _ in range(20):
                time.sleep(2)
                rc, text = g.run(f"cat {out}", 15)
                if rc == 0 and text.strip():
                    break
            try:
                found[domain] = json.loads(text.strip().splitlines()[-1])
            except (ValueError, IndexError):
                found[domain] = {"domain": f"no result: {text.strip()[-200:]}"}
        if win:
            self.close(win)
        for domain in ("brave_t", "quarkos_viewer_t"):
            problems = judge_probe(domain, found[domain], found["unconfined_t"])
            self.step(f"confinement: {domain}", judged=True, ok=not problems,
                      result="; ".join(problems) or "it reaches its own sockets and nothing else")
            for problem in problems:
                self.fail(f"confinement of {domain}: {problem}")
        self.bus_filter()

    def bus_filter(self):
        """calls through the browser's bus: a portal it needs answers, systemd is not there"""
        def call(address, args):
            rc, out = self.guest.run(
                f"runuser -u {self.user} -- env XDG_RUNTIME_DIR=/run/user/{self.uid} busctl "
                f"--address=unix:path=/run/user/{self.uid}/{address} --timeout=20 {args} 2>&1", 40)
            return rc == 0, out.strip()[-160:]
        portal = "org.freedesktop.portal.Desktop /org/freedesktop/portal/desktop org.freedesktop.portal."
        units = ("call org.freedesktop.systemd1 /org/freedesktop/systemd1 org.freedesktop.systemd1.Manager "
                 "GetUnit s dbus.socket")
        problems = []
        for what, address, args, want in (
                ("systemd on the session bus", "bus", units, True),
                ("systemd", "quarkos-brave-bus", units, False),
                ("the settings portal", "quarkos-brave-bus", "call " + portal + "Settings ReadAll as 0", True),
                # what Brave asks first, and without an answer it shows a file dialog of its own
                ("the version of the file portal", "quarkos-brave-bus",
                 "get-property " + portal + "FileChooser version", True)):
            reached, said = call(address, args)
            if reached != want:
                problems.append(f"{what} {'answers' if reached else 'does not answer'} ({said})")
        self.step("confinement: the browser's bus", judged=True, ok=not problems,
                  result="; ".join(problems) or "the portals answer, systemd is not there")
        for problem in problems:
            self.fail(f"the browser's bus: {problem}")

    def open_terminal(self):
        before = self.windows()
        self.niri("action spawn -- alacritty")
        return self.new_window(before, 60)[0]

    def window_handling(self):
        """WINDOW_WORK, one list after the other: niri must take every action and still be there"""
        for title, actions in WINDOW_WORK:
            problem, opened = "", []
            for action in actions:
                if action == "open":
                    win = self.open_terminal()
                    if win:
                        opened.append(win)
                    else:
                        problem = "a terminal did not open"
                else:
                    rc, out = self.niri(f"action {action}")
                    if rc != 0:
                        problem = f"'{action}' failed: {out.strip()[-200:]}"
                    time.sleep(3 if action == "close-window" else 0.7)
                if problem:
                    break
            time.sleep(1)
            alive = self.alive()
            problem = problem if alive else "niri ended"
            shot = self.shot(f"window handling {title}") if alive else None
            self.step(f"window handling: {title}", judged=True, ok=not problem,
                      result=problem or "niri is still there", shot=shot)
            if problem:
                self.fail(f"window handling, {title}: {problem}")
            if not alive:
                return
            left = {w["id"] for w in self.windows() or []}
            for win in opened:
                if win["id"] in left:
                    self.close(win)

    def window_screenshot(self):
        """quarkos screenshot window, of a window that is half outside the screen: the picture must be the whole
        window"""
        folder = f"/home/{self.user}/inbox/screenshots"
        newest = f"find {folder} -name '*.png' -printf '%T@ %p\\n' 2> /dev/null | sort -n | tail -1 | cut -d' ' -f2-"
        win, problem, size = self.open_terminal(), "", None
        if not win:
            problem = "a terminal did not open"
        else:
            self.niri("action toggle-window-floating")
            width = max((o["logical"]["width"] for o in (self.ask("outputs") or {}).values() if o["logical"]), default=0)
            self.niri(f"action move-floating-window -x {width - 200} -y 100")
            time.sleep(2)
            _, before = self.guest.run(newest, 15)
            self.press(["meta_l", "print"])
            after = before
            for _ in range(10):
                time.sleep(1.5)
                _, after = self.guest.run(newest, 15)
                if after.strip() != before.strip():
                    break
            shown = self.ask("focused-window") or {}
            want = (shown.get("layout") or {}).get("window_size")
            if after.strip() == before.strip():
                problem = "no file was made"
            else:
                time.sleep(2)
                _, out = self.guest.run("python3 -c \"import struct; print(*struct.unpack('>II', open('"
                                        + after.strip() + "', 'rb').read()[16:24]))\"", 15)
                size = [int(n) for n in out.split() if n.isdigit()]
                if size != want:
                    problem = f"the picture is {size}, the window {want}"
        shot = self.shot("screenshot of a window half outside the screen")
        self.step("screenshot of a window that is half outside the screen", judged=True, ok=not problem,
                  result=problem or f"the whole window, {size[0]} x {size[1]}", shot=shot)
        if problem:
            self.fail(f"screenshot of a window half outside the screen: {problem}")
        if win:
            self.close(win)

    def alive(self):
        rc, _ = self.guest.run(f"pgrep -u {self.user} -x niri > /dev/null", 15)
        return rc == 0


def stay_on_this_image(guest):
    """The machine checks for a newer image 3 minutes after the start and stages it (documented in
    docs use/updates: quarkos-os-status.timer). A staged image is the one that the next boot uses, and it
    is the image that the machine follows, not the one under test. The test stops the check, so a long
    session ends on the image that was tested. The update path is tested on its own."""
    guest.run("systemctl stop quarkos-os-status.timer quarkos-os-status.service 2>&1 || true", 30)


def reused_browser(command, windows):
    """A single-instance program that is already open does not make a new window: the new start hands
    over to the one that runs ('Opening in existing browser session') and the window that exists is the
    answer. True when that is what happened"""
    prog = program_of(command)
    return prog in ("brave-origin", "brave") and any("brave" in (w.get("app_id") or "").lower() for w in windows or [])


def run(vm, guest, out, user, password, config_path="/usr/share/quarkos/niri/config.kdl", after=None):
    """the whole session test; returns what the report needs. It never raises: what went wrong is in the result.
    after(session, config text) is called when the keys are done and the session is still there (the soak)"""
    s = Session(vm, guest, out, user, password)
    result = {"user": user, "steps": s.steps, "failures": s.failures, "bindings": []}
    try:
        rc, config = guest.run(f"cat {config_path}", 60)
        bindings = parse_config(config) if rc == 0 else []
        result["bindings"] = [{"combo": b["combo"], "command": b["command"], "kind": classify(b)[0]} for b in bindings]
        if not bindings:
            s.fail(f"no key bindings with an exec were found in {config_path}")
        if not s.log_in():
            return result
        stay_on_this_image(guest)
        s.basics()
        # the lock comes last: it takes the keyboard
        order = {"window": 0, "press": 1, "screenshot": 2, "skip": 3, "lock": 4}
        for b in sorted(bindings, key=lambda b: order[classify(b)[0]]):
            kind, why = classify(b)
            try:
                s.press_binding(b, kind, why)
            except Exception as exc:  # one key that goes wrong does not end the others
                s.step(f"{b['combo']} -> {b['command']}", judged=True, ok=False, result=f"the test stopped: {exc}")
                s.fail(f"{b['combo']}: the test itself stopped: {exc}")
            if not s.alive():
                s.fail(f"niri ended after {b['combo']} ({b['command']})")
                break
        if s.alive():
            s.lock_handling()
        if s.alive():
            s.confinement()
        if s.alive():
            s.window_handling()
        if s.alive():
            s.window_screenshot()
        if after and s.alive():
            result["after"] = after(s, config)
        rc, mem = guest.run("free -m", 15)
        result["memory"] = mem
        rc, errs = guest.run(f"journalctl _UID={s.uid} -b -p err --no-pager --quiet | cut -c1-200 | tail -15", 30)
        result["session_errors"] = errs
        s.shot("the end of the session")
    except Exception as exc:
        s.fail(f"the session test stopped: {type(exc).__name__}: {exc}")
    return result
