#!/usr/bin/python3
"""Tests of permissive-deny.py with a made-up policy store. Run: python3 tests/test_permissive_deny.py"""
import bz2
import contextlib
import importlib.util
import io
import os
import shutil
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(REPO, "system_files", "usr", "share", "quarkos", "selinux", "permissive-deny.py")
spec = importlib.util.spec_from_file_location("permissive_deny", SCRIPT)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class PermissiveDenyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def add(self, name, text, packed=True):
        folder = os.path.join(self.tmp, "modules", "100", name)
        os.makedirs(folder)
        with open(os.path.join(folder, "cil"), "wb") as fh:
            fh.write(bz2.compress(text.encode()) if packed else text.encode())

    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = m.main(list(argv))
        return rc, out.getvalue(), err.getvalue()

    def test_every_permissive_domain_gets_a_rule(self):
        self.add("virt", "(type a_t)\\n(typepermissive a_t)\\n")
        self.add("boot", "(typepermissive b_t)", packed=False)
        rc, out, _ = self.run_main(self.tmp)
        self.assertEqual(rc, 0)
        self.assertIn("(deny quarkos_not_init a_t (process (transition dyntransition)))", out)
        self.assertIn("(deny quarkos_not_init b_t (process (transition dyntransition)))", out)
        self.assertIn("(not (init_t))", out)

    def test_check_names_a_domain_that_the_module_misses(self):
        self.add("virt", "(typepermissive a_t)")
        cil = os.path.join(self.tmp, "x.cil")
        with open(cil, "w") as fh:
            fh.write(self.run_main(self.tmp)[1])
        self.assertEqual(self.run_main(self.tmp, "--check", cil)[0], 0)
        self.add("new", "(typepermissive new_t)")
        rc, _, err = self.run_main(self.tmp, "--check", cil)
        self.assertEqual(rc, 1)
        self.assertIn("new_t", err)

    def test_a_store_without_modules_is_an_error_not_an_empty_module(self):
        with self.assertRaises(SystemExit):
            m.permissive(self.tmp)


if __name__ == "__main__":
    unittest.main()
