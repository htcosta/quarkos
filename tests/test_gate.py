"""tests of ci/gate.py: the verdict on a whole run. The cases that matter are the ones a skipped
required check would let through: a job that did not run when it had to"""
import json
import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ci"))
import gate  # noqa: E402

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ci", "gate.py")
BRANCH, TAG = "refs/heads/main", "refs/tags/20261222.1"


def all_ok(event, ref, image):
    """every job that had to succeed, succeeded; the others were skipped"""
    need = gate.required(event, ref, image)
    return {j: ("success" if j in need else "skipped") for j in gate.KNOWN}


def verdict(results, event="push", ref=BRANCH, image="true"):
    return gate.judge(results, event, ref, image)[0]


class Required(unittest.TestCase):
    def test_a_pull_request_with_an_image_builds_it_and_runs_nothing_on_it(self):
        need = gate.required("pull_request", "refs/pull/1/merge", "true")
        self.assertIn("build", need)
        self.assertIn("test-scripts", need)
        for job in gate.ON_THE_IMAGE + (gate.SOAK,):
            self.assertNotIn(job, need)

    def test_a_push_to_main_runs_the_image_tests_but_not_the_soak(self):
        need = gate.required("push", BRANCH, "true")
        for job in gate.ON_THE_IMAGE:
            self.assertIn(job, need)
        self.assertNotIn(gate.SOAK, need)

    def test_the_soak_is_needed_on_a_tag_the_weekly_run_and_a_manual_run(self):
        for event, ref in (("push", TAG), ("schedule", BRANCH), ("workflow_dispatch", BRANCH)):
            self.assertIn(gate.SOAK, gate.required(event, ref, "true"), event)

    def test_a_documentation_change_needs_only_the_cheap_checks(self):
        for event in ("pull_request", "push"):
            self.assertEqual(sorted(gate.required(event, BRANCH, "false")), sorted(gate.ALWAYS))

    def test_anything_but_false_means_the_image_is_needed(self):
        for image in ("true", "", "maybe"):
            self.assertIn("build", gate.required("push", BRANCH, image))


class Verdict(unittest.TestCase):
    def test_a_run_where_everything_that_had_to_succeed_did(self):
        for event, ref in (("pull_request", "refs/pull/1/merge"), ("push", BRANCH), ("push", TAG), ("schedule", BRANCH)):
            self.assertTrue(verdict(all_ok(event, ref, "true"), event, ref), event)

    def test_a_documentation_change_is_open_with_everything_else_skipped(self):
        self.assertTrue(verdict(all_ok("pull_request", "refs/pull/1/merge", "false"), "pull_request", "refs/pull/1/merge", "false"))

    def test_a_required_job_that_failed_shuts_it(self):
        for job in gate.required("push", BRANCH, "true"):
            results = all_ok("push", BRANCH, "true")
            results[job] = "failure"
            self.assertFalse(verdict(results), job)

    def test_a_required_job_that_was_skipped_shuts_it(self):
        # the case this gate is for: the build skipped because deps failed
        for job in gate.required("push", BRANCH, "true"):
            results = all_ok("push", BRANCH, "true")
            results[job] = "skipped"
            self.assertFalse(verdict(results), job)

    def test_a_cancelled_job_and_a_missing_one_shut_it(self):
        for got in ("cancelled", "missing"):
            results = all_ok("push", BRANCH, "true")
            results["scan"] = got
            self.assertFalse(verdict(results), got)
        results = all_ok("push", BRANCH, "true")
        del results["vmtest"]
        self.assertFalse(verdict(results))

    def test_the_documentation_change_that_was_wrongly_judged_to_need_no_image_is_not_the_gates_to_catch(self):
        # the changes job is trusted on what it says; the gate holds the jobs to what it said
        results = all_ok("push", BRANCH, "false")
        results["build"] = "skipped"
        self.assertTrue(verdict(results, image="false"))

    def test_a_job_that_was_not_needed_but_failed_still_shuts_it(self):
        results = all_ok("pull_request", "refs/pull/1/merge", "true")
        results["scan"] = "failure"
        self.assertFalse(verdict(results, "pull_request", "refs/pull/1/merge"))

    def test_the_soak_skipped_on_a_push_to_main_is_fine(self):
        self.assertEqual(all_ok("push", BRANCH, "true")["vmsoak"], "skipped")
        self.assertTrue(verdict(all_ok("push", BRANCH, "true")))


class Program(unittest.TestCase):
    def run_gate(self, needs, *args):
        return subprocess.run([sys.executable, "-I", SCRIPT, *args], input=json.dumps(needs), capture_output=True, text=True)

    def test_it_reads_the_needs_context_and_exits_with_the_verdict(self):
        needs = {j: {"result": r, "outputs": {}} for j, r in all_ok("push", BRANCH, "true").items()}
        good = self.run_gate(needs, "push", BRANCH, "true")
        self.assertEqual(good.returncode, 0, good.stdout)
        self.assertIn("the gate is open", good.stdout)
        needs["build"]["result"] = "skipped"
        bad = self.run_gate(needs, "push", BRANCH, "true")
        self.assertEqual(bad.returncode, 1)
        self.assertIn("FAIL build: skipped", bad.stdout)
        self.assertIn("the gate is shut", bad.stdout)


if __name__ == "__main__":
    unittest.main()
