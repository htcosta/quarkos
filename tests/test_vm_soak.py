"""tests of ci/vm/soak.py: what is certain, what is a note, and that the same seed is the same soak"""
import os
import random
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "ci", "vm"))
import report  # noqa: E402
import session  # noqa: E402
import soak  # noqa: E402

CONFIG = os.path.join(HERE, "..", "system_files", "usr", "share", "quarkos", "niri", "config.kdl")
GOOD = ("uptime_s=900\nload1=0.35\nmem_total_kb=6000000\nmem_avail_kb=4800000\nswap_used_kb=0\nprocs=160\nzombies=0\nalive_niri=1\n"
        "alive_waybar=1\nalive_mako=1\nalive_greetd=1\nfds_niri=60\nrss_niri_kb=90000\nrss_waybar_kb=30000\nrss_brave_kb=0\n"
        "rss_terminals_kb=0\nfailed_units=0\nkernel_bad=0\nkernel_warn=0\njournal_errors=3\ncoredumps=\nvar_used_pct=11\n")


class Samples(unittest.TestCase):
    def test_the_lines_of_the_guest_become_numbers_and_words(self):
        s = soak.parse_sample(GOOD)
        self.assertEqual(s["mem_avail_kb"], 4800000)
        self.assertEqual(s["load1"], 0.35)
        self.assertEqual(s["coredumps"], "")
        self.assertEqual(s["alive_niri"], 1)

    def test_a_healthy_sample_has_nothing_to_report(self):
        s = soak.parse_sample(GOOD)
        self.assertEqual(soak.check_sample(s, s), ([], []))

    def test_each_certain_failure_is_found(self):
        base = soak.parse_sample(GOOD)
        for change, word in (("alive_niri=0", "niri is not running"), ("alive_waybar=0", "waybar is not running"),
                             ("alive_mako=0", "mako is not running"), ("kernel_bad=1", "kernel logged"),
                             ("failed_units=1", "failed during the soak"), ("mem_avail_kb=100000", "97 MB")):
            bad = dict(base, **soak.parse_sample(change))
            fails, _ = soak.check_sample(bad, base)
            self.assertTrue(any(word in f for f in fails), (change, fails))

    def test_what_was_already_there_at_the_start_is_not_a_failure(self):
        base = soak.parse_sample(GOOD.replace("kernel_bad=0", "kernel_bad=2").replace("failed_units=0", "failed_units=1"))
        self.assertEqual(soak.check_sample(base, base), ([], []))

    def test_a_coredump_of_the_session_fails_and_one_of_a_renderer_is_a_note(self):
        base = soak.parse_sample(GOOD)
        fails, notes = soak.check_sample(dict(base, coredumps="niri:1,brave:2,"), base)
        self.assertEqual(fails, ["a coredump of niri"])
        self.assertEqual(notes, ["a coredump of brave"])
        # the same dump again is not new
        again = dict(base, coredumps="niri:1,")
        self.assertEqual(soak.check_sample(again, again), ([], []))


class Random(unittest.TestCase):
    def test_the_same_seed_is_the_same_choices(self):
        a, b = random.Random(42), random.Random(42)
        self.assertEqual([soak.pick_weighted(a, soak.WEIGHTS) for _ in range(40)], [soak.pick_weighted(b, soak.WEIGHTS) for _ in range(40)])

    def test_every_kind_can_come_and_navigation_is_the_most_common(self):
        r = random.Random(1)
        picks = [soak.pick_weighted(r, soak.WEIGHTS) for _ in range(3000)]
        self.assertEqual(set(picks), set(soak.WEIGHTS))
        self.assertEqual(max(set(picks), key=picks.count), "nav")


class Bindings(unittest.TestCase):
    """the keys that the soak will press come from the config of the image"""

    def setUp(self):
        with open(CONFIG, encoding="utf-8") as fh:
            self.all = session.parse_all(fh.read())

    def test_there_are_keys_to_move_and_split_and_switch_workspaces(self):
        cmds = [b["command"] for b in self.all if not b["exec"]]
        for word in ("focus-column", "move-column", "focus-workspace", "toggle-column-tabbed", "fullscreen", "close-window"):
            self.assertTrue(any(c.startswith(word) for c in cmds), word)

    def test_the_random_keys_never_leave_the_session_or_enter_a_mode(self):
        random_keys = [b for b in self.all if b["keys"] and not b["exec"] and not any(b["command"].startswith(x) for x in soak.NOT_RANDOM)
                       and not b["command"].startswith("close-window")]
        self.assertGreater(len(random_keys), 20)
        for b in random_keys:
            self.assertFalse(b["command"].startswith(("quit", "load-config", "toggle-overview", "show-hotkey")), b)

    def test_the_exec_bindings_are_the_same_as_before(self):
        with open(CONFIG, encoding="utf-8") as fh:
            old = {b["combo"] for b in session.parse_config(fh.read())}
        self.assertEqual({b["combo"] for b in self.all if b["exec"]}, old)


class Report(unittest.TestCase):
    def test_the_section_has_the_numbers_the_seed_and_what_stopped_it(self):
        s = soak.parse_sample(GOOD)
        sk = {"minutes": 30.0, "wanted_minutes": 180, "seed": 4711, "actions": {"nav": 90, "launch": 20}, "action_errors": 1, "samples": 30,
              "windows_max": 6, "locks": 1, "failures": ["niri is not running (at 30 min)"], "notes": ["a coredump of brave (at 12 min)"],
              "first": s, "last": s, "mem_avail_min_kb": 4000000, "series": [dict(t=0, mem_avail_kb=4800000, rss_niri_kb=90000, windows=1, load1=0.3)]}
        text = "\n".join(report.soak_section(sk))
        for part in ("### The soak", "30.0 of 180 minutes", "seed `4711`", "nav 90", "niri is not running", "a coredump of brave", "every 15 minutes"):
            self.assertIn(part, text)
        self.assertEqual(report.soak_section(None), [])

    def test_a_failure_of_the_soak_fails_the_verdict(self):
        m = {"boot": {"shell_ready_s": 1, "system_state": "running"}, "greetd": {"state": "active"}, "dns": {"answered_by_a_link": False},
             "luks": {"devices": 0, "tpm2_token": False}, "audit": {"fail": 0}, "soak": {"failures": ["waybar is not running (at 5 min)"]}}
        self.assertIn("soak: waybar is not running (at 5 min)", report.verdict(m))
        m["soak"] = {"failures": []}
        self.assertEqual(report.verdict(m), [])


if __name__ == "__main__":
    unittest.main()
