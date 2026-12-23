"""tests of ci/release-report.py: the page before a release is approved. What it decides is the verdict
(the same rules as the gate) and the numbers it shows next to the earlier release's"""
import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "ci", "release-report.py")
spec = importlib.util.spec_from_file_location("release_report", SCRIPT)
rr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rr)


def job(name, conclusion="success", start="2026-12-22T10:00:00Z", end="2026-12-22T10:03:09Z"):
    return {"name": name, "conclusion": conclusion, "status": "completed", "started_at": start, "completed_at": end}


class Pieces(unittest.TestCase):
    def test_a_duration_in_minutes_and_in_hours(self):
        self.assertEqual(rr.duration(job("x")), "3m 09s")
        self.assertEqual(rr.duration(job("x", end="2026-12-22T13:11:00Z")), "3h 11m")
        self.assertEqual(rr.duration({"name": "x"}), "")

    def test_the_jobs_table_lists_the_gates_and_each_case_of_a_matrix(self):
        jobs = [job("build"), job("vminstall (tpm, Secure Boot on)"), job("vminstall (passphrase, Secure Boot off)", "failure"),
                job("pages"), job("release", "skipped"), job("gate")]
        text = rr.gates_table(jobs)
        self.assertIn("| build | success | 3m 09s |", text)
        self.assertIn("| vminstall (tpm, Secure Boot on) | success |", text)
        self.assertIn("| vminstall (passphrase, Secure Boot off) | failure |", text)
        self.assertNotIn("pages", text)
        self.assertNotIn("release", text)

    def test_the_changed_files_are_counted_by_the_part_of_the_repository(self):
        text = rr.areas_of(["system_files/etc/a", "system_files/usr/b", "docs/src/x.md", "ci/y.sh", ".github/workflows/p.yml", "README.md"])
        self.assertEqual(text, "the image's files 2, the pipeline 2, the documentation 1, other 1")

    def test_the_scan_counts_by_severity_and_the_ones_with_a_fix(self):
        rep = {"matches": [{"vulnerability": {"severity": "High", "fix": {"state": "fixed"}}},
                           {"vulnerability": {"severity": "High", "fix": {"state": "not-fixed"}}},
                           {"vulnerability": {"severity": "Low"}}]}
        self.assertEqual(rr.scan_counts(rep), ({"High": 2, "Low": 1}, 1))

    def test_a_number_is_shown_beside_the_earlier_one_and_marked_better_or_worse(self):
        self.assertEqual(rr.delta(12.0, 10.0, " s"), "12 s (was 10, +2.0 worse)")
        self.assertEqual(rr.delta(8.0, 10.0, " s"), "8 s (was 10, -2.0 better)")
        self.assertEqual(rr.delta(10.0, 10.0), "10 (was 10, +0.0)")
        self.assertEqual(rr.delta(10.0, None), "10")
        self.assertEqual(rr.delta(None, 3.0), "not measured")
        self.assertEqual(rr.delta(15.3677, None), "15.4")

    def test_the_severities_always_name_critical_and_high(self):
        self.assertEqual(rr.severities({"High": 17, "Low": 2, "Unknown": 3}), "Critical 0, High 17, Medium 0, Low 2, Unknown 3")

    def test_the_machine_table_reads_the_metrics_and_compares_with_the_earlier_ones(self):
        now = {"boot": {"greeter_visible_s": 17.5, "shell_ready_s": 21.0}, "packages": {"rpm_count": 804}, "disk": {"usr_kb": 3145728},
               "memory": {"idle_used_mb": 600}, "ports": {"listening": 2}, "suid": {"count": 4}, "selinux": {"enforced_denials": 0},
               "units": {"failed_count": 0}, "journal": {"unexpected_errors": []}}
        before = {"boot": {"greeter_visible_s": 15.0}, "packages": {"rpm_count": 800}, "disk": {"usr_kb": 3145728}}
        text = rr.machine_rows(now, before)
        self.assertIn("login screen after (s) | 17.5 (was 15, +2.5 worse)", text)
        self.assertIn("packages | 804 (was 800, +4.0 worse)", text)
        self.assertIn("/usr (MB) | 3072 (was 3072, +0.0)", text)
        self.assertIn("a shell on the console after (s) | 21", text)
        self.assertEqual(rr.machine_rows(now, None).count("was"), 0)

    def test_the_soak_is_summarised_and_what_stopped_it_is_listed(self):
        soak = {"minutes": 180, "wanted_minutes": 180, "samples": 180, "actions": {"key": 40, "launch": 10}, "locks": 3,
                "first": {"mem_avail_kb": 3000 * 1024}, "last": {"mem_avail_kb": 2900 * 1024}, "mem_avail_min_kb": 2800 * 1024,
                "failures": ["a window did not open"], "notes": []}
        text = "\n".join(rr.soak_lines(soak))
        self.assertIn("**180 of 180 minutes**", text)
        self.assertIn("50 actions", text)
        self.assertIn("3000 / 2900 / 2800 MB", text)
        self.assertIn("- a window did not open", text)
        self.assertIn("No soak", rr.soak_lines(None)[0])

    def test_the_recipes_line_says_the_result_and_the_date(self):
        text = rr.recipes_line([{"conclusion": "success", "created_at": "2026-12-19T06:13:00Z", "html_url": "https://x/1"}])
        self.assertIn("success on 2026-12-19", text)
        self.assertIn("No run", rr.recipes_line([]))


class Outcome(unittest.TestCase):
    def test_a_run_that_is_not_a_tag_releases_nothing(self):
        self.assertIn("nothing", rr.outcome("dev-abc", None, True))
        self.assertIn("nothing", rr.outcome("dev-abc", None, False))

    def test_a_tag_with_the_channels_makes_a_candidate_and_never_stable_and_needs_no_approval(self):
        text = rr.outcome("20261229.0", "20261229.0", True)
        self.assertIn("a candidate, with no approval", text)
        self.assertIn("testing key", text)
        self.assertIn("never `stable`", text)

    def test_a_tag_without_the_channels_is_a_release_that_waits_for_the_approval(self):
        text = rr.outcome("20261229.0", "20261229.0", False)
        self.assertIn("after the approval", text)
        self.assertIn("`stable` are set", text)


class Page(unittest.TestCase):
    def collected(self, ok):
        return {"title": "quarkos 20261222.1", "verdict": (ok, ["ok   build: success"] if ok else ["FAIL vmsoak: failure"]),
                "approve": [("version", "`20261222.1`"), ("image", "`sha256:aa`")], "changes": "3 commits", "gates": "| job |",
                "image": "0 findings", "machine": "| what | now |", "machine_notes": ["a note"], "soak": ["fine"], "recipes": "ok",
                "links": ["- run: https://x"]}

    def test_a_ready_page_says_ready_and_a_failed_one_names_the_job(self):
        ready = rr.render(self.collected(True))
        self.assertIn("## READY", ready)
        self.assertNotIn("FAIL", ready)
        shut = rr.render(self.collected(False))
        self.assertIn("## NOT READY", shut)
        self.assertIn("FAIL vmsoak: failure", shut)
        for part in ("What you approve", "Changes since", "The jobs", "The soak", "The recipes", "to read: a note"):
            self.assertIn(part, ready)


class Program(unittest.TestCase):
    def test_the_program_writes_the_page_even_with_no_network_no_artifacts_and_no_tags(self):
        repo = tempfile.mkdtemp()
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "c"], cwd=repo, check=True)
        needs = {j: {"result": "success"} for j in ("changes", "lint", "secrets", "docs")}
        env = {"PATH": os.environ["PATH"], "NEEDS": __import__("json").dumps(needs), "EVENT": "pull_request", "REF": "refs/pull/1/merge",
               "IMAGE": "false", "SHA": "a" * 40, "GITHUB_REPOSITORY": "o/r", "GITHUB_RUN_ID": "1", "GITHUB_TOKEN": "none",
               "HTTPS_PROXY": "http://127.0.0.1:9", "https_proxy": "http://127.0.0.1:9"}
        out = os.path.join(repo, "page.md")
        p = subprocess.run([sys.executable, "-I", SCRIPT, out], cwd=repo, env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(p.returncode, 0, p.stderr)
        with open(out, encoding="utf-8") as fh:
            page = fh.read()
        self.assertIn("## READY", page)
        self.assertIn("not a release", page)
        self.assertIn("the boot test's metrics were not found", page)


if __name__ == "__main__":
    unittest.main()
