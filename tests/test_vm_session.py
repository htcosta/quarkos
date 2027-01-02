"""tests of ci/vm/session.py: what is read from the niri config of the image, and what the keys are"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "ci", "vm"))
import report  # noqa: E402
import session  # noqa: E402
import walk  # noqa: E402

CONFIG = os.path.join(HERE, "..", "system_files", "usr", "share", "quarkos", "niri", "config.kdl")


class FakeQmp:
    def __init__(self):
        self.sent = []

    def send_keys(self, *keys):
        self.sent.append(list(keys))


class Keys(unittest.TestCase):
    def test_a_combination_becomes_the_keys_of_the_machine(self):
        self.assertEqual(session.qcodes("Mod+Space"), ["meta_l", "spc"])
        self.assertEqual(session.qcodes("Mod+Shift+L"), ["meta_l", "shift", "l"])
        self.assertEqual(session.qcodes("Ctrl+Alt+Return"), ["ctrl", "alt", "ret"])
        self.assertEqual(session.qcodes("Print"), ["print"])
        self.assertEqual(session.qcodes("Mod+BracketLeft"), ["meta_l", "bracket_left"])

    def test_a_key_that_is_not_known_is_none_and_not_a_guess(self):
        self.assertIsNone(session.qcodes("XF86AudioRaiseVolume"))
        self.assertIsNone(session.qcodes("Mod+nonsense"))

    def test_typing_uses_shift_for_capitals_and_underscore(self):
        q = FakeQmp()
        session.type_text(q, "aB3-_\n", delay=0)
        self.assertEqual(q.sent, [["a"], ["shift", "b"], ["3"], ["minus"], ["shift", "minus"], ["ret"]])

    def test_a_character_that_cannot_be_typed_is_an_error(self):
        with self.assertRaises(ValueError):
            session.type_text(FakeQmp(), "pass word\x01", delay=0)

    def test_what_a_command_and_an_address_need_can_be_typed(self):
        q = FakeQmp()
        session.type_text(q, "ps -e | wc -l", delay=0)
        self.assertIn(["shift", "backslash"], q.sent)
        q = FakeQmp()
        session.type_text(q, "data:text/html,<h1>soak 7</h1>", delay=0)
        for keys in (["shift", "comma"], ["shift", "dot"], ["shift", "semicolon"], ["slash"]):
            self.assertIn(keys, q.sent)

    def test_every_command_and_page_of_the_soak_can_be_typed(self):
        import soak
        q = FakeQmp()
        for text in soak.TERMINAL_COMMANDS + [p.format(n=7) for p in soak.PAGES]:
            session.type_text(q, text, delay=0)

    def test_a_urlsafe_secret_can_always_be_typed(self):
        import secrets
        q = FakeQmp()
        for _ in range(50):
            session.type_text(q, secrets.token_urlsafe(18), delay=0)


class Config(unittest.TestCase):
    def test_the_bindings_are_read_with_their_properties_and_nothing_else_is(self):
        text = ('input {\n    touchpad { tap; }\n}\nbinds {\n    // a comment { spawn "no"; }\n'
                '    Mod+Space repeat=false { spawn "foot"; }\n'
                '    XF86AudioMute allow-when-locked=true repeat=false { spawn "/usr/libexec/quarkos/osd" "volume" "mute"; }\n'
                '    Mod+L { focus-column-right; }\n'
                '    Mod+Minus { set-column-width "-10%"; }\n}\n'
                'window-rule { open-floating true; }\n')
        b = session.parse_all(text)
        self.assertEqual([x["combo"] for x in b], ["Mod+Space", "XF86AudioMute", "Mod+L", "Mod+Minus"])
        self.assertEqual([x["command"] for x in b],
                         ["foot", "/usr/libexec/quarkos/osd volume mute", "focus-column-right", "set-column-width -10%"])
        self.assertEqual(b[0]["keys"], ["meta_l", "spc"])
        self.assertEqual(b[1]["flags"], ["allow-when-locked=true", "repeat=false"])
        self.assertEqual([x["combo"] for x in session.parse_config(text)], ["Mod+Space", "XF86AudioMute"])

    def bind(self, line):
        return session.parse_config("binds {\n    " + line + "\n}\n")[0]

    def test_a_terminal_is_any_terminal_so_a_change_of_terminal_changes_nothing_here(self):
        for term in ("kitty", "alacritty", "foot"):
            self.assertEqual(session.classify(self.bind(f'Mod+Space {{ spawn "{term}"; }}'))[0], "window", term)

    def test_each_kind_of_binding_is_told_apart(self):
        def kind(line):
            return session.classify(self.bind(line))[0]
        self.assertEqual(kind('Mod+Return { spawn "brave-origin"; }'), "window")
        self.assertEqual(kind('Mod+N { spawn "kitty" "--class" "quarkos-control" "quarkos-control"; }'), "window")
        self.assertEqual(kind('Mod+Ctrl+L allow-when-locked=true { spawn "quarkos" "lock"; }'), "lock")
        self.assertEqual(kind('Shift+Print { spawn "quarkos" "screenshot" "screen"; }'), "screenshot")
        self.assertEqual(kind('Print { spawn "quarkos" "screenshot" "area"; }'), "skip")
        self.assertEqual(kind('XF86AudioMute { spawn "/usr/libexec/quarkos/osd" "volume" "mute"; }'), "skip")
        self.assertEqual(kind('Mod+Shift+T { spawn "quarkos" "theme" "--variant" "toggle"; }'), "skip")
        self.assertEqual(kind('Mod+N { spawn "quarkos" "control" "toggle"; }'), "window")
        self.assertEqual(kind('Mod+M { spawn "quarkos" "control" "headset" "toggle"; }'), "press")
        self.assertEqual(kind('Mod+P { spawn-sh "some-new-thing | cat"; }'), "press")


class RealConfig(unittest.TestCase):
    """the niri config that ships in the image: if it moves away from what the session test understands, this fails here"""

    def setUp(self):
        with open(CONFIG, encoding="utf-8") as fh:
            self.bindings = session.parse_config(fh.read())

    def test_the_config_has_bindings_that_start_programs(self):
        self.assertGreaterEqual(len(self.bindings), 5)

    def test_the_terminal_the_browser_the_lock_and_the_screenshot_are_all_found(self):
        kinds = {}
        for b in self.bindings:
            kinds.setdefault(session.classify(b)[0], []).append(b["combo"])
        self.assertTrue(kinds.get("window"), "no key opens a window")
        self.assertTrue(kinds.get("lock"), "no key locks the screen")
        self.assertTrue(kinds.get("screenshot"), "no key makes a screenshot")

    def test_every_key_that_is_pressed_is_one_the_test_can_press(self):
        for b in self.bindings:
            kind, why = session.classify(b)
            if kind != "skip":
                self.assertIsNotNone(b["keys"], f"{b['combo']} cannot be pressed")

    def test_every_line_of_the_bindings_is_read(self):
        with open(CONFIG, encoding="utf-8") as fh:
            block = fh.read().split("\nbinds {\n")[1].split("\n}\n")[0]
        lines = [line for line in block.splitlines() if line.strip() and not line.strip().startswith("//")]
        self.assertEqual(len(session.parse_all("binds {\n" + block + "\n}\n")), len(lines))

    def test_no_key_is_bound_twice(self):
        with open(CONFIG, encoding="utf-8") as fh:
            combos = [b["combo"].lower() for b in session.parse_all(fh.read())]
        self.assertEqual(sorted(set(combos)), sorted(combos))

    def test_the_locked_screen_takes_the_lock_and_the_media_keys_only(self):
        with open(CONFIG, encoding="utf-8") as fh:
            locked = [b for b in session.parse_all(fh.read()) if "allow-when-locked=true" in b["flags"]]
        for b in locked:
            self.assertTrue(b["command"] == "quarkos lock" or b["command"].startswith("/usr/libexec/quarkos/osd "), b)



STEPS = ("{a} Keyboard\n{b} Disk\n{c} Account\n{d} Encryption\n{e} Computer name\n{f} Time zone\n{g} Network\n"
         "{h} DNS\n{i} Time\n{k} Software\n{j} Summary")


def screen(body, done=0):
    """a page as the console shows it: the list of steps on the left, which names every step, and the page"""
    marks = {k: "[x]" if i < done else "[ ]" for i, k in enumerate("abcdefghijk")}
    return "quarkos installer   welcome\n" + STEPS.format(**marks).replace("\n", "  |  ") + "\n" + body


class Pages(unittest.TestCase):
    def setUp(self):
        self.rules = walk.pages("tester", "pw", "pp", "vda")

    def name(self, text):
        return walk.match(self.rules, text)[0]

    def test_a_page_is_told_by_its_body_and_not_by_the_list_of_steps(self):
        self.assertEqual(self.name(screen("Welcome to quarkos. This installs quarkos on this computer")), "welcome")
        self.assertEqual(self.name(screen("step 1 of 10\nKeyboard layout\ntype to filter", 0)), "keyboard")
        self.assertEqual(self.name(screen("step 3 of 10\nYour account\nUser name", 2)), "account")
        self.assertEqual(self.name(screen("step 6 of 10\nTime zone\ntype to filter", 5)), "time zone")
        self.assertEqual(self.name(screen("step 10 of 10\nSummary\nEverything on /dev/vda is erased", 9)), "summary")

    def test_the_welcome_page_is_not_taken_for_a_page_that_it_names(self):
        # the real page lists what will be asked, and so names the pages
        welcome = ("Welcome to quarkos. This installs quarkos on this computer.\n"
                   "You will be asked for: Keyboard layout, Name of the computer, The disk, Time zone, "
                   "Your account, Network, How the disk unlocks, DNS and time")
        self.assertEqual(self.name(screen(welcome)), "welcome")
        self.assertEqual(walk.match(self.rules, screen(welcome))[1], ["enter"])

    def test_the_software_page_is_skipped_with_enter_and_is_not_a_word_of_the_steps(self):
        page = ("All of this is optional and is not part of the system image. It is downloaded from the vendors\n"
                "Tick nothing to skip. Anything left out can be installed later with: quarkos addons install NAME\n"
                "Software   [ ] NetBird   [ ] Tailscale   [ ] Twingate")
        name, keys = walk.match(self.rules, screen("step 10 of 11\n" + page, 9))
        self.assertEqual((name, keys), ("software", ["enter"]))
        # the word of the step in the list on the other pages does not make them the software page
        self.assertEqual(self.name(screen("step 6 of 11\nTime zone\ntype to filter", 5)), "time zone")
        self.assertEqual(self.name(screen("step 9 of 11\nTime servers\nCloudflare", 8)), "time servers")

    def test_the_list_of_steps_alone_is_no_page(self):
        self.assertIsNone(self.name(screen("")))
        self.assertIsNone(self.name(screen("installing the system ...", 9)))

    def test_the_encryption_pages_and_the_last_page(self):
        self.assertEqual(self.name(screen("Unlock the disk with\nPassphrase\nTPM", 3)), "unlock")
        self.assertEqual(self.name(screen("Disk passphrase\n", 3)), "disk passphrase")
        self.assertEqual(self.name(screen("Make a recovery key? (y/n)", 3)), "recovery key")
        self.assertEqual(self.name(screen("quarkos is installed\nrecovery key 6C5V-DKH7-AB2C-D3EF-GH4J-K5MN-P6QR-S7TV", 10)), "done")

    def test_the_account_page_types_the_name_and_the_password_twice(self):
        keys = walk.match(self.rules, screen("Your account"))[1]
        self.assertEqual([k for k in keys if isinstance(k, tuple)], [("type", "tester"), ("type", "pw"), ("type", "pw")])
        self.assertEqual(keys.count("enter"), 3)

    def test_the_recovery_key_is_found_on_the_last_page(self):
        text = "quarkos is installed\nWrite this down once:\n  6C5V-DKH7-AB2C-D3EF-GH4J-K5MN-P6QR-S7TV\n"
        self.assertEqual(walk.RECOVERY_KEY.search(text).group(0), "6C5V-DKH7-AB2C-D3EF-GH4J-K5MN-P6QR-S7TV")
        self.assertIsNone(walk.RECOVERY_KEY.search("quarkos is installed on the disk vda-1234"))

    def test_the_summary_asks_for_the_name_of_the_disk(self):
        keys = walk.match(self.rules, screen("Summary"))[1]
        self.assertEqual(keys[0], ("type", "vda"))


class Probe(unittest.TestCase):
    """judge_probe: the verdict on what a browser domain reached in the session"""

    def setUp(self):
        self.control = {n: True for n in session.BROWSER_MAY | session.BROWSER_MAY_NOT}
        self.good = {n: n in session.BROWSER_MAY for n in self.control} | {"domain": "brave_t"}

    def judge(self, **changed):
        return session.judge_probe("brave_t", self.good | changed, self.control)

    def test_its_own_sockets_and_nothing_else_is_right(self):
        self.assertEqual(self.judge(), [])

    def test_a_way_out_and_a_lost_function_are_named(self):
        self.assertEqual(self.judge(podman=True), ["it reaches podman"])
        self.assertEqual(self.judge(pipewire=False), ["it does not reach pipewire"])
        self.assertEqual(self.judge(**{"virtual keyboard on the browser's socket": True}),
                         ["its wayland socket has a virtual keyboard"])

    def test_a_probe_in_another_domain_shows_nothing(self):
        self.assertEqual(self.judge(domain="unconfined_t"), ["the probe ran in unconfined_t"])

    def test_a_refusal_counts_only_when_an_ordinary_program_gets_through(self):
        self.control["podman"] = False
        self.assertEqual(self.judge(), ["an ordinary program does not reach podman either"])
        self.control["podman"] = None
        self.assertEqual(self.judge(), ["nothing to try for podman"])


class Reuse(unittest.TestCase):
    def test_a_browser_that_is_open_takes_the_second_start_and_makes_no_window(self):
        open_ = [{"id": 5, "app_id": "brave-origin", "name": "x", "pid": 9}]
        self.assertTrue(session.reused_browser("brave-origin", open_))

    def test_no_browser_open_means_a_window_must_come(self):
        self.assertFalse(session.reused_browser("brave-origin", []))
        self.assertFalse(session.reused_browser("brave-origin", None))
        self.assertFalse(session.reused_browser("brave-origin", [{"id": 1, "app_id": "kitty", "pid": 2}]))

    def test_a_terminal_is_never_taken_for_a_reused_instance(self):
        self.assertFalse(session.reused_browser("kitty", [{"id": 5, "app_id": "brave-origin", "pid": 9}]))


class SessionReport(unittest.TestCase):
    def test_the_section_shows_each_step_and_the_screens(self):
        s = {"user": "tester", "failures": [], "steps": [
            {"name": "login at the greeter", "ok": True, "seconds": 7.5, "shot": "01-desktop.png"},
            {"name": "Mod+space -> kitty", "judged": True, "ok": True, "result": "a window opened: kitty", "seconds": 2.0, "shot": "02-x.png"},
            {"name": "Mod+p -> thing", "judged": False, "result": "pressed", "shot": "03-y.png"}]}
        text = "\n".join(report.session_section(s))
        for part in ("### The session", "login at the greeter", "a window opened: kitty", "`session/02-x.png`", "pressed"):
            self.assertIn(part, text)
        self.assertEqual(report.session_section(None), [])

    def test_a_failure_of_the_session_fails_the_verdict(self):
        m = {"boot": {"shell_ready_s": 1, "system_state": "running"}, "greetd": {"state": "active"},
             "dns": {}, "luks": {"devices": 0, "tpm2_token": False},
             "audit": {"fail": 0}, "session": {"failures": ["Mod+space (kitty) opened no window"]}}
        self.assertIn("session: Mod+space (kitty) opened no window", report.verdict(m))
        m["session"] = {"failures": []}
        self.assertEqual(report.verdict(m), [])


if __name__ == "__main__":
    unittest.main()
