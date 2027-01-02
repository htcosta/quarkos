#!/usr/bin/python3
"""Tests of the look of the quarkos commands: the shell library (ui.sh), the Python one (ui.py) and the
front door (/usr/bin/quarkos). Both libraries must print the same bytes for the same call. Run:
python3 tests/test_ui.py (also run by the test-scripts stage)."""
import os
import re
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SF = os.path.join(os.path.dirname(HERE), "system_files")
SHARE = os.path.join(SF, "usr", "share", "quarkos")
QUARKOS = os.path.join(SF, "usr", "bin", "quarkos")


def env(**kw):
    e = {k: v for k, v in os.environ.items() if k not in ("NO_COLOR", "QUARKOS_UI_COLOR", "COLUMNS", "TERM")}
    e.update(QUARKOS_SHARE=SHARE, LANG="C.UTF-8", COLUMNS="64", TERM="xterm")
    e.update(kw)
    return e


def sh(script, **kw):
    return subprocess.run(["bash", "-c", f'. "{SHARE}/ui.sh"; {script}'], capture_output=True, text=True, env=env(**kw))


def py(script, **kw):
    code = f'import sys; sys.path.insert(0, "{SHARE}"); import ui\n{script}'
    return subprocess.run(["python3", "-I", "-c", code], capture_output=True, text=True, env=env(**kw))


SAME = [
    ('ui_title Add-ons "1 of 6 installed"', 'ui.title("Add-ons", "1 of 6 installed")'),
    ('ui_head quarkos status "needs attention" warn', 'ui.head("quarkos", "status", "needs attention", "warn")'),
    ('ui_head quarkos status "all good"', 'ui.head("quarkos", "status", "all good")'),
    ('ui_head quarkos status "needs attention" warn 52; ui_rule 52', 'ui.head("quarkos", "status", "needs attention", "warn", 52); ui.rule(52)'),
    ('ui_ok downloaded "netbird 0.85.2"', 'ui.ok("downloaded", "netbird 0.85.2")'),
    ('ui_warn "login screen" "stays light"', 'ui.warn("login screen", "stays light")'),
    ('ui_fail "service" "not running"', 'ui.fail("service", "not running")'),
    ('ui_note quiet', 'ui.note("quiet")'),
    ('ui_kv disk "8.0G of 99G"', 'ui.kv("disk", "8.0G of 99G")'),
    ('ui_next "quarkos addons login netbird" "opens the login link"; ui_next "quarkos status"',
     'ui.next("quarkos addons login netbird", "opens the login link"); ui.next("quarkos status")'),
    ('ui_usage "quarkos theme VERB"; ui_section verbs; ui_row set "the theme"; ui_example "quarkos theme list"',
     'ui.usage("quarkos theme VERB"); ui.section("verbs"); ui.row("set", "the theme"); ui.example("quarkos theme list")'),
]


class Look(unittest.TestCase):
    def test_shell_and_python_print_the_same_bytes(self):
        for color in ("0", "1"):
            for s, p in SAME:
                a = sh(s, QUARKOS_UI_COLOR=color)
                b = py(p, QUARKOS_UI_COLOR=color)
                self.assertEqual(a.stdout, b.stdout, f"{s} (colour {color})")
                self.assertEqual(a.returncode, 0, a.stderr)
                self.assertEqual(b.returncode, 0, b.stderr)

    def test_plain_without_a_terminal_or_with_no_color(self):
        for kw in ({}, {"NO_COLOR": "1"}):
            out = sh('ui_ok done detail; ui_next "a command"', **kw).stdout
            self.assertNotIn("\033", out)
        self.assertIn("✓ done", out)

    def test_colour_is_the_terminal_palette_and_the_accent_slot(self):
        out = sh('ui_title X; ui_ok a b; ui_warn c; ui_fail d', QUARKOS_UI_COLOR="1").stdout
        for code in ("\033[32m", "\033[33m", "\033[31m", "\033[1;38;5;16m", "\033[90m"):
            self.assertIn(code, out)
        self.assertNotIn("38;2;", out, "a 24-bit colour would keep its value when the theme changes")

    def test_a_glyph_is_always_there_and_the_console_gets_letters(self):
        out = sh('ui_ok a; ui_warn b; ui_fail c; ui_note d', TERM="linux").stdout
        self.assertEqual(out.splitlines()[0][:2], "ok")
        self.assertIn("x c", out)
        self.assertNotIn("✓", out)

    def test_the_title_says_what_it_is_about_after_a_hyphen(self):
        line = sh('ui_title Add-ons "1 of 6 installed"').stdout.splitlines()[0]
        self.assertEqual(line, "Add-ons - 1 of 6 installed")
        self.assertEqual(sh("ui_title Add-ons").stdout, "Add-ons\n\n")

    def test_an_error_goes_to_stderr_with_its_fix(self):
        r = sh('ui_error "netbird is not installed" "quarkos addons install netbird"')
        self.assertEqual(r.stdout, "")
        self.assertEqual(r.stderr, "✗ netbird is not installed\n  fix   quarkos addons install netbird\n")
        r = py('ui.error("netbird is not installed", "quarkos addons install netbird")')
        self.assertEqual(r.stderr, "✗ netbird is not installed\n  fix   quarkos addons install netbird\n")

    def test_ask_takes_the_default_without_a_terminal(self):
        self.assertEqual(py('print(ui.ask("Install it?"), ui.ask("Install it?", "y"))').stdout, "False True\n")

    def test_a_width_that_is_not_a_number_is_80_in_both(self):
        for value in ("abc", "0", "-5", "6x"):
            self.assertEqual(sh("ui_cols", COLUMNS=value).stdout, "80\n", value)
            self.assertEqual(py("print(ui.cols())", COLUMNS=value).stdout, "80\n", value)
        self.assertEqual(sh("ui_cols", COLUMNS="100").stdout, "100\n")
        self.assertEqual(py("print(ui.cols())", COLUMNS="100").stdout, "100\n")

    def test_not_root_asks_run0_with_a_unit_name_and_says_why(self):
        with tempfile.TemporaryDirectory() as d:
            fake = os.path.join(d, "run0")
            with open(fake, "w") as fh:
                fh.write('#!/bin/sh\nprintf "run0 %s\\n" "$*"\n')
            os.chmod(fake, 0o755)
            fid = os.path.join(d, "id")
            with open(fid, "w") as fh:
                fh.write("#!/bin/sh\necho 1000\n")
            os.chmod(fid, 0o755)
            prog = os.path.join(d, "prog")
            with open(prog, "w") as fh:
                fh.write(f'#!/bin/bash\n. "{SHARE}/ui.sh"\nui_need_root theme "$@"\necho root part\n')
            os.chmod(prog, 0o755)
            r = subprocess.run([prog, "set", "x"], capture_output=True, text=True,
                               env=env(PATH=d + ":" + os.environ["PATH"]))
            self.assertIn("this changes the system: it asks for the administrator password", r.stdout)
            self.assertRegex(r.stdout, rf"run0 --unit=quarkos-run-theme-[0-9a-f]{{8}} --background= {re.escape(prog)} set x")
            self.assertNotIn("root part", r.stdout)
            pyprog = os.path.join(d, "pyprog")
            with open(pyprog, "w") as fh:
                fh.write(f'#!/usr/bin/python3 -I\nimport os, sys\nos.geteuid = lambda: 1000\nsys.path.insert(0, "{SHARE}")\nimport ui\nui.need_root("addons")\n')
            os.chmod(pyprog, 0o755)
            r = subprocess.run([pyprog, "install", "x"], capture_output=True, text=True,
                               env=env(PATH=d + ":" + os.environ["PATH"]))
            self.assertRegex(r.stdout, rf"run0 --unit=quarkos-run-addons-[0-9a-f]{{8}} --background= {re.escape(pyprog)} install x")


class FrontDoor(unittest.TestCase):
    def run_q(self, *args):
        with tempfile.TemporaryDirectory() as d:
            for n in ("theme", "wallpaper", "addons", "tools", "status", "audit", "etc", "dns", "disk", "home", "lock",
                      "screenshot", "view", "workspace"):
                p = os.path.join(d, n)
                with open(p, "w") as fh:
                    fh.write(f'#!/bin/sh\necho "{n}: $*"\n')
                os.chmod(p, 0o755)
            return subprocess.run([QUARKOS, *args], capture_output=True, text=True,
                                  env=env(QUARKOS_CMD_DIR=d, QUARKOS_UI_COLOR="0"))

    def test_every_area_and_verb_reaches_its_program(self):
        table = {
            ("theme", "set", "signal"): "theme: set signal",
            ("theme", "wallpaper", "list"): "wallpaper: list",
            ("addons", "list"): "addons: list",
            ("tools", "audit"): "tools: audit",
            ("status",): "status: ",
            ("check", "audit", "--static"): "audit: --static",
            ("check", "etc", "scan"): "etc: scan",
            ("system", "dns", "off"): "dns: off",
            ("system", "disk", "status"): "disk: status",
            ("system", "home", "apply"): "home: apply",
            ("lock",): "lock: ",
            ("screenshot", "window"): "screenshot: window",
            ("view", "a.png", "b.pdf"): "view: a.png b.pdf",
            ("workspace", "mail"): "workspace: mail",
        }
        for args, want in table.items():
            r = self.run_q(*args)
            self.assertEqual(r.stdout.strip(), want.strip(), args)

    def test_help_lists_the_areas_and_an_unknown_one_is_refused(self):
        r = self.run_q("--help")
        for area in ("theme", "addons", "tools", "status", "check", "system", "control", "lock", "screenshot", "view",
                     "workspace"):
            self.assertIn(area, r.stdout)
        self.assertEqual(self.run_q().stdout, r.stdout)
        r = self.run_q("nosuch")
        self.assertEqual(r.returncode, 2)
        self.assertIn("quarkos has no area 'nosuch'", r.stderr)
        self.assertEqual(self.run_q("check", "nosuch").returncode, 2)
        self.assertIn("audit", self.run_q("check").stdout)
        self.assertIn("dns", self.run_q("system", "--help").stdout)

    def test_no_line_of_the_help_is_wider_than_64_columns(self):
        for args in (("--help",), ("check",), ("system",)):
            for line in self.run_q(*args).stdout.splitlines():
                self.assertLessEqual(len(line), 64, line)


class ControlToggle(unittest.TestCase):
    def toggle(self, window_open, *args):
        with tempfile.TemporaryDirectory() as d:
            windows = '[{"id":7,"app_id":"Alacritty"},{"id":9,"app_id":"quarkos-control"}]' if window_open else '[{"id":7,"app_id":null}]'
            for name, body in (("niri", f"#!/bin/sh\necho niri \"$@\" >> {d}/log\n[ \"$2\" != --json ] || echo '{windows}'\n"),
                               ("alacritty", f"#!/bin/sh\necho alacritty \"$@\" >> {d}/log\n")):
                with open(os.path.join(d, name), "w") as fh:
                    fh.write(body)
                os.chmod(os.path.join(d, name), 0o755)
            subprocess.run([QUARKOS, "control", "toggle", *args], capture_output=True, text=True,
                           env=env(PATH=d + ":" + os.environ["PATH"]))
            return open(os.path.join(d, "log")).read()

    def test_a_second_press_closes_the_window(self):
        log = self.toggle(True)
        self.assertIn("niri msg action close-window --id 9", log)
        self.assertNotIn("alacritty", log)

    def test_without_a_window_it_opens_one_on_the_section(self):
        log = self.toggle(False, "vpn")
        self.assertIn("alacritty --class quarkos-control -e quarkos-control vpn", log)


# every program behind `quarkos AREA VERB`, and the command line it is typed as
PROGRAMS = {
    "dns": "quarkos system dns", "home": "quarkos system home", "disk": "quarkos system disk",
    "etc": "quarkos check etc", "audit": "quarkos check audit", "status": "quarkos status",
    "screenshot": "quarkos screenshot", "theme": "quarkos theme", "wallpaper": "quarkos theme wallpaper",
    "addons": "quarkos addons", "tools": "quarkos tools", "channel": "quarkos update channel",
    "lock": "quarkos lock", "view": "quarkos view", "workspace": "quarkos workspace",
}
# the word that names what a program is given wrong, for the ones that take words at all
KIND = {"dns": "mode", "home": "verb", "disk": "verb", "etc": "verb", "audit": "option", "status": "option",
        "screenshot": "mode", "theme": "verb", "wallpaper": "verb", "addons": "verb", "tools": "verb",
        "channel": "option"}


class OneCommandLine(unittest.TestCase):
    """the programs answer a command line the same way: help words, an unknown word, extra words"""

    def run_cmd(self, name, *args):
        prog = os.path.join(SF, "usr", "libexec", "quarkos", "cmd", name)
        return subprocess.run([prog, *args], capture_output=True, text=True, env=env(QUARKOS_UI_COLOR="0"), cwd=tempfile.gettempdir())

    def test_the_three_help_words_print_the_help_and_succeed(self):
        for name, cmd in PROGRAMS.items():
            for word in ("-h", "--help", "help"):
                r = self.run_cmd(name, word)
                self.assertEqual(r.returncode, 0, f"{name} {word}: {r.stderr}")
                self.assertTrue(r.stdout.startswith(cmd), f"{name} {word}: {r.stdout[:80]!r}")
                self.assertIn("usage", r.stdout, f"{name} {word}")

    def test_an_unknown_word_is_status_2_naming_the_command_and_its_help(self):
        for name, kind in KIND.items():
            cmd = PROGRAMS[name]
            word = "--nosuch" if kind == "option" else "nosuch"
            r = self.run_cmd(name, word)
            self.assertEqual(r.returncode, 2, f"{name}: {r.stdout}{r.stderr}")
            self.assertIn(f"{cmd} has no {kind} '{word}'", r.stderr, name)
            self.assertIn(f"fix   {cmd} --help", r.stderr, name)

    def test_extra_words_after_a_verb_that_takes_none_are_refused(self):
        for name, verbs in (("dns", ("status", "current", "strict")), ("home", ("status", "apply")),
                            ("disk", ("status", "remove")), ("etc", ("status", "scan", "accept"))):
            for verb in verbs:
                r = self.run_cmd(name, verb, "extra")
                self.assertEqual(r.returncode, 2, f"{name} {verb}: {r.stdout}{r.stderr}")
                self.assertIn(f"{PROGRAMS[name]} {verb} takes nothing more, found 'extra'", r.stderr)
                self.assertIn(f"fix   {PROGRAMS[name]} --help", r.stderr)

    def test_the_front_door_says_the_same_about_an_area_and_a_verb(self):
        for args, said in ((("nosuch",), "quarkos has no area 'nosuch'"), (("check", "nosuch"), "quarkos check has no verb 'nosuch'"),
                           (("update", "nosuch"), "quarkos update has no verb 'nosuch'"), (("system", "nosuch"), "quarkos system has no verb 'nosuch'")):
            r = subprocess.run([QUARKOS, *args], capture_output=True, text=True, env=env(QUARKOS_UI_COLOR="0"))
            self.assertEqual(r.returncode, 2, args)
            self.assertIn(said, r.stderr)

    def test_the_two_libraries_print_the_same_bytes_for_an_unknown_word(self):
        a = sh("ui_unknown 'quarkos x' verb nope", QUARKOS_UI_COLOR="0")
        b = py("ui.unknown('quarkos x', 'verb', 'nope')", QUARKOS_UI_COLOR="0")
        self.assertEqual((a.returncode, b.returncode), (2, 2))
        self.assertEqual(a.stderr, b.stderr)
        self.assertEqual(a.stderr, "\u2717 quarkos x has no verb 'nope'\n  fix   quarkos x --help\n")


class DesktopPrograms(unittest.TestCase):
    """the programs behind quarkos lock, screenshot, view and workspace use the same look"""

    def run_cmd(self, name, *args):
        prog = os.path.join(SF, "usr", "libexec", "quarkos", "cmd", name)
        return subprocess.run(["bash", prog, *args], capture_output=True, text=True, env=env(QUARKOS_UI_COLOR="0"))

    def test_each_has_a_help_in_the_shared_look(self):
        for name in ("lock", "screenshot", "view", "workspace"):
            r = self.run_cmd(name, "--help")
            self.assertEqual(r.returncode, 0, name)
            self.assertTrue(r.stdout.startswith(f"quarkos {name}"), r.stdout)
            self.assertIn("usage  quarkos " + name, r.stdout)
            for line in r.stdout.splitlines():
                self.assertLessEqual(len(line), 78, line)

    def test_a_mode_it_does_not_know_is_a_usage_error_with_its_fix(self):
        r = self.run_cmd("screenshot", "nosuch")
        self.assertEqual(r.returncode, 2)
        self.assertIn("quarkos screenshot has no mode 'nosuch'", r.stderr)
        self.assertIn("fix   quarkos screenshot --help", r.stderr)

    def test_the_helper_programs_are_not_in_the_path(self):
        self.assertEqual(sorted(os.listdir(os.path.join(SF, "usr", "bin"))), ["quarkos", "trash-it"])


if __name__ == "__main__":
    unittest.main()
