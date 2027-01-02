"""Tests of ci/image-watch.py with a made up SBOM and repositories: no network."""
import base64
import contextlib
import gzip
import importlib.util
import io
import json
import os
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("image_watch", os.path.join(ROOT, "ci", "image-watch.py"))
watch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(watch)

FEDORA, BRAVE = (url.format(release=45) for _, url, _ in watch.SOURCES)


def repomd(*types):
    body = "".join(f'<data type="{t}"><location href="repodata/{t}.xml.gz"/></data>' for t in types)
    return f'<repomd xmlns="http://linux.duke.edu/metadata/repo">{body}</repomd>'.encode()


def primary(packages):
    body = "".join(f'<package><name>{n}</name><arch>x86_64</arch><version epoch="0" ver="{v}" rel="{r}"/></package>'
                   for n, v, r in packages)
    return gzip.compress(f'<metadata xmlns="http://linux.duke.edu/metadata/common">{body}</metadata>'.encode())


def updateinfo(*advisories):
    body = "".join(f'<update type="{kind}"><id>{i}</id><pkglist><collection><package name="{n}" epoch="0" version="{v}" release="1" '
                   f'arch="x86_64"/></collection></pkglist></update>' for kind, i, n, v in advisories)
    return gzip.compress(f"<updates>{body}</updates>".encode())


def attestation(packages):
    components = [{"name": n, "version": f"{v}-1", "purl": f"pkg:rpm/fedora/{n}@{v}-1?arch=x86_64"} for n, v in packages.items()]
    statement = {"predicate": {"components": components}}
    return json.dumps({"payload": base64.b64encode(json.dumps(statement).encode()).decode()}) + "\n"


def run(stable, testing=None, fedora=(), brave=("1.9.0",), advisories=(), mise="2026.1.0"):
    files = {
        f"{FEDORA}/repodata/repomd.xml": repomd("primary", "updateinfo"),
        f"{FEDORA}/repodata/primary.xml.gz": primary([(n, v, "1") for n, v in fedora]),
        f"{FEDORA}/repodata/updateinfo.xml.gz": updateinfo(*advisories),
        f"{BRAVE}/repodata/repomd.xml": repomd("primary"),
        f"{BRAVE}/repodata/primary.xml.gz": primary([("brave-origin", v, "1") for v in brave]),
    }
    with tempfile.TemporaryDirectory() as tmp:
        argv = ["image-watch.py", "--release", "45", "--out", os.path.join(tmp, "report.md")]
        for name, packages in (("stable", stable), ("testing", testing)):
            if packages is not None:
                path = os.path.join(tmp, name)
                with open(path, "w") as f:
                    f.write(attestation(packages))
                argv += [f"--{name}", path]
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            watch.main(argv, get=files.__getitem__, choose=lambda repo, name: mise)
        report = ""
        if os.path.exists(os.path.join(tmp, "report.md")):
            with open(os.path.join(tmp, "report.md")) as f:
                report = f.read()
    return out.getvalue(), report


class Order(unittest.TestCase):
    def test_the_order_of_rpm(self):
        ordered = ["1.0~rc1", "1.0", "1.0^git1", "1.0.1", "1.9", "1.10"]
        for older, newer in zip(ordered, ordered[1:]):
            self.assertEqual(watch.vercmp(older, newer), -1, (older, newer))
            self.assertEqual(watch.vercmp(newer, older), 1, (newer, older))
        self.assertEqual(watch.vercmp("1.0", "1.00"), 0)

    def test_an_epoch_beats_a_version(self):
        self.assertEqual(watch.compare((1, "1.0", "1"), (0, "9.0", "1")), 1)


class ImageWatch(unittest.TestCase):
    def test_up_to_date_says_nothing(self):
        self.assertEqual(run({"niri": "1.12", "brave-origin": "1.9.0"}, fedora=[("niri", "1.12")]), ("", ""))

    def test_mise_is_compared_with_the_release_a_build_would_take(self):
        self.assertEqual(run({"mise": "2026.1.0"}), ("", ""))
        out, report = run({"mise": "2026.1.0"}, mise="2026.2.0")
        self.assertEqual(out, "BEHIND=1\n")
        self.assertIn("| mise | mise | 2026.1.0-1 | 2026.2.0-1 |", report)

    def test_security_first(self):
        out, report = run({"aaa": "1", "zlib": "1", "brave-origin": "1.9.0"}, fedora=[("aaa", "2"), ("zlib", "2")],
                          brave=("1.9.0", "1.10.0"), advisories=[("security", "FEDORA-2027-1", "zlib", "2")])
        self.assertEqual(out, "BEHIND=3\n")
        self.assertLess(report.index("| zlib |"), report.index("| brave-origin |"))
        self.assertLess(report.index("| brave-origin |"), report.index("| aaa |"))
        self.assertIn("FEDORA-2027-1", report)
        self.assertIn("cut a release", report)

    def test_a_bugfix_advisory_is_not_a_security_one(self):
        _, report = run({"aaa": "1", "brave-origin": "1.9.0"}, fedora=[("aaa", "2")],
                        advisories=[("bugfix", "FEDORA-2027-2", "aaa", "2")])
        self.assertNotIn("FEDORA-2027-2", report)

    def test_testing_has_it_already(self):
        _, report = run({"brave-origin": "1.9.0"}, testing={"brave-origin": "1.10.0"}, brave=("1.10.0",))
        self.assertIn("promote it", report)

    def test_a_vendor_package_that_is_gone_from_its_repository_is_an_error(self):
        with self.assertRaises(ValueError):
            run({"brave-origin": "1.9.0"}, brave=())

    def test_markup_in_a_version_is_refused(self):
        with self.assertRaises(ValueError):
            run({"brave-origin": "1.9.0"}, brave=("2.0|x",))

    def test_an_sbom_without_packages_is_an_error(self):
        with self.assertRaises(ValueError):
            run({})


if __name__ == "__main__":
    unittest.main()
