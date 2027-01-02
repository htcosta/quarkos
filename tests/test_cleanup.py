#!/usr/bin/python3
"""What the cleanup removes and keeps (ci/cleanup.py), on made-up packages. Run:
python3 tests/test_cleanup.py (also run by test-scripts)."""
import contextlib
import io
import json
import os
import sys
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "ci"))
import cleanup  # noqa: E402

KEEP = {"stable": 2, "testing": 1, "candidates": 2, "base": 2}
RELEASES = {"20270101.0": False, "20270102.0": False, "20270103.0": False, "20270104.0": True, "20270105.0": True, "20270105.1": True}


def version(n, *tags, created=""):
    return {"id": n, "digest": "sha256:" + f"{n:064d}", "tags": list(tags), "created": created or f"2027-01-{n:02d}"}


def signature(n, of):
    return version(n, "sha256-" + f"{of:064d}" + ".sig")


def gone(versions, releases=RELEASES):
    return [v["id"] for v in cleanup.plan(versions, releases, KEEP)[0]]


class Plan(unittest.TestCase):
    def test_old_releases_and_candidates_go_with_their_signatures(self):
        versions = [version(1, "20270101.0", "sha-aaaaaaa1"), version(2, "20270102.0"), version(3, "20270103.0", "stable"),
                    version(4, "20270104.0"), version(5, "20270105.0", "testing"), signature(11, 1), signature(13, 3), signature(15, 5)]
        self.assertEqual(gone(versions + [version(6, "sha-bbbbbbb1"), version(7, "sha-bbbbbbb2")]), [1, 4, 11])

    def test_what_stable_and_testing_point_to_stays(self):
        # stable was rolled back to the oldest release, testing was left on an old candidate
        versions = [version(1, "20270101.0", "stable"), version(2, "20270102.0"), version(3, "20270103.0"),
                    version(4, "20270104.0", "testing"), version(5, "20270105.0"), version(6, "20270105.1")]
        self.assertEqual(gone(versions), [5])

    def test_only_the_newest_builds_of_main_stay(self):
        versions = [version(n, f"sha-ccccccc{n}") for n in (1, 2, 3, 4)]
        self.assertEqual(gone(versions), [1, 2])

    def test_what_is_not_known_stays(self):
        versions = [version(1), version(2, "latest"), version(3, "20260101.0"), signature(11, 1)]
        self.assertEqual(gone(versions), [])

    def test_old_copies_of_the_base_go_but_never_the_pinned_one(self):
        copies = [version(n, f"45-{n}") for n in (1, 2, 3, 4)]
        self.assertEqual([v["id"] for v in cleanup.plan_base(copies, {copies[0]["digest"]}, KEEP)], [2])

    def test_a_signature_without_its_image_goes(self):
        self.assertEqual(gone([version(1, "stable"), signature(11, 9)]), [11])


class Run(unittest.TestCase):
    def run_main(self, args, releases=RELEASES, stable="stable"):
        deleted = []
        images = [version(1, "20270101.0"), version(2, "20270102.0"), version(3, "20270103.0", stable), version(4, "20270104.0"), version(5, "20270105.0")]

        def gh(*call):
            if call[0] == "--method":
                deleted.append(call[2].rsplit("/", 2)[-2:])
                return ""
            if "/releases" in call[1]:
                rows = [{"id": 100 + i, "tag": t, "prerelease": p, "draft": False} for i, (t, p) in enumerate(releases.items())]
            else:
                rows = images
            return "".join(json.dumps(r) + "\n" for r in rows)

        with mock.patch.object(cleanup, "gh", gh), mock.patch.object(cleanup, "keep_counts", lambda: KEEP), \
                mock.patch.object(cleanup, "pinned_base", lambda: set()), \
                mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "me/os"}), contextlib.redirect_stdout(io.StringIO()):
            return cleanup.main(args), deleted

    def test_nothing_is_removed_without_delete(self):
        self.assertEqual(self.run_main([]), (0, []))

    def test_delete_removes_the_images_and_the_page_of_an_unpromoted_candidate(self):
        code, deleted = self.run_main(["--delete"])
        self.assertEqual(code, 0)
        # both packages, then the page of 20270104.0; the page of the release 20270101.0 stays
        self.assertEqual(deleted, [["versions", "1"], ["versions", "4"], ["versions", "1"], ["versions", "4"], ["releases", "103"]])

    def test_an_answer_that_cannot_be_right_removes_nothing(self):
        self.assertEqual(self.run_main(["--delete"], releases={}), (1, []))
        self.assertEqual(self.run_main(["--delete"], stable="other"), (1, []))

    def test_the_policy_of_the_repository_is_read(self):
        self.assertEqual(cleanup.keep_counts(), {"stable": 3, "testing": 2, "candidates": 10, "base": 10})


if __name__ == "__main__":
    unittest.main()
