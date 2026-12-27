"""A soak: the session of the user, used at random for a long time, and watched. It continues the session test in the same
login. What it does is read from the image like the session test does (every key of the sway config, the launchers, the
lock), in an order that a seeded random generator makes: the seed is in the report, and the same seed gives the same
actions. Every minute the health of the machine is sampled (ci/vm/guest-health.sh), every five a screenshot is taken.
It fails only on what is certain: the compositor, the bar or the notification daemon gone, a kernel BUG or an OOM
kill, a coredump of a core component, a unit that failed during the soak, the memory almost gone. A trend (memory
that grows, a handle that is never given back) is in the report for a person to read."""
import json
import os
import random
import re
import time

import session

# what "certain" means: the programs of the session. A crashed browser renderer is only a note
CORE = {"sway", "waybar", "mako", "greetd", "kitty", "alacritty", "foot", "gtklock", "quarkos-control", "systemd", "dbus-broker",
        "pipewire", "wireplumber", "NetworkManager", "iwd", "systemd-logind", "systemd-resolved"}
BAD_KERNEL = "kernel_bad"
LOW_MEMORY_KB = 200 * 1024
# a command for a terminal, short, harmless, and not a repeat of the one before
TERMINAL_COMMANDS = ["ls ~", "date", "echo soak $RANDOM", "uname -r", "df -h /var", "free -m", "id", "ps -e | wc -l", "cat /etc/os-release | head -3"]
# a page for the browser that needs no network
PAGES = ["data:text/plain,soak {n}", "about:blank", "data:text/html,<h1>soak {n}</h1>"]
# bindings that would end the session, or leave a mode that takes the next keys
NOT_RANDOM = ("exit", "mode ", "restart", "reload")
WEIGHTS = {"nav": 55, "launch": 22, "kill": 6, "idle": 14, "screenshot": 3}


def parse_sample(text):
    """the key=value lines of guest-health.sh"""
    out = {}
    for line in text.splitlines():
        m = re.match(r"^([a-z_0-9]+)=(.*)$", line.strip())
        if m:
            v = m.group(2)
            out[m.group(1)] = int(v) if re.fullmatch(r"-?\d+", v) else (float(v) if re.fullmatch(r"-?\d+\.\d+", v) else v)
    return out


def check_sample(sample, base):
    """what is certain about one sample, as a list of failures, and what is to be read, as a list of notes"""
    fails, notes = [], []
    for prog in ("sway", "waybar", "mako", "greetd"):
        if sample.get(f"alive_{prog}") == 0:
            fails.append(f"{prog} is not running")
    if sample.get(BAD_KERNEL, 0) > base.get(BAD_KERNEL, 0):
        fails.append("the kernel logged a BUG, an oops, an out of memory kill, a hung task or a lockup")
    if sample.get("failed_units", 0) > base.get("failed_units", 0):
        fails.append(f"{sample['failed_units'] - base.get('failed_units', 0)} unit(s) failed during the soak")
    if 0 < sample.get("mem_avail_kb", 10 ** 9) < LOW_MEMORY_KB:
        fails.append(f"only {sample['mem_avail_kb'] // 1024} MB of memory is available")
    cores = {}
    for item in str(sample.get("coredumps", "")).split(","):
        name, _, count = item.partition(":")
        if name and count.isdigit():
            cores[name] = int(count)
    base_cores = {}
    for item in str(base.get("coredumps", "")).split(","):
        name, _, count = item.partition(":")
        if name and count.isdigit():
            base_cores[name] = int(count)
    for name, count in cores.items():
        if count > base_cores.get(name, 0):
            (fails if name in CORE else notes).append(f"a coredump of {name}")
    return fails, notes


def program_pattern(b):
    """a pattern for ps that finds the programme of a binding and what it starts"""
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z0-9_-]+", b["command"]) if not w.startswith("-")][:2]
    return "|".join(words) or "xdg"


def pick_weighted(rng, weights):
    names = sorted(weights)
    return rng.choices(names, [weights[n] for n in names])[0]


class Soak:
    def __init__(self, s, config, minutes, seed, out):
        self.s, self.minutes, self.seed, self.out = s, minutes, seed, out
        self.rng = random.Random(seed)
        self.bindings = session.parse_all(config)
        self.dir = os.path.join(out, "soak")
        os.makedirs(os.path.join(self.dir, "shots"), exist_ok=True)
        self.series = open(os.path.join(self.dir, "timeseries.jsonl"), "w", encoding="utf-8")
        self.actions = open(os.path.join(self.dir, "actions.log"), "w", encoding="utf-8")
        self.counts, self.failures, self.notes, self.errors = {}, [], [], 0
        self.samples, self.base, self.windows_max, self.locks = [], None, 0, 0
        self.t0 = time.monotonic()
        # what is pressed, by kind, from the config
        self.nav = [b for b in self.bindings if b["keys"] and not b["exec"] and not any(b["command"].startswith(x) for x in NOT_RANDOM)
                    and not b["command"].startswith("kill") and "--locked" not in b["flags"]]
        self.kill = [b for b in self.bindings if b["keys"] and b["command"].startswith("kill")]
        self.launch = [b for b in self.bindings if b["keys"] and b["exec"] and session.classify(b)[0] == "window"]
        self.lock = [b for b in self.bindings if b["keys"] and b["exec"] and session.classify(b)[0] == "lock"]
        self.shot_key = [b for b in self.bindings if b["keys"] and b["exec"] and session.classify(b)[0] == "screenshot"]

    def elapsed(self):
        return time.monotonic() - self.t0

    def log(self, text):
        self.actions.write(f"{self.elapsed():8.1f} {text}\n")
        self.actions.flush()

    def count(self, kind):
        self.counts[kind] = self.counts.get(kind, 0) + 1

    def sample(self):
        rc, text = self.s.guest.run(f"bash /tmp/health.sh {self.s.user}", 60)
        got = parse_sample(text)
        wins = self.s.windows()
        got["windows"] = len(wins) if wins is not None else -1
        got["t"] = round(self.elapsed(), 1)
        self.windows_max = max(self.windows_max, got["windows"])
        self.series.write(json.dumps(got) + "\n")
        self.series.flush()
        if self.base is None:
            self.base = dict(got)
        fails, notes = check_sample(got, self.base)
        for f in fails:
            if f not in self.failures:
                self.failures.append(f"{f} (at {int(self.elapsed() // 60)} min)")
        for n in notes:
            if n not in self.notes:
                self.notes.append(f"{n} (at {int(self.elapsed() // 60)} min)")
        self.samples.append(got)
        return got

    def shot(self):
        try:
            name = self.s.shot(f"soak minute {int(self.elapsed() // 60):03d}")
            os.replace(os.path.join(self.s.shots, name), os.path.join(self.dir, "shots", name))
        except Exception as exc:  # a screenshot that fails is not a failure of the system
            self.log(f"screenshot failed: {exc}")

    def press(self, b):
        self.s.press(b["keys"])
        self.log(f"press {b['combo']} ({b['command'][:50]})")

    def reset_windows(self):
        """too many windows: close what is tiled, so the next hours do not pile them up"""
        self.s.sway('"[tiling] kill"')
        self.s.sway('"[floating] kill"')
        self.log("closed the windows")

    def act(self):
        wins = self.s.windows() or []
        if len(wins) >= 8:
            self.count("reset")
            return self.reset_windows()
        kind = pick_weighted(self.rng, WEIGHTS)
        if kind == "nav" and self.nav:
            self.count("nav")
            self.press(self.rng.choice(self.nav))
        elif kind == "launch" and self.launch:
            self.count("launch")
            b = self.rng.choice(self.launch)
            if "brave" in b["command"] and sum(1 for w in wins if "brave" in (w.get("app_id") or "")) >= 2:
                return
            before = wins
            self.press(b)
            win, _ = self.s.new_window(before, 60 if "brave" in b["command"] else 20)
            if win is None:
                if session.reused_browser(b["command"], self.s.windows()):
                    self.count("launch of a browser that was open")
                    self.log("the browser that was open took the request")
                    return
                self.errors += 1
                self.log("no window opened")
                self.diagnose(b)
                return
            time.sleep(self.rng.uniform(1.0, 3.0))
            self.use(win, b)
        elif kind == "kill" and self.kill and wins:
            self.count("kill")
            self.press(self.rng.choice(self.kill))
        elif kind == "screenshot" and self.shot_key:
            self.count("screenshot")
            self.press(self.shot_key[0])
        else:
            self.count("idle")
            time.sleep(self.rng.uniform(2, 12))
        time.sleep(self.rng.uniform(0.4, 1.5))

    def diagnose(self, b):
        """what the machine looks like when a launcher opened no window: the first three times, to read afterwards"""
        self.diagnosed = getattr(self, "diagnosed", 0) + 1
        if self.diagnosed > 3:
            return
        g, u = self.s.guest, self.s.user
        parts = {}
        for title, cmd in (("processes of the launcher", f"ps -u {u} -o pid,stat,etime,rss,args --sort=start_time | grep -i -E '{program_pattern(b)}' | grep -v grep | cut -c1-200 | head -12"),
                           ("journal of the session", f"journalctl _UID={self.s.uid} -n 25 --no-pager --quiet | cut -c1-220"),
                           ("windows and workspaces", f"runuser -u {u} -- env XDG_RUNTIME_DIR=/run/user/{self.s.uid} SWAYSOCK=\"$S\" swaymsg -r -t get_workspaces | jq -c '[.[] | {{name, focused, visible}}]'"),
                           ("memory", "free -m | head -3")):
            try:
                rc, text = g.run(cmd, 40)
                parts[title] = text
            except Exception as exc:
                parts[title] = f"({exc})"
        shot = self.s.shot(f"no window {self.diagnosed}")
        os.replace(os.path.join(self.s.shots, shot), os.path.join(self.dir, "shots", shot))
        with open(os.path.join(self.dir, f"diagnostic-{self.diagnosed}.txt"), "w", encoding="utf-8") as fh:
            fh.write(f"at {self.elapsed():.0f} s: {b['combo']} ({b['command']}) opened no window\nscreenshot: shots/{shot}\n\n")
            for title, text in parts.items():
                fh.write(f"== {title}\n{text}\n\n")

    def use(self, win, b):
        """use what was just opened, the way a person would: a command in a terminal, an address in the browser, the
        keys of the control center"""
        app = (win.get("app_id") or "").lower()
        n = self.rng.randrange(1000)
        q = self.s.vm.qmp
        if "brave" in app:
            self.s.press(["ctrl", "l"])
            session.type_text(q, self.rng.choice(PAGES).format(n=n) + "\n")
            self.log(f"browser page {n}")
            time.sleep(self.rng.uniform(2, 6))
        elif "control" in app or "session" in app:
            for _ in range(self.rng.randrange(1, 5)):
                q.send_keys(self.rng.choice(["tab", "tab", "down", "up", "left", "right"]))
                time.sleep(0.4)
            if "session" in app:
                q.send_keys("esc")
            self.log(f"control keys in {app}")
        else:
            cmd = self.rng.choice(TERMINAL_COMMANDS)
            session.type_text(q, cmd + "\n", delay=0.05)
            self.log(f"terminal: {cmd}")
            time.sleep(self.rng.uniform(1, 3))

    def lock_and_unlock(self):
        if not self.lock:
            return
        before = len(self.s.steps)
        self.locks += 1
        self.log("lock")
        self.s.press(self.lock[0]["keys"])
        self.s.lock_key(self.lock[0], f"soak lock {self.locks}")
        steps = self.s.steps[before:]
        del self.s.steps[before:]  # the lock of the soak is not a step of the session test
        if steps and steps[-1].get("ok") is False:
            self.failures.append(f"the lock did not unlock with the password (at {int(self.elapsed() // 60)} min)")
        for f in self.s.failures[:]:
            if "lock" in f:
                self.s.failures.remove(f)
                if f not in self.failures:
                    self.failures.append(f"{f} (soak, at {int(self.elapsed() // 60)} min)")

    def enable_cores(self):
        """Turn core dumps back on for this run, so a crash in the soak is captured and can be turned
        into a backtrace. The shipped image discards cores on purpose (kernel.core_pattern |/bin/false,
        DumpCore=no, a core limit of 0, systemd-coredump masked); this is a live change on the
        throwaway test VM, after quarkos check audit has already run (guest-collect, before the
        session), so the image and its audit are not touched. systemd-coredump is installed (it is
        only masked), so unmasking it and pointing core_pattern back at it stores the core and lets
        coredumpctl print the stack, with no debugger added to the image. sway also needs
        fs.suid_dumpable=2 from before the login (run_boot.py sets it). What was found, set and
        tried on a throwaway process goes to soak/core-setup.txt."""
        cmd = (
            "echo '=== core state before ==='; "
            "sysctl kernel.core_pattern kernel.core_pipe_limit fs.suid_dumpable 2>&1; "
            "echo coredump_socket=$(systemctl is-active systemd-coredump.socket 2>&1); "
            "ls -l /etc/systemd/system/systemd-coredump.socket 2>&1 | head -1; "
            "echo '=== enabling ==='; "
            "systemctl unmask systemd-coredump.socket systemd-coredump@.service 2>&1; "
            "systemctl daemon-reload 2>&1; "
            "systemctl start systemd-coredump.socket 2>&1; "
            "sysctl -w kernel.core_pattern='|/usr/lib/systemd/systemd-coredump %P %u %g %s %t %c %h' 2>&1; "
            "sysctl -w kernel.core_pipe_limit=16 2>&1; "
            f"for p in $(pgrep -u {self.s.uid}); do prlimit --core=unlimited:unlimited --pid \"$p\" 2>/dev/null; done; "
            "echo '=== core state after ==='; "
            "echo core_pattern=$(cat /proc/sys/kernel/core_pattern); "
            "echo coredump_socket=$(systemctl is-active systemd-coredump.socket 2>&1); "
            "SW=$(pidof sway); echo sway_pid=$SW; "
            "grep -iE 'core' /proc/$SW/limits 2>/dev/null; "
            "echo '=== self-test: crash a throwaway process ==='; "
            "sleep 25 & TP=$!; prlimit --core=unlimited:unlimited --pid $TP 2>/dev/null; "
            "kill -SEGV $TP 2>/dev/null; sleep 5; "
            "coredumpctl list --no-pager 2>&1 | tail -6"
        )
        try:
            rc, text = self.s.guest.run(cmd, 90)
        except Exception as exc:
            text = f"enable_cores failed: {exc}"
        with open(os.path.join(self.dir, "core-setup.txt"), "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
        lines = [ln for ln in text.splitlines() if ln.strip()]
        self.log(f"cores on: {lines[-1] if lines else 'done'}")

    def capture_death(self):
        """When a core program of the session died, record its last journal output, so the soak
        report says why it died and not only that it is gone. sway's own stderr is piped to the
        journal (-t quarkos-session by sway-session), and the soak turned core dumps back on
        (enable_cores), so capture_backtrace can symbolise the core too. Written to
        soak/death-capture.txt."""
        if not any(p in f for f in self.failures for p in ("sway", "waybar", "mako", "greetd")):
            return
        cmd = (
            "echo '=== journalctl -t quarkos-session (sway stderr) tail ==='; "
            "journalctl -t quarkos-session --no-pager -n 500 2>&1 | tail -250; "
            "echo; echo '=== user session journal (_UID=1000) warning+ tail ==='; "
            "journalctl _UID=1000 -p warning --no-pager -n 150 2>&1; "
            "echo; echo '=== greetd unit journal tail ==='; "
            "journalctl -u greetd --no-pager -n 80 2>&1; "
            "echo; echo '=== coredumpctl list ==='; coredumpctl list --no-pager 2>&1 | tail -15; "
            "echo; echo '=== dmesg tail ==='; dmesg 2>&1 | tail -50; "
            "echo; echo '=== last sway/wlroots lines, whole boot ==='; "
            "journalctl -b --no-pager 2>&1 | grep -iE 'sway|wlr|assert|segfault|terminate|abort' | tail -60; "
            "echo; echo '=== core_pattern + limit ==='; cat /proc/sys/kernel/core_pattern; ulimit -c"
        )
        try:
            rc, text = self.s.guest.run(cmd, 120)
        except Exception as exc:
            text = f"capture failed: {exc}"
        with open(os.path.join(self.dir, "death-capture.txt"), "w", encoding="utf-8") as fh:
            fh.write(text)
        self.capture_backtrace()

    def capture_backtrace(self):
        """Append the backtrace of the crash from systemd-coredump, so the report names the crash
        site and not only that sway is gone. enable_cores turned core dumps back on for the run, so
        the core is stored and coredumpctl prints the stack with libdw (no debugger in the image);
        debuginfod fills in symbols over the guest network when it is reachable. systemd-coredump may
        still be writing when sway is first seen gone, so the core is waited for. Appended to
        soak/death-capture.txt; a short note is written when there is no core."""
        cmd = (
            "echo; echo '=== coredumpctl (crash backtrace) ==='; "
            "for i in $(seq 1 45); do coredumpctl list --no-pager 2>/dev/null | grep -q sway && break; sleep 2; done; "
            "coredumpctl list --no-pager 2>&1 | tail -15; echo; "
            "echo '--- systemd-coredump journal ---'; "
            "journalctl -t systemd-coredump --no-pager -n 40 2>&1 | tail -40; echo; "
            "echo '--- stored cores ---'; ls -l /var/lib/systemd/coredump/ 2>&1 | tail -10; echo; "
            "DEBUGINFOD_URLS=https://debuginfod.fedoraproject.org/ DEBUGINFOD_TIMEOUT=20 "
            "coredumpctl info sway --no-pager 2>&1 | tail -250"
        )
        try:
            rc, text = self.s.guest.run(cmd, 360)
        except Exception as exc:
            text = f"\n=== coredumpctl backtrace ===\ncapture failed: {exc}\n"
        with open(os.path.join(self.dir, "death-capture.txt"), "a", encoding="utf-8") as fh:
            fh.write("\n" + text)

    def run(self):
        g = self.s.guest
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "guest-health.sh"), "rb") as fh:
            g.put("/tmp/health.sh", fh.read())
        self.enable_cores()
        end = self.t0 + self.minutes * 60
        next_sample = next_shot = next_lock = self.t0
        next_lock = self.t0 + 25 * 60
        self.sample()
        while time.monotonic() < end and not self.failures:
            now = time.monotonic()
            if now >= next_sample:
                self.sample()
                next_sample = now + 60
            if now >= next_shot:
                self.shot()
                next_shot = now + 300
            if now >= next_lock:
                self.lock_and_unlock()
                next_lock = time.monotonic() + 25 * 60
            try:
                self.act()
            except Exception as exc:  # one action that goes wrong does not end the soak
                self.errors += 1
                self.log(f"action failed: {type(exc).__name__}: {exc}")
                if not self.s.alive():
                    self.failures.append(f"sway ended (at {int(self.elapsed() // 60)} min)")
        self.capture_death()
        self.sample()
        self.shot()
        out = self.summary()
        try:  # the errors of the whole boot, the same line counted once, for a person to read
            rc, text = self.s.guest.run(
                "journalctl -b -p err --no-pager --quiet | cut -c1-230 | sed -E 's/^[A-Z][a-z]{2} +[0-9]+ [0-9:]+ [^ ]+ //; s/\\[[0-9]+\\]//' "
                "| sort | uniq -c | sort -rn | head -15", 60)
            out["journal_errors_text"] = text
        except Exception:
            out["journal_errors_text"] = ""
        return out

    def summary(self):
        s = self.samples
        first, last = s[0], s[-1]
        mem = [x["mem_avail_kb"] for x in s if "mem_avail_kb" in x]
        slope = None
        # a short run says nothing of a trend. kB of available memory per hour, from the means of
        # the first and the last third of the samples
        if len(mem) > 25 and s[-1]["t"] > 30 * 60:
            third = max(1, len(mem) // 3)
            hours = (s[-1]["t"] - s[0]["t"]) * (2 / 3) / 3600 or 1
            slope = (sum(mem[-third:]) / third - sum(mem[:third]) / third) / hours
        notes = list(self.notes)
        if slope is not None and slope < -50 * 1024:
            notes.append(f"available memory fell by about {-slope / 1024:.0f} MB per hour")
        for key, what in (("rss_sway_kb", "sway"), ("fds_sway", "the open files of sway")):
            if first.get(key) and last.get(key, 0) > 3 * first[key] and last[key] > (200 * 1024 if key.startswith("rss") else 500):
                notes.append(f"{what} grew from {first[key]} to {last[key]}")
        return {"minutes": round(self.elapsed() / 60, 1), "wanted_minutes": self.minutes, "seed": self.seed, "actions": self.counts,
                "action_errors": self.errors, "samples": len(s), "windows_max": self.windows_max, "locks": self.locks,
                "failures": self.failures, "notes": notes, "first": first, "last": last,
                "mem_avail_min_kb": min(mem) if mem else None, "mem_slope_kb_per_hour": slope,
                "series": [{k: x.get(k) for k in ("t", "mem_avail_kb", "rss_sway_kb", "rss_brave_kb", "rss_terminals_kb", "windows", "load1",
                                                   "fds_sway", "journal_errors", "procs")} for x in s[::15]]}


def run(s, config, minutes, seed, out):
    """the soak, inside a session that is logged in. Never raises: what went wrong is in the result"""
    soak = Soak(s, config, minutes, seed, out)
    try:
        return soak.run()
    except Exception as exc:
        soak.failures.append(f"the soak itself stopped: {type(exc).__name__}: {exc}")
        try:
            return soak.summary()
        except Exception:
            return {"failures": soak.failures, "minutes": round(soak.elapsed() / 60, 1), "wanted_minutes": minutes, "seed": seed,
                    "actions": soak.counts, "notes": [], "samples": 0, "series": []}
