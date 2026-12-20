"""tests of ci/vm/session.py: what is read from the sway config of the image, and what the keys are"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "ci", "vm"))
import report  # noqa: E402
import session  # noqa: E402

CONFIG = os.path.join(HERE, "..", "system_files", "usr", "share", "quarkos", "sway", "config")


class FakeQmp:
    def __init__(self):
        self.sent = []

    def send_keys(self, *keys):
        self.sent.append(list(keys))


class Keys(unittest.TestCase):
    def test_a_combination_becomes_the_keys_of_the_machine(self):
        self.assertEqual(session.qcodes("Mod4+space"), ["meta_l", "spc"])
        self.assertEqual(session.qcodes("Mod4+Shift+l"), ["meta_l", "shift", "l"])
        self.assertEqual(session.qcodes("Ctrl+Mod1+Return"), ["ctrl", "alt", "ret"])
        self.assertEqual(session.qcodes("Print"), ["print"])
        self.assertEqual(session.qcodes("Mod4+bracketleft"), ["meta_l", "bracket_left"])

    def test_a_key_that_is_not_known_is_none_and_not_a_guess(self):
        self.assertIsNone(session.qcodes("XF86AudioRaiseVolume"))
        self.assertIsNone(session.qcodes("Mod4+nonsense"))

    def test_typing_uses_shift_for_capitals_and_underscore(self):
        q = FakeQmp()
        session.type_text(q, "aB3-_\n", delay=0)
        self.assertEqual(q.sent, [["a"], ["shift", "b"], ["3"], ["minus"], ["shift", "minus"], ["ret"]])

    def test_a_character_that_cannot_be_typed_is_an_error(self):
        with self.assertRaises(ValueError):
            session.type_text(FakeQmp(), "pass word!", delay=0)

    def test_a_urlsafe_secret_can_always_be_typed(self):
        import secrets
        q = FakeQmp()
        for _ in range(50):
            session.type_text(q, secrets.token_urlsafe(18), delay=0)


class Config(unittest.TestCase):
    def test_the_variables_are_replaced_and_the_modes_are_left_out(self):
        text = ('set $mod Mod4\nset $term foot\nbindsym $mod+space exec $term\n'
                'mode "resize" {\n    bindsym Return exec evil\n}\n'
                'bindsym --locked XF86AudioMute exec quarkos-osd mute\n'
                'bindsym $mod+x exec --no-startup-id something\n')
        b = session.parse_config(text)
        self.assertEqual([x["combo"] for x in b], ["Mod4+space", "XF86AudioMute", "Mod4+x"])
        self.assertEqual(b[0]["command"], "foot")
        self.assertEqual(b[0]["keys"], ["meta_l", "spc"])
        self.assertEqual(b[1]["flags"], ["--locked"])
        self.assertEqual(b[2]["command"], "something")

    def test_a_terminal_is_any_terminal_so_a_change_of_terminal_changes_nothing_here(self):
        for term in ("kitty", "alacritty", "foot"):
            b = session.parse_config(f"set $term {term}\nbindsym Mod4+space exec $term\n")[0]
            self.assertEqual(session.classify(b)[0], "window", term)

    def test_each_kind_of_binding_is_told_apart(self):
        def kind(line):
            return session.classify(session.parse_config("set $mod Mod4\n" + line + "\n")[0])[0]
        self.assertEqual(kind("bindsym $mod+Return exec brave-origin"), "window")
        self.assertEqual(kind("bindsym $mod+n exec kitty --class quarkos-control quarkos-control"), "window")
        self.assertEqual(kind("bindsym $mod+Ctrl+l exec quarkos-lock"), "lock")
        self.assertEqual(kind("bindsym Shift+Print exec quarkos-screenshot screen"), "screenshot")
        self.assertEqual(kind("bindsym Print exec quarkos-screenshot area"), "skip")
        self.assertEqual(kind("bindsym --locked XF86AudioMute exec quarkos-osd mute"), "skip")
        self.assertEqual(kind("bindsym $mod+Shift+t exec quarkos-theme-switch"), "skip")
        self.assertEqual(kind("bindsym $mod+p exec some-new-thing"), "press")


class RealConfig(unittest.TestCase):
    """the sway config that ships in the image: if it moves away from what the session test understands, this fails here"""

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

    def test_no_variable_is_left_in_a_command(self):
        for b in self.bindings:
            self.assertNotIn("$", b["command"], b["command"])
            self.assertNotIn("$", b["combo"], b["combo"])


class SessionReport(unittest.TestCase):
    def test_the_section_shows_each_step_and_the_screens(self):
        s = {"user": "tester", "failures": [], "steps": [
            {"name": "login at the greeter", "ok": True, "seconds": 7.5, "shot": "01-desktop.png"},
            {"name": "Mod4+space -> kitty", "judged": True, "ok": True, "result": "a window opened: kitty", "seconds": 2.0, "shot": "02-x.png"},
            {"name": "Mod4+p -> thing", "judged": False, "result": "pressed", "shot": "03-y.png"}]}
        text = "\n".join(report.session_section(s))
        for part in ("### The session", "login at the greeter", "a window opened: kitty", "`session/02-x.png`", "pressed"):
            self.assertIn(part, text)
        self.assertEqual(report.session_section(None), [])

    def test_a_failure_of_the_session_fails_the_verdict(self):
        m = {"boot": {"shell_ready_s": 1, "system_state": "running"}, "greetd": {"state": "active"},
             "dns": {"answered_by_a_link": False}, "luks": {"devices": 0, "tpm2_token": False},
             "audit": {"fail": 0}, "session": {"failures": ["Mod4+space (kitty) opened no window"]}}
        self.assertIn("session: Mod4+space (kitty) opened no window", report.verdict(m))
        m["session"] = {"failures": []}
        self.assertEqual(report.verdict(m), [])


if __name__ == "__main__":
    unittest.main()
