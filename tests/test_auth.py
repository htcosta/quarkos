#!/usr/bin/python3
"""Tests of quarkos_auth.answer_prompt, the one decision the login screen and the lock screen share:
a password prompt is answered with the password, a security key PIN prompt is told apart and answered
only with the PIN, a PIN is never sent empty, and an empty or skipped PIN falls through to the
password; also when a screen asks for the PIN from the start. Run: python3 tests/test_auth.py (also run by the test-scripts stage)."""
import os
import sys
import tempfile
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

    def test_a_login_by_pin_alone_has_no_answer_for_a_password_prompt(self):
        self.assertEqual(qa.answer_prompt(True, "Password: ", None, "1234"), ("no_password", None))
        self.assertEqual(qa.answer_prompt(True, "Please enter the PIN: ", None, "1234"), ("send", "1234"))


class KeyDetectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, name, text):
        path = os.path.join(self.tmp.name, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as out:
            out.write(text)
        return path

    def plugged(self):
        return qa.key_plugged(os.path.join(self.tmp.name, "hidraw"), os.path.join(self.tmp.name, "udev"))

    def test_a_security_token_is_a_plugged_key(self):
        self.write("hidraw/hidraw0/dev", "241:0\n")
        self.write("udev/c241:0", "E:ID_INPUT=1\n")
        self.assertFalse(self.plugged())  # a mouse or a keyboard is not a key
        self.write("hidraw/hidraw1/dev", "241:1\n")
        self.write("udev/c241:1", "E:ID_FIDO_TOKEN=1\nE:ID_SECURITY_TOKEN=1\n")
        self.assertTrue(self.plugged())

    def test_no_devices_or_no_udev_data_is_no_key(self):
        self.assertFalse(self.plugged())
        self.write("hidraw/hidraw0/dev", "241:0\n")
        self.assertFalse(self.plugged())

    def test_only_a_user_with_a_key_in_the_list_is_enrolled(self):
        keys = self.write("u2f_mappings", "ana:abc,def,es256,+presence\nbob:\n")
        self.assertTrue(qa.key_enrolled("ana", keys))
        for user in ("an", "bob", "eve", ""):
            self.assertFalse(qa.key_enrolled(user, keys), user)
        self.assertFalse(qa.key_enrolled("ana", os.path.join(self.tmp.name, "nothing")))

    def test_the_sole_enrolled_user_is_the_only_name_with_a_key(self):
        one = self.write("one", "ana:abc,def,es256,+presence\nana:ghi,jkl,es256,+presence\nbob:\n# eve:x,y\n")
        self.assertEqual(qa.sole_enrolled_user(one), "ana")

    def test_no_sole_user_when_there_are_none_or_several_or_no_list(self):
        none = self.write("none", "bob:\n\n")
        several = self.write("several", "ana:abc,def,es256\nbob:ghi,jkl,es256\n")
        for path in (none, several, os.path.join(self.tmp.name, "nothing")):
            self.assertIsNone(qa.sole_enrolled_user(path), path)

    def test_the_hint_names_only_the_enter_key(self):
        self.assertEqual(qa.PIN_HINT, "Press Enter when you are done.")
        self.assertTrue(qa.PIN_AFTER_PASSWORD.startswith(qa.PIN_HINT))
        self.assertNotIn("touch", qa.PIN_HINT.lower())


class KeyCodeTests(unittest.TestCase):
    CODE = "cccccbhinklnjhvtluevrbfdbnrgkcgfdcrrbtnedrtt"

    def test_a_code_typed_by_a_touch_is_told_apart(self):
        self.assertEqual(len(self.CODE), 44)
        for text in (self.CODE, "12" + self.CODE, self.CODE.upper(), self.CODE[:32]):
            self.assertTrue(qa.is_key_code(text), text)

    def test_a_pin_is_not_taken_for_a_code(self):
        # the control: a PIN of those letters, of any length a person would type, is still a PIN
        for text in ("123456", "correct horse battery", "cccc", self.CODE[:31], self.CODE + "1", ""):
            self.assertFalse(qa.is_key_code(text), text)


class KeyFieldTests(unittest.TestCase):
    def test_a_ready_key_asks_for_the_pin_and_its_removal_for_the_password(self):
        field = qa.KeyField()
        self.assertTrue(field.update(True, False))
        self.assertEqual(field.mode, qa.PIN)
        self.assertTrue(field.update(False, True))
        self.assertEqual(field.mode, qa.PASSWORD)

    def test_a_key_plugged_in_while_a_password_is_typed_changes_nothing(self):
        field = qa.KeyField()
        self.assertFalse(field.update(True, True))
        # nor later, when the field is empty again: only the button or Esc does
        self.assertFalse(field.update(True, False))
        self.assertEqual(field.mode, qa.PASSWORD)
        self.assertTrue(field.switch())
        self.assertEqual(field.mode, qa.PIN)

    def test_the_choice_of_the_password_stays(self):
        field = qa.KeyField()
        field.update(True, False)
        field.switch()
        self.assertFalse(field.update(True, False))
        self.assertEqual(field.mode, qa.PASSWORD)

    def test_without_a_key_there_is_nothing_to_switch_to(self):
        field = qa.KeyField()
        self.assertFalse(field.switch())
        self.assertEqual(field.mode, qa.PASSWORD)


if __name__ == "__main__":
    unittest.main()
