"""tests of quarkos update channel (system_files/usr/libexec/quarkos/cmd/channel and its place in the dispatcher):
what it shows, what it checks before it asks bootc to switch, what it says about going back to stable, and that
nothing is changed unless the user agrees. bootc and skopeo are fakes that record their calls; the policy and
the key files are those of the image."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
SF = os.path.join(ROOT, "system_files")
PROGRAM = os.path.join(SF, "usr", "libexec", "quarkos", "cmd", "channel")
DISPATCHER = os.path.join(SF, "usr", "bin", "quarkos")
REPO = "ghcr.io/htcosta/quarkos"

BOOTC = """#!/bin/sh
echo "bootc $*" >> "$CALLS"
case "$1" in
  status) [ -z "$FAKE_NO_STATUS" ] || exit 1; cat "$STATUS_JSON" ;;
  switch) exit "${FAKE_SWITCH_RC:-0}" ;;
esac
"""
SKOPEO = """#!/bin/sh
for a; do last=$a; done
case "$last" in
  *:stable) echo "$FAKE_STABLE_VERSION" ;;
  *:testing) echo "$FAKE_TESTING_VERSION" ;;
esac
[ -z "$FAKE_NO_REGISTRY" ] || exit 1
"""


class Channel(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)
        for name, text in (("bootc", BOOTC), ("skopeo", SKOPEO)):
            path = os.path.join(self.bin, name)
            with open(path, "w") as fh:
                fh.write(text)
            os.chmod(path, 0o755)
        # the key files of the image, where the policy names them
        self.root = os.path.join(self.tmp, "root")
        os.makedirs(os.path.join(self.root, "etc/pki"))
        shutil.copytree(os.path.join(SF, "etc/pki/containers"), os.path.join(self.root, "etc/pki/containers"))
        self.policy = os.path.join(SF, "etc/containers/policy.json")
        self.calls = os.path.join(self.tmp, "calls")
        self.status = os.path.join(self.tmp, "status.json")
        self.summary = os.path.join(self.tmp, "os-status")
        # the running system: its os-release and its boot time (2026-12-23T00:00:00Z)
        self.os_release = os.path.join(self.tmp, "os-release")
        with open(self.os_release, "w") as fh:
            fh.write('PRETTY_NAME="quarkos"\nIMAGE_VERSION=20261230.0\n')
        self.proc_stat = os.path.join(self.tmp, "stat")
        with open(self.proc_stat, "w") as fh:
            fh.write("cpu 0\nbtime 1797984000\n")

    def follow(self, ref, version="20261218.0", staged=None):
        s = {"spec": {"image": {"image": ref}},
             "status": {"booted": {"image": {"image": {"image": ref}, "version": version}},
                        "staged": {"image": {"image": {"image": ref}, "version": staged}} if staged else None}}
        with open(self.status, "w") as fh:
            json.dump(s, fh)

    def run_program(self, *args, stable_version="", testing_version="", **fake):
        env = dict(os.environ, PATH=self.bin + ":" + os.environ["PATH"], CALLS=self.calls, STATUS_JSON=self.status,
                   QUARKOS_SHARE=os.path.join(SF, "usr/share/quarkos"), QUARKOS_ROOT=self.root, QUARKOS_POLICY=self.policy,
                   QUARKOS_OS_STATUS=self.summary, QUARKOS_OS_RELEASE=self.os_release, QUARKOS_PROC_STAT=self.proc_stat,
                   QUARKOS_BOOTC=os.path.join(self.bin, "bootc"),
                   QUARKOS_SKOPEO=os.path.join(self.bin, "skopeo"), QUARKOS_CHANNEL_TEST="1", NO_COLOR="1", QUARKOS_UI_COLOR="0",
                   FAKE_STABLE_VERSION=stable_version, FAKE_TESTING_VERSION=testing_version)
        for k, v in fake.items():
            env["FAKE_" + k.upper()] = v
        p = subprocess.run([sys.executable, "-I", PROGRAM, *args], env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        calls = []
        if os.path.exists(self.calls):
            with open(self.calls) as fh:
                calls = fh.read().splitlines()
        return p.returncode, p.stdout + p.stderr, calls

    def switches(self, calls):
        return [c for c in calls if c.startswith("bootc switch")]

    # what it shows
    def test_it_shows_the_channel_the_version_and_the_other_one_to_follow(self):
        self.follow(f"{REPO}:stable")
        rc, out, calls = self.run_program()
        self.assertEqual(rc, 0, out)
        self.assertIn("stable", out)
        self.assertIn(f"{REPO}:stable", out)
        self.assertIn("20261218.0", out)
        self.assertIn("quarkos update channel testing", out)
        self.assertEqual(self.switches(calls), [])

    def test_a_machine_on_testing_is_offered_stable_and_a_staged_image_is_said(self):
        self.follow(f"{REPO}:testing", staged="20261229.0")
        rc, out, _ = self.run_program()
        self.assertIn("testing", out)
        self.assertIn("20261229.0: restart to use it", out)
        self.assertIn("quarkos update channel stable", out)

    def test_a_fixed_version_is_not_a_channel(self):
        self.follow(f"{REPO}:20261218.0")
        rc, out, _ = self.run_program()
        self.assertEqual(rc, 0, out)
        self.assertIn("none: it follows 20261218.0", out)

    def test_without_bootc_the_summary_of_the_daily_check_is_read(self):
        with open(self.summary, "w") as fh:
            fh.write(f"checked=2026-12-23T04:00:00Z\nimage={REPO}:testing\nversion=20261229.0\nstaged_version=20261230.1\n")
        rc, out, _ = self.run_program(no_status="1")
        self.assertEqual(rc, 0, out)
        self.assertIn("testing", out)
        # the version is the one of the running system, not the one the check saw
        self.assertIn("20261230.0", out)
        self.assertNotIn("20261229.0", out)
        self.assertIn("20261230.1: restart to use it", out)

    def test_what_a_check_before_this_boot_saw_as_staged_is_not_said(self):
        with open(self.summary, "w") as fh:
            fh.write(f"checked=2026-12-22T04:00:00Z\nimage={REPO}:testing\nversion=20261229.0\nstaged_version=20261230.0\n")
        rc, out, _ = self.run_program(no_status="1")
        self.assertEqual(rc, 0, out)
        self.assertIn("20261230.0", out)
        self.assertNotIn("restart to use it", out)

    def test_nothing_known_is_said_and_is_not_a_failure(self):
        rc, out, _ = self.run_program(no_status="1")
        self.assertEqual(rc, 0, out)
        self.assertIn("not known yet", out)

    # what it checks before it asks bootc
    def test_switching_to_testing_asks_bootc_to_switch_to_the_tag_of_the_same_repository(self):
        self.follow(f"{REPO}:stable")
        rc, out, calls = self.run_program("testing", "--yes")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.switches(calls), [f"bootc switch {REPO}:testing"])
        self.assertIn("following", out)
        self.assertIn("run0 systemctl reboot", out)

    def test_apply_is_passed_to_bootc_and_no_reboot_is_suggested(self):
        self.follow(f"{REPO}:stable")
        rc, out, calls = self.run_program("testing", "--yes", "--apply")
        self.assertEqual(self.switches(calls), [f"bootc switch --apply {REPO}:testing"])
        self.assertNotIn("systemctl reboot", out)

    def test_a_machine_that_already_follows_the_channel_is_left_alone(self):
        self.follow(f"{REPO}:testing")
        rc, out, calls = self.run_program("testing", "--yes")
        self.assertEqual(rc, 0, out)
        self.assertIn("already follows", out)
        self.assertEqual(self.switches(calls), [])

    def test_an_image_whose_policy_has_no_testing_rule_is_told_to_update_first(self):
        self.follow(f"{REPO}:stable")
        with open(self.policy) as fh:
            policy = json.load(fh)
        del policy["transports"]["docker"][f"{REPO}:testing"]
        self.policy = os.path.join(self.tmp, "old-policy.json")
        with open(self.policy, "w") as fh:
            json.dump(policy, fh)
        rc, out, calls = self.run_program("testing", "--yes")
        self.assertEqual(rc, 1)
        self.assertIn("does not carry the testing key yet", out)
        self.assertIn("run0 bootc upgrade --apply", out)
        self.assertEqual(self.switches(calls), [])

    def test_a_key_file_that_the_policy_names_but_the_image_lacks_is_refused(self):
        self.follow(f"{REPO}:stable")
        os.remove(os.path.join(self.root, "etc/pki/containers/quarkos-cosign-testing.pub"))
        rc, out, calls = self.run_program("testing", "--yes")
        self.assertEqual(rc, 1)
        self.assertIn("quarkos-cosign-testing.pub", out)
        self.assertEqual(self.switches(calls), [])

    def test_a_machine_that_does_not_follow_a_registry_image_has_no_channel_to_change(self):
        self.follow("containers-storage:localhost/quarkos")
        rc, out, calls = self.run_program("testing", "--yes")
        self.assertEqual(rc, 1)
        self.assertIn("not an image of a registry", out)
        self.assertEqual(self.switches(calls), [])

    # what it says, and what it asks
    def test_going_back_to_stable_says_when_it_is_a_step_back_with_both_versions(self):
        self.follow(f"{REPO}:testing", version="20261229.0")
        rc, out, calls = self.run_program("stable", "--yes", stable_version="20261218.0")
        self.assertEqual(rc, 0, out)
        self.assertIn("this is a step back", out)
        self.assertIn("you run 20261229.0, stable has 20261218.0", out)
        self.assertEqual(self.switches(calls), [f"bootc switch {REPO}:stable"])

    def test_going_back_to_stable_when_it_has_caught_up_is_not_called_a_step_back(self):
        self.follow(f"{REPO}:testing", version="20261218.0")
        rc, out, _ = self.run_program("stable", "--yes", stable_version="20261229.0")
        self.assertNotIn("step back", out)
        self.assertIn("testing may be ahead of stable", out)

    def test_going_back_without_a_registry_still_warns_and_still_works(self):
        self.follow(f"{REPO}:testing", version="20261229.0")
        rc, out, calls = self.run_program("stable", "--yes", no_registry="1")
        self.assertEqual(rc, 0, out)
        self.assertIn("it can be an older image", out)
        self.assertEqual(len(self.switches(calls)), 1)

    def test_without_yes_and_without_a_terminal_nothing_is_changed(self):
        self.follow(f"{REPO}:stable")
        rc, out, calls = self.run_program("testing")
        self.assertEqual(rc, 1)
        self.assertIn("not changed", out)
        self.assertIn("use --yes", out)
        self.assertEqual(self.switches(calls), [])

    def test_a_failed_switch_says_the_machine_still_follows_what_it_followed(self):
        self.follow(f"{REPO}:stable")
        rc, out, calls = self.run_program("testing", "--yes", switch_rc="1")
        self.assertEqual(rc, 1)
        self.assertIn(f"the machine still follows {REPO}:stable", out)
        self.assertNotIn("following", out.replace("still follows", ""))

    # the words
    def test_a_name_that_is_not_a_channel_and_an_unknown_option_are_usage_errors(self):
        self.follow(f"{REPO}:stable")
        for args in (("beta",), ("testing", "stable"), ("--nope",)):
            rc, out, calls = self.run_program(*args)
            self.assertEqual(rc, 2, args)
            self.assertEqual(self.switches(calls), [])
        self.assertIn("the channels are stable and testing", self.run_program("beta")[1])

    def test_help_explains_the_channels_and_the_risk(self):
        rc, out, _ = self.run_program("--help")
        self.assertEqual(rc, 0)
        self.assertIn("quarkos update channel testing", out)
        self.assertIn("at your own risk", out)
        self.assertNotIn("QUARKOS_BOOTC", out)

    def test_parse_and_compare(self):
        sys.path.insert(0, os.path.join(SF, "usr/share/quarkos"))
        import importlib.machinery
        import importlib.util
        loader = importlib.machinery.SourceFileLoader("quarkos_channel", PROGRAM)
        spec = importlib.util.spec_from_loader("quarkos_channel", loader)
        mod = importlib.util.module_from_spec(spec)
        loader.exec_module(mod)
        self.assertEqual(mod.parse_ref(f"{REPO}:stable"), (REPO, "stable"))
        self.assertEqual(mod.parse_ref(f"docker://{REPO}:testing"), (REPO, "testing"))
        self.assertEqual(mod.parse_ref(f"{REPO}@sha256:" + "a" * 64), (REPO, None))
        self.assertEqual(mod.parse_ref("localhost:5000/x/y:z"), ("localhost:5000/x/y", "z"))
        self.assertIsNone(mod.parse_ref("containers-storage:localhost/quarkos"))
        self.assertIsNone(mod.parse_ref(""))
        self.assertGreater(mod.version_key("20261229.0"), mod.version_key("20261218.3"))
        self.assertGreater(mod.version_key("20261229.10"), mod.version_key("20261229.9"))
        self.assertIsNone(mod.version_key("dev-abc"))

    # a normal user is asked for the administrator password, and the command starts again as root
    @unittest.skipIf(os.geteuid() == 0, "as root there is nothing to elevate")
    def test_a_switch_as_a_normal_user_starts_itself_again_as_root(self):
        run0 = os.path.join(self.bin, "run0")
        with open(run0, "w") as fh:
            fh.write('#!/bin/sh\necho "run0 $*" >> "$CALLS"\n')
        os.chmod(run0, 0o755)
        env = dict(os.environ, PATH=self.bin + ":" + os.environ["PATH"], CALLS=self.calls, QUARKOS_SHARE=os.path.join(SF, "usr/share/quarkos"),
                   NO_COLOR="1", QUARKOS_UI_COLOR="0")
        env.pop("QUARKOS_CHANNEL_TEST", None)
        subprocess.run([sys.executable, "-I", PROGRAM, "testing", "--yes"], env=env, capture_output=True, text=True)
        with open(self.calls) as fh:
            line = fh.read().strip()
        self.assertRegex(line, r"^run0 --unit=quarkos-run-channel-[0-9a-f]{8} --background= ")
        self.assertTrue(line.endswith("channel testing --yes"), line)

    # the dispatcher
    def dispatch(self, *args):
        cmd_dir = os.path.join(self.tmp, "cmd")
        os.makedirs(cmd_dir, exist_ok=True)
        with open(os.path.join(cmd_dir, "channel"), "w") as fh:
            fh.write('#!/bin/sh\necho "channel got: $*"\n')
        os.chmod(os.path.join(cmd_dir, "channel"), 0o755)
        env = dict(os.environ, QUARKOS_SHARE=os.path.join(SF, "usr/share/quarkos"), QUARKOS_CMD_DIR=cmd_dir, NO_COLOR="1", QUARKOS_UI_COLOR="0")
        p = subprocess.run(["bash", DISPATCHER, *args], env=env, capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr

    def test_the_dispatcher_hands_update_channel_to_the_program_with_its_arguments(self):
        rc, out = self.dispatch("update", "channel", "testing", "--yes")
        self.assertEqual(rc, 0, out)
        self.assertIn("channel got: testing --yes", out)

    def test_the_area_and_the_top_help_list_the_new_verb(self):
        rc, out = self.dispatch("update")
        self.assertEqual(rc, 0, out)
        self.assertIn("channel", out)
        rc, out = self.dispatch("--help")
        self.assertIn("update", out)
        rc, out = self.dispatch("help", "update")
        self.assertIn("channel", out)

    def test_an_unknown_verb_of_the_area_is_refused(self):
        rc, out = self.dispatch("update", "nothing")
        self.assertEqual(rc, 2)
        self.assertIn("quarkos update has no verb 'nothing'", out)


if __name__ == "__main__":
    unittest.main()
