#!/usr/bin/python3
"""Tests of quarkos_auth.answer_prompt, the one decision the login screen and the lock screen share:
a password prompt is answered with the password, a security key PIN prompt is told apart and answered
only with the PIN, a PIN is never sent empty, and an empty or skipped PIN falls through to the
password. Run: python3 tests/test_auth.py (also run by the test-scripts stage)."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
AUTH_DIR = os.path.join(os.path.dirname(HERE), "system_files", "usr", "libexec", "quarkos")
if AUTH_DIR not in sys.path:
    sys.path.insert(0, AUTH_DIR)
import quarkos_auth as qa


class AnswerPromptTests(unittest.TestCase):
    def test_a_password_prompt_is_answered_with_the_password(self):
        self.assertEqual(qa.answer_prompt(True, "Password: ", "pw", None), ("send", "pw"))

    def test_a_pin_prompt_with_no_pin_yet_asks_for_one(self):
        # no PIN collected yet: the screen must ask before anything is sent
        self.assertEqual(qa.answer_prompt(True, "Please enter the PIN: ", "pw", None), ("need_pin", None))

    def test_a_pin_prompt_with_a_pin_sends_the_pin_not_the_password(self):
        self.assertEqual(qa.answer_prompt(True, "Enter PIN:", "pw", "1234"), ("send", "1234"))

    def test_skipping_the_key_sends_nothing(self):
        self.assertEqual(qa.answer_prompt(True, "PIN: ", "pw", qa.SKIP_PIN), ("skip", None))

    def test_an_empty_pin_is_a_skip_never_an_empty_send(self):
        # the control: an empty field must not become ("send", "") which is a wrong PIN for the key
        action, value = qa.answer_prompt(True, "PIN: ", "pw", "")
        self.assertEqual((action, value), ("skip", None))

    def test_info_text_is_acknowledged_and_passed_to_notify(self):
        told = []
        self.assertEqual(qa.answer_prompt(False, "Please touch the device.", "pw", None, told.append), ("ack", None))
        self.assertEqual(told, ["Please touch the device."])

    def test_a_password_prompt_is_never_mistaken_for_a_pin(self):
        self.assertFalse(qa.is_pin_prompt("Password: "))
        self.assertFalse(qa.is_pin_prompt("Current password for pinky: "))
        self.assertTrue(qa.is_pin_prompt("Please enter the PIN: "))


if __name__ == "__main__":
    unittest.main()
