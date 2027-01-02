#!/usr/bin/python3
"""The login and lock screen files of the themes: the generator reproduces the committed files, the
hardware key pictures carry the accent colour of each theme and mode, and the stylesheets have what the
two screens need (a flat link for the switch, no label row for the key). Run: python3
tests/test_login_theme.py (also run by the test-scripts stage)."""
import os
import re
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
THEMES = os.path.join(REPO, "system_files", "usr", "share", "quarkos", "themes")
FILES = ("greeter.css", "gtklock.css", "key.svg", "key-touch.svg")
ACCENT = {("iris", "dark"): "#8E9AFF", ("iris", "light"): "#483ED5",
          ("signal", "dark"): "#FB7A39", ("signal", "light"): "#C44405"}


def read(theme, mode, name):
    with open(os.path.join(THEMES, theme, mode, name), encoding="utf-8") as fh:
        return fh.read()


class Generated(unittest.TestCase):
    def test_the_generator_reproduces_the_committed_files(self):
        for theme in ("iris", "signal"):
            with tempfile.TemporaryDirectory() as out:
                env = dict(os.environ, QUARKOS_THEME=theme, QUARKOS_OUT=out)
                subprocess.run([sys.executable, "-I", os.path.join(REPO, "design", "gen-desktop.py")], env=env,
                               check=True, capture_output=True, cwd=REPO)
                for mode in ("dark", "light"):
                    for name in FILES:
                        with open(os.path.join(out, mode, name), encoding="utf-8") as fh:
                            self.assertEqual(fh.read(), read(theme, mode, name), f"{theme} {mode} {name} is out of date")


class Pictures(unittest.TestCase):
    def test_the_key_is_drawn_in_the_accent_colour_of_the_theme_and_mode(self):
        for (theme, mode), accent in ACCENT.items():
            for name in ("key.svg", "key-touch.svg"):
                svg = read(theme, mode, name)
                self.assertIn(f'stroke="{accent}"', svg, f"{theme} {mode} {name}")
                self.assertIn('fill="none"', svg)

    def test_the_touch_key_has_the_thinner_line_because_it_is_drawn_larger(self):
        self.assertIn('stroke-width="1.3"', read("iris", "dark", "key.svg"))
        self.assertIn('stroke-width="0.9"', read("iris", "dark", "key-touch.svg"))


class Stylesheets(unittest.TestCase):
    def sheets(self):
        for theme in ("iris", "signal"):
            for mode in ("dark", "light"):
                for name in ("greeter.css", "gtklock.css"):
                    yield theme, mode, name, read(theme, mode, name)

    def test_the_switch_is_a_flat_link_in_the_accent_colour(self):
        for theme, mode, name, css in self.sheets():
            block = re.search(r"#switch \{(.*?)\}", css, re.DOTALL).group(1)
            self.assertIn(f"color: {ACCENT[(theme, mode)]};", block, f"{theme} {mode} {name}")
            self.assertIn("border: none;", block)
            self.assertIn("background-color: transparent;", block)

    def test_there_is_no_row_for_a_security_key_label(self):
        for theme, mode, name, css in self.sheets():
            self.assertNotIn("key-label", css, f"{theme} {mode} {name}")

    def test_the_help_text_of_the_fields_has_its_colour_and_the_wordmark_a_name(self):
        for theme, mode, name, css in self.sheets():
            self.assertRegex(css, r"@define-color placeholder_text_color #[0-9A-Fa-f]{6};", f"{theme} {mode} {name}")
            self.assertIn("#wordmark {", css)
        for theme in ("iris", "signal"):
            self.assertIn("@define-color placeholder_text_color #8A8D94;", read(theme, "dark", "greeter.css"))

    def test_the_clock_is_44_px_on_both_screens(self):
        self.assertRegex(read("iris", "dark", "greeter.css"), r"#clock \{[^}]*font-size: 44spx;")
        self.assertRegex(read("iris", "dark", "gtklock.css"), r"#clock-label \{[^}]*font-size: 44px;")

    def test_no_stylesheet_has_an_8_digit_colour_which_gtk3_cannot_read(self):
        for theme, mode, name, css in self.sheets():
            self.assertIsNone(re.search(r"#[0-9A-Fa-f]{8}\b", css), f"{theme} {mode} {name}")


if __name__ == "__main__":
    unittest.main()
