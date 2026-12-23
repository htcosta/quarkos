#!/usr/bin/env python3
"""ci/vm: the parts of the virtual machine test that need no machine: screenshots as numbers, the shell on the
serial console (against a fake one), the parsing of what the guest prints, and the report.
Run: python3 tests/test_vm_lib.py"""
import os
import re
import struct
import subprocess
import sys
import unittest
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ci", "vm"))
import report  # noqa: E402
import vmlib  # noqa: E402


def ppm(w, h, rgb):
    return b"P6\n%d %d\n255\n" % (w, h) + bytes(rgb) * (w * h)


class Frames(unittest.TestCase):
    def test_png_is_a_valid_image_of_the_same_size(self):
        png = vmlib.ppm_to_png(ppm(5, 3, (10, 20, 30)))
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
        w, h = struct.unpack(">II", png[16:24])
        self.assertEqual((w, h), (5, 3))
        idat = png[png.index(b"IDAT") + 4:png.index(b"IEND") - 8]
        raw = zlib.decompress(idat)
        self.assertEqual(len(raw), 3 * (1 + 5 * 3))
        self.assertEqual(raw[:4], b"\x00\x0a\x14\x1e")

    def test_png_chunks_have_correct_checksums(self):
        png = vmlib.ppm_to_png(ppm(2, 2, (1, 2, 3)))
        i = 8
        while i < len(png):
            n = struct.unpack(">I", png[i:i + 4])[0]
            tag, body = png[i + 4:i + 8], png[i + 8:i + 8 + n]
            self.assertEqual(struct.unpack(">I", png[i + 8 + n:i + 12 + n])[0], zlib.crc32(tag + body) & 0xFFFFFFFF)
            i += 12 + n

    def test_a_ppm_with_a_comment_and_a_bad_one(self):
        self.assertEqual(vmlib.read_ppm(b"P6\n# made by qemu\n2 1\n255\n" + bytes(6))[:2], (2, 1))
        with self.assertRaises(ValueError):
            vmlib.read_ppm(b"P5\n1 1\n255\n\x00")
        with self.assertRaises(ValueError):
            vmlib.read_ppm(b"P6\n4 4\n255\n" + bytes(10))

    def test_the_same_screen_is_distance_zero_and_black_against_white_is_one(self):
        black, white = vmlib.frame_signature(ppm(64, 36, (0, 0, 0))), vmlib.frame_signature(ppm(64, 36, (255, 255, 255)))
        self.assertEqual(vmlib.frame_distance(black, black), 0.0)
        self.assertEqual(vmlib.frame_distance(black, white), 1.0)
        self.assertEqual(vmlib.frame_distance(black, black[:5]), 1.0)

    def test_the_login_screen_time_is_when_the_screen_stopped_changing(self):
        a, b, c = [0] * 10, [255] * 10, [100] * 10
        frames = [(1, a), (2, b), (3, c), (4, c), (5, c)]
        self.assertEqual(vmlib.first_stable_match(frames, c), 3)
        # it looked like the final screen once, then something else: the later stretch counts
        frames = [(1, c), (2, a), (3, c), (4, c)]
        self.assertEqual(vmlib.first_stable_match(frames, c), 3)
        self.assertIsNone(vmlib.first_stable_match([(1, a), (2, b)], c))
        self.assertIsNone(vmlib.first_stable_match([(1, c), (2, a)], c))

    def test_small_differences_still_count_as_the_same_screen(self):
        ref = [100] * 100
        near = [100] * 97 + [255, 255, 255]
        self.assertLess(vmlib.frame_distance(ref, near), 0.03)
        self.assertEqual(vmlib.first_stable_match([(1, near)], ref), 1)


class Parsing(unittest.TestCase):
    def test_times(self):
        self.assertAlmostEqual(vmlib.to_seconds("1min 3.5s"), 63.5)
        self.assertAlmostEqual(vmlib.to_seconds("567ms"), 0.567)
        self.assertAlmostEqual(vmlib.to_seconds("2.1s"), 2.1)

    def test_systemd_analyze_time(self):
        got = vmlib.parse_analyze_time("Startup finished in 1.250s (kernel) + 3.100s (initrd) + 1min 9.900s (userspace) = 1min 14.250s\ngraphical.target reached after 1min")
        self.assertAlmostEqual(got["kernel"], 1.25)
        self.assertAlmostEqual(got["initrd"], 3.1)
        self.assertAlmostEqual(got["userspace"], 69.9)
        self.assertAlmostEqual(got["total"], 74.25)
        self.assertEqual(vmlib.parse_analyze_time("nothing"), {})

    def test_sections_are_split_by_their_headings(self):
        got = vmlib.parse_sections("noise\n\n### kernel\n6.1\nroot=x\n\n### memory\nMem: 1\n### empty\n")
        self.assertEqual(got, {"kernel": "6.1\nroot=x", "memory": "Mem: 1", "empty": ""})

    def test_audit_totals_with_and_without_colours(self):
        coloured = "\x1b[32m412 OK\x1b[0m, \x1b[31m0 FAIL\x1b[0m, \x1b[33m3 SKIP\x1b[0m"
        self.assertEqual(vmlib.audit_totals(coloured), {"ok": 412, "fail": 0, "skip": 3})
        self.assertIsNone(vmlib.audit_totals("no totals here"))
        self.assertEqual(vmlib.audit_totals("\n412 OK, 2 FAIL, 3 SKIP\n"), {"ok": 412, "fail": 2, "skip": 3})

    def test_ansi_and_carriage_returns_are_removed(self):
        self.assertEqual(vmlib.strip_ansi("\x1b[1;32mok\x1b[0m\r\n"), "ok\n")

    def test_the_osc_sequences_of_systemds_shell_integration_are_removed(self):
        noisy = "\x1b]3008;end=98ec;exit=success\x1b\\\x1b]3008;start=2ed2;type=shell;machineid=8a95\x1b\\running\x1b]0;title\x07\n"
        self.assertEqual(vmlib.strip_ansi(noisy), "running\n")


class FakeSerial:
    """a console with a shell on it that answers the commands of Guest: it echoes nothing and prints what it is told"""

    def __init__(self, answers):
        self.answers, self.buf, self.alive = answers, "", True

    def mark(self):
        return len(self.buf)

    def text(self, start=0):
        return vmlib.strip_ansi(self.buf[start:])

    def write(self, text):
        for line in text.split("\n"):
            m = re.match(r"echo @@END_(E\d+)_\$\?@@", line)
            if m:
                self.buf += f"@@END_{m.group(1)}_{self.rc}@@\n"
            elif line == "echo @@$((1000+7))@@":
                self.buf += "@@1007@@\n"
            elif line:
                out, self.rc = self.answers(line)
                self.buf += out

    def wait(self, pattern, timeout, start=0):
        m = re.search(pattern, self.text(start))
        if not m:
            raise TimeoutError(pattern)
        return m


class Shell(unittest.TestCase):
    def test_wait_up_waits_for_the_marker_and_types_nothing(self):
        serial = FakeSerial(lambda c: ("", 0))
        serial.buf = "firmware noise\n@@VMTEST-UP@@\n"
        sent = []
        serial.write = sent.append
        vmlib.Guest(serial).wait_up(5)
        self.assertEqual(sent, [])
        with self.assertRaises(TimeoutError):
            vmlib.Guest(FakeSerial(lambda c: ("", 0))).wait_up(0)

    def test_wait_ready_needs_the_computed_answer(self):
        g = vmlib.Guest(FakeSerial(lambda c: ("", 0)))
        self.assertGreater(g.wait_ready(5), 0)

    def test_run_returns_the_output_and_the_exit_status(self):
        g = vmlib.Guest(FakeSerial(lambda c: ("hello\nworld\n", 3) if c == "ls" else ("", 0)))
        self.assertEqual(g.run("ls"), (3, "hello\nworld"))
        self.assertEqual(g.run("true"), (0, ""))

    def test_each_command_has_its_own_marker(self):
        g = vmlib.Guest(FakeSerial(lambda c: (f"[{c}]\n", 0)))
        self.assertEqual(g.run("a")[1], "[a]")
        self.assertEqual(g.run("b")[1], "[b]")

    def test_put_sends_the_file_in_short_lines_and_decodes_it(self):
        seen = []
        g = vmlib.Guest(FakeSerial(lambda c: (seen.append(c) or "", 0)))
        g.put("/tmp/x", bytes(range(256)) * 20)
        self.assertTrue(all(len(c) < 700 for c in seen))
        import base64
        joined = "".join(re.search(r"'([^']*)' >>", c).group(1) for c in seen if ">>" in c)
        self.assertEqual(base64.b64decode(joined), bytes(range(256)) * 20)


SECTIONS = {
    "units-not-clean": "dev-disk-by\\x2ddesignator-esp.device loaded activating tentative /dev/disk/by-designator/esp",
    "kernel": "6.19.2-300.fc45.x86_64\nBOOT_IMAGE=x rhgb quiet",
    "secureboot": " 6 0 0 0 1\nnone [integrity] confidentiality",
    "selinux": "Enforcing\n0",
    "greeter": "ActiveState=active\nSubState=running\nActiveEnterTimestampMonotonic=8500000",
    "analyze-time": "Startup finished in 1.5s (kernel) + 2.5s (initrd) + 9s (userspace) = 13s",
    "units": "enabled-unit-files: 120\nrunning-services: 31",
    "packages": "rpm-count: 804",
    "memory": "              total        used        free      shared  buff/cache   available\nMem:           3900         610        2900          10         500        3200\nSwap: 0 0 0",
    "cpu": "0.10 0.05 0.01 1/200 999\nprocesses: 95\nopen-files: 1920\t0\t800000",
    "disk": "Filesystem\nusr-size-kb: 3145728",
    "ports": "udp UNCONN 0 0 127.0.0.53:53\ntcp LISTEN 0 4096 127.0.0.54:53",
    "suid": "/usr/libexec/quarkos/helper",
    "modules": "loaded-modules: 77",
    "journal-errors": "errors-this-boot: 1\nwarnings-this-boot: 9\nDec 19 22:03:25 quarkos kernel: virt/tdx: TDX not supported by the host platform",
    "audit": "...\n412 OK, 0 FAIL, 3 SKIP",
}
BOOT = {"shell_ready_s": 21.0, "greeter_visible_s": 17.5, "system_state": "running", "system_running_s": 30.0, "shutdown_s": 4.0, "idle_s": 60}


class Metrics(unittest.TestCase):
    def setUp(self):
        self.m = report.build_metrics("ghcr.io/x/quarkos@sha256:abc", SECTIONS, BOOT, "Mem: 3900 640 2900 10 500 3180")

    def test_numbers_are_read_from_the_sections(self):
        m = self.m
        self.assertEqual(m["packages"]["rpm_count"], 804)
        self.assertEqual(m["memory"], {"total_mb": 3900, "used_mb": 610, "available_mb": 3200, "idle_used_mb": 640, "idle_available_mb": 3180})
        self.assertEqual((m["units"]["enabled_unit_files"], m["units"]["running_services"], m["units"]["failed_count"]), (120, 31, 0))
        self.assertEqual((m["processes"], m["open_files"], m["disk"]["usr_kb"], m["ports"]["listening"], m["suid"]["count"]), (95, 1920, 3145728, 2, 1))
        self.assertEqual(m["secureboot"], {"enabled": True, "lockdown": "integrity"})
        self.assertEqual(m["selinux"], {"mode": "Enforcing", "avc_denials": 0, "enforced_denials": 0, "permissive_denials": 0})
        self.assertEqual(m["audit"], {"ok": 412, "fail": 0, "skip": 3})
        self.assertAlmostEqual(m["boot"]["greetd_active_s"], 8.5)
        self.assertAlmostEqual(m["analyze"]["userspace"], 9.0)
        self.assertEqual(m["greetd"]["state"], "active")

    def test_a_good_boot_has_no_failures_and_no_notes(self):
        self.assertEqual(report.verdict(self.m), [])
        self.assertEqual(report.anomalies(self.m), [])
        # the unit is shown as known and meant
        self.assertIn("designator-esp.device", report.render_report(self.m, [], [], []))

    def test_failures_are_the_certain_ones(self):
        bad = report.build_metrics("x", dict(SECTIONS, greeter="ActiveState=failed", audit="3 OK, 2 FAIL, 0 SKIP"), dict(BOOT, system_state="starting"))
        got = report.verdict(bad)
        self.assertTrue(any("greetd" in f for f in got))
        self.assertTrue(any("settled" in f for f in got))
        self.assertTrue(any("2 FAIL" in f for f in got))

    def test_no_audit_result_and_no_shell_are_failures(self):
        none = report.build_metrics("x", {}, {"idle_s": 60})
        got = report.verdict(none)
        self.assertTrue(any("shell" in f for f in got))
        self.assertTrue(any("quarkos check audit did not report" in f for f in got))

    def test_notes_name_failed_units_denials_and_secure_boot(self):
        sec = dict(SECTIONS, units="foo.service loaded failed failed Foo\nenabled-unit-files: 1\nrunning-services: 1", selinux="Permissive\n4", secureboot=" 6 0 0 0 0",
                   **{"selinux-denials": "avc:  denied { read } comm=a permissive=0\navc:  denied { open } comm=b permissive=1"})
        notes = report.anomalies(report.build_metrics("x", sec, BOOT))
        text = " | ".join(notes)
        for word in ("foo.service", "1 SELinux denials this boot that were enforced", "1 SELinux denials of permissive", "Permissive", "Secure Boot is not on"):
            self.assertIn(word, text)

    def test_the_routing_of_names_is_what_the_documentation_says(self):
        good = "ordinary_name=global\nnetwork_own_domain=lan\nvpn_own_domain=vpn\nvpn_claims_everything=vpn\n"
        m = report.build_metrics("x", dict(SECTIONS, dnsrouting=good), BOOT)
        self.assertEqual(m["dns"]["ordinary_name"], "global")
        self.assertEqual(report.verdict(m), [])
        self.assertEqual([n for n in report.anomalies(m) if "DNS" in n], [])

    def test_a_name_that_nobody_claims_answered_by_a_network_fails_the_build(self):
        bad = "ordinary_name=lan\nnetwork_own_domain=lan\nvpn_own_domain=vpn\nvpn_claims_everything=vpn\n"
        text = " ".join(report.verdict(report.build_metrics("x", dict(SECTIONS, dnsrouting=bad), BOOT)))
        self.assertIn("a name that no network claims must be answered by the DoT servers", text)
        self.assertIn("answered by 'lan'", text)

    def test_names_that_a_network_or_a_vpn_claims_must_reach_them(self):
        broken = "ordinary_name=global\nnetwork_own_domain=global\nvpn_own_domain=global\nvpn_claims_everything=vpn\n"
        text = " ".join(report.verdict(report.build_metrics("x", dict(SECTIONS, dnsrouting=broken), BOOT)))
        self.assertIn("must reach that network's server", text)
        self.assertIn("must reach the VPN", text)

    def test_a_dns_server_that_cannot_be_reached_is_a_note_and_not_a_failure(self):
        m = report.build_metrics("x", dict(SECTIONS, dnsrouting="ordinary_name=failed\nnetwork_own_domain=lan\nvpn_own_domain=vpn\n"), BOOT)
        self.assertEqual(report.verdict(m), [])
        self.assertIn("could not resolve an ordinary name", " ".join(report.anomalies(m)))

    def test_a_check_that_could_not_run_fails_and_a_missing_one_does_not(self):
        m = report.build_metrics("x", dict(SECTIONS, dnsrouting="dnsrouting_error=could not make the test links\n"), BOOT)
        self.assertIn("could not run: could not make the test links", " ".join(report.verdict(m)))
        self.assertEqual(report.verdict(report.build_metrics("x", SECTIONS, BOOT)), [])

    def test_the_ways_of_unlocking_must_leave_their_mark_on_the_disk(self):
        luks = "-- /dev/vda3\nVersion: 2\nKeyslots:\n  0: luks2\n  1: luks2\nTokens:\n  0: systemd-tpm2\n"
        m = report.build_metrics("x", dict(SECTIONS, storage=luks), dict(BOOT, unlock="tpm"))
        self.assertEqual(m["luks"], {"devices": 1, "keyslots": 2, "tpm2_token": True})
        self.assertEqual(report.verdict(m), [])
        plain = report.build_metrics("x", dict(SECTIONS, storage=luks.replace("systemd-tpm2", "other")), dict(BOOT, unlock="tpm-pin"))
        self.assertIn("no TPM2 token", " ".join(report.verdict(plain)))
        none = report.build_metrics("x", dict(SECTIONS, storage=""), dict(BOOT, unlock="passphrase"))
        self.assertIn("no encrypted (LUKS) volume", " ".join(report.verdict(none)))
        # phase 1 has no unlock and no LUKS: nothing is asked of it
        self.assertEqual(report.verdict(report.build_metrics("x", dict(SECTIONS, storage=""), BOOT)), [])

    def test_an_installed_system_that_accepts_an_unsigned_image_fails_the_build(self):
        up = "unsigned_candidate=ok\nother_registry=policy\nstable=ok\n"
        text = " ".join(report.verdict(report.build_metrics("x", dict(SECTIONS, updates=up), BOOT)))
        self.assertIn("accepted an unsigned image of the quarkos repository", text)

    def test_an_installed_system_that_accepts_another_registry_fails_the_build(self):
        up = "unsigned_candidate=policy\nother_registry=ok\nstable=ok\n"
        text = " ".join(report.verdict(report.build_metrics("x", dict(SECTIONS, updates=up), BOOT)))
        self.assertIn("accepted an image of another registry", text)

    def test_a_stable_image_that_the_key_in_this_image_does_not_verify_fails_the_build(self):
        up = "unsigned_candidate=policy\nother_registry=policy\nstable=policy\n"
        text = " ".join(report.verdict(report.build_metrics("x", dict(SECTIONS, updates=up), BOOT)))
        self.assertIn("does not verify the signature of the image that machines follow", text)

    def test_the_right_answers_pass_and_a_registry_that_was_not_reached_is_a_note(self):
        good = "unsigned_candidate=policy\nother_registry=policy\nstable=ok\nstable_staged=sha256:aaa\nexpected_stable=sha256:aaa\n"
        m = report.build_metrics("x", dict(SECTIONS, updates=good), BOOT)
        self.assertEqual(report.verdict(m), [])
        self.assertEqual([n for n in report.anomalies(m) if "update policy" in n], [])
        down = "unsigned_candidate=network\nother_registry=network\nstable=network\n"
        m = report.build_metrics("x", dict(SECTIONS, updates=down), BOOT)
        self.assertEqual(report.verdict(m), [])
        notes = " ".join(report.anomalies(m))
        self.assertIn("asked to update to an unsigned image, the answer was not the policy: network", notes)
        self.assertIn("the signed stable image was not staged: network", notes)

    def test_what_was_staged_must_be_what_stable_is(self):
        up = "unsigned_candidate=policy\nother_registry=policy\nstable=ok\nstable_staged=sha256:aaa\nexpected_stable=sha256:bbb\n"
        self.assertIn("is not what stable is now", " ".join(report.anomalies(report.build_metrics("x", dict(SECTIONS, updates=up), BOOT))))

    def test_a_run_without_update_checks_has_no_section_and_no_complaint(self):
        m = report.build_metrics("x", SECTIONS, BOOT)
        self.assertEqual(report.updates_section(m["updates"]), [])
        self.assertEqual(report.verdict(m), [])

    def test_the_section_says_what_was_asked_and_what_the_answer_was(self):
        up = {"unsigned_candidate": "policy", "other_registry": "policy", "stable": "ok", "stable_staged": "sha256:aaa", "expected_stable": "sha256:aaa"}
        text = "\n".join(report.updates_section(up))
        for part in ("### Updating the installed system", "an unsigned image of the quarkos repository | rejected by the policy",
                     "the signed `stable` image", "accepted and staged", "sha256:aaa"):
            self.assertIn(part, text)

    def test_an_error_or_a_unit_that_is_not_expected_is_reported(self):
        sec = dict(SECTIONS, **{"units-not-clean": "dev-disk-by\\x2ddesignator-esp.device loaded activating tentative /dev/disk/by-designator/esp\nfoo.service loaded failed failed Foo",
                               "journal-errors": "errors-this-boot: 3\nwarnings-this-boot: 0\nDec 19 22:03:25 quarkos kernel: virt/tdx: TDX not supported by the host platform\n"
                                                 "Dec 19 22:03:40 quarkos sshd[1]: something new broke"})
        text = " | ".join(report.anomalies(report.build_metrics("x", sec, BOOT)))
        self.assertIn("foo.service is not cleanly running", text)
        self.assertIn("something new broke", text)
        self.assertNotIn("designator-esp", text)
        self.assertNotIn("TDX", text)

    def test_the_report_has_the_headline_numbers_and_the_verdict(self):
        page = report.render_report(self.m, [], ["a note"], ["metrics.json"])
        for word in ("PASS", "17.5 s", "804", "412 OK, 0 FAIL, 3 SKIP", "integrity", "a note", "metrics.json"):
            self.assertIn(word, page)
        self.assertIn("**FAIL**", report.render_report(self.m, ["it broke"], [], []))

    def test_details_appear_in_the_report_when_there_is_something_to_show(self):
        page = report.render_report(self.m, [], [], [], {"SELinux denials": "avc:  denied  { read } for comm=x", "empty one": "  "})
        self.assertIn("SELinux denials", page)
        self.assertIn("avc:  denied", page)
        self.assertNotIn("empty one", page)

    def test_an_empty_run_still_renders(self):
        none = report.build_metrics("x", {}, {"idle_s": 60})
        self.assertIn("FAIL", report.render_report(none, report.verdict(none), report.anomalies(none), []))


class UpdateScript(unittest.TestCase):
    """the part of update-checks.sh that tells a rejection of the policy from a registry that was not reached"""

    @staticmethod
    def classify(rc, output):
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ci", "vm", "update-checks.sh")
        with open(script, encoding="utf-8") as fh:
            text = fh.read()
        fn = text[text.index("classify() {"):text.index("try() {")]
        return subprocess.run(["bash", "-c", fn + f'\nclassify {rc} "$1"', "_", output], capture_output=True, text=True).stdout.strip()

    def test_a_missing_signature_and_a_default_reject_are_the_policy(self):
        self.assertEqual(self.classify(1, "Error: Source image rejected: A signature was required, but no signature exists"), "policy")
        self.assertEqual(self.classify(1, "Running image docker://quay.io/fedora/fedora-bootc:latest is rejected by policy."), "policy")
        self.assertEqual(self.classify(1, "Signature validation failed: sigstore signature does not verify"), "policy")

    def test_a_registry_that_was_not_reached_is_not_a_rejection(self):
        self.assertEqual(self.classify(1, "dial tcp: lookup ghcr.io: no such host"), "network")
        self.assertEqual(self.classify(1, "Get https://ghcr.io/v2/: net/http: TLS handshake timeout"), "network")

    def test_success_is_ok_and_anything_else_says_what_it_was(self):
        self.assertEqual(self.classify(0, "Queued for next boot"), "ok")
        self.assertTrue(self.classify(1, "Error: disk full").startswith("other: Error: disk full"))


class Command(unittest.TestCase):
    def test_the_machine_has_secure_boot_firmware_a_disk_and_both_sockets(self):
        cmd = vmlib.qemu_command("/d/disk.img", "/w", "/f/code.fd", "/w/vars.fd")
        text = " ".join(cmd)
        for part in ("accel=kvm", "readonly=on", "file=/d/disk.img", "unix:/w/serial.sock", "unix:/w/qmp.sock", "property=secure,value=on", "virtio-vga"):
            self.assertIn(part, text)
        self.assertNotIn("tpm", text)
        self.assertIn("tpm-crb", " ".join(vmlib.qemu_command("d", "/w", "c", "v", tpm_socket="/w/tpm.sock")))

    def test_an_iso_is_a_read_only_cd_that_comes_after_the_disk(self):
        text = " ".join(vmlib.qemu_command("d", "/w", "c", "v", cdrom="/i/live.iso"))
        self.assertIn("file=/i/live.iso,media=cdrom", text)
        self.assertIn("readonly=on", text)
        self.assertRegex(text, r"virtio-blk-pci,drive=d0,bootindex=0")
        self.assertRegex(text, r"ide-cd,drive=cd0,bootindex=1")
        self.assertNotIn("cdrom", " ".join(vmlib.qemu_command("d", "/w", "c", "v")))

    def test_an_iso_as_a_usb_stick_is_a_disk_on_an_xhci_controller_that_boots_after_the_empty_disk(self):
        text = " ".join(vmlib.qemu_command("d", "/w", "c", "v", cdrom="/i/live.iso", iso_as="usb"))
        self.assertIn("qemu-xhci,id=xhci", text)
        self.assertIn("file=/i/live.iso,format=raw,readonly=on,if=none,id=usb0", text)
        self.assertRegex(text, r"usb-storage,bus=xhci\.0,drive=usb0,bootindex=1,removable=on")
        self.assertRegex(text, r"virtio-blk-pci,drive=d0,bootindex=0")
        self.assertNotIn("ide-cd", text)
        self.assertNotIn("media=cdrom", text)
        # the keyboard and tablet of the harness stay on their own controller
        self.assertIn("usb-kbd", text)

    def test_the_default_medium_of_the_library_is_still_a_cd_and_without_an_iso_there_is_no_stick(self):
        self.assertIn("ide-cd", " ".join(vmlib.qemu_command("d", "/w", "c", "v", cdrom="/i/live.iso")))
        self.assertNotIn("xhci", " ".join(vmlib.qemu_command("d", "/w", "c", "v", iso_as="usb")))

    def test_a_reset_ends_the_machine_unless_the_test_lets_it_happen(self):
        self.assertIn("-no-reboot", vmlib.qemu_command("d", "/w", "c", "v"))
        self.assertNotIn("-no-reboot", vmlib.qemu_command("d", "/w", "c", "v", no_reboot=False))


class FakePrompt:
    """a console that prints what the initrd prints and keeps what it is sent"""

    def __init__(self, shown):
        self.shown, self.sent = shown, []

    def wait(self, pattern, timeout, start=0):
        if not re.search(pattern, self.shown):
            raise TimeoutError(pattern)

    def write(self, text):
        self.sent.append(text)


class Unlock(unittest.TestCase):
    def test_the_passphrase_is_typed_once_at_its_prompt(self):
        s = FakePrompt("Please enter passphrase for disk root (luks-1234):")
        self.assertIsNotNone(vmlib.unlock(s, "passphrase", "s3cret", 5))
        self.assertEqual(s.sent, ["s3cret\n"])

    def test_the_pin_is_typed_at_the_pin_prompt(self):
        s = FakePrompt("Please enter TPM2 PIN for disk root:")
        self.assertIsNotNone(vmlib.unlock(s, "tpm-pin", "12345", 5))
        self.assertEqual(s.sent, ["12345\n"])

    def test_the_pin_prompt_of_the_luks2_token_is_recognised(self):
        s = FakePrompt("Please enter LUKS2 token PIN:")
        self.assertIsNotNone(vmlib.unlock(s, "tpm-pin", "12345", 5))
        for text in ("Please enter LUKS2 token PIN:", "Please enter TPM2 PIN for disk root:", "Please enter passphrase for disk x:"):
            self.assertRegex(text, vmlib.ANY_PROMPT)
        self.assertNotRegex("Welcome to quarkos, kernel 7.3 on x86_64", vmlib.ANY_PROMPT)
        # words that contain "pin" are not the prompt
        for text in ("mapping the memory", "spinning up", "Started systemd-pcrphase"):
            self.assertNotRegex(text, vmlib.UNLOCK_PROMPTS["tpm-pin"])
            self.assertNotRegex(text, vmlib.ANY_PROMPT)

    def test_the_prompt_or_the_login_pattern_compiles_and_tells_them_apart(self):
        rx = re.compile(vmlib.prompt_or_up())
        self.assertEqual(rx.search("x Please enter LUKS2 token PIN: y").group(1).lower(), "token pin")
        self.assertEqual(rx.search("Please enter passphrase for disk root").group(1).lower(), "passphrase for")
        self.assertEqual(rx.search("agetty ... @@VMTEST-UP@@ quarkos login").group(1), vmlib.Guest.UP)
        self.assertIsNone(rx.search("mapping the memory, spinning up"))

    def test_the_tpm_alone_and_no_unlock_type_nothing(self):
        for kind in ("tpm", "none"):
            s = FakePrompt("Please enter passphrase for disk root:")
            self.assertIsNone(vmlib.unlock(s, kind, "x", 5))
            self.assertEqual(s.sent, [])

    def test_a_prompt_that_never_comes_is_an_error_and_nothing_is_typed(self):
        s = FakePrompt("Welcome to quarkos")
        with self.assertRaises(TimeoutError):
            vmlib.unlock(s, "passphrase", "x", 1)
        self.assertEqual(s.sent, [])


class Answers(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, os.path.dirname(os.path.abspath(vmlib.__file__)))
        import run_install
        self.ri = run_install

    def test_the_answers_name_the_virtual_disk_the_way_of_unlocking_and_the_account(self):
        text = self.ri.answers_file("passphrase", "pp", "1234", "pw")
        for part in ('device = "/dev/vda"', 'passphrase = "pp"', 'unlock = "passphrase"', 'name = "tester"', 'password = "pw"'):
            self.assertIn(part, text)
        self.assertNotIn("pin =", text)

    def test_a_tpm_that_releases_the_key_without_secure_boot_is_a_failure(self):
        check = {"refused": False, "fallback_works": False, "prompts": []}
        self.assertIn("not tied to the Secure Boot state", self.ri.sb_off_verdict(check))
        self.assertIn("released the key", self.ri.sb_off_section(check))

    def test_no_answer_is_not_reported_as_a_refusal(self):
        check = {"refused": None, "fallback_works": False, "prompts": [], "error": "TimeoutError: no prompt"}
        self.assertIn("no answer", self.ri.sb_off_verdict(check))
        self.assertIn("no answer", self.ri.sb_off_section(check))
        self.assertNotIn("TPM refused", self.ri.sb_off_section(check))

    def test_a_refusal_with_a_passphrase_that_works_is_what_is_wanted(self):
        check = {"refused": True, "fallback_works": True, "prompts": ["pin for", "passphrase for"]}
        self.assertEqual(self.ri.sb_off_verdict(check), "")
        self.assertIn("pin for, passphrase for", self.ri.sb_off_section(check))

    def test_a_refusal_whose_passphrase_does_not_unlock_is_a_failure(self):
        check = {"refused": True, "fallback_works": False, "prompts": ["passphrase for"], "error": "TimeoutError: x"}
        self.assertIn("passphrase did not unlock", self.ri.sb_off_verdict(check))
        self.assertIn("TimeoutError", self.ri.sb_off_verdict(check))

    def test_only_the_pin_way_has_a_pin(self):
        self.assertIn('pin = "1234"', self.ri.answers_file("tpm-pin", "pp", "1234", "pw"))
        self.assertNotIn("pin =", self.ri.answers_file("tpm", "pp", "1234", "pw"))
        self.assertIn('unlock = "tpm"', self.ri.answers_file("tpm", "pp", "1234", "pw"))


if __name__ == "__main__":
    unittest.main()
