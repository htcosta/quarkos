"""Tests of ci/brave-watch.py with a made up SBOM and repository: no network."""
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
spec = importlib.util.spec_from_file_location("brave_watch", os.path.join(ROOT, "ci", "brave-watch.py"))
watch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(watch)

REPOMD = (b'<repomd xmlns="http://linux.duke.edu/metadata/repo"><data type="primary">'
          b'<location href="repodata/abc-primary.xml.gz"/></data></repomd>')


def attestation(version, name="brave-origin"):
    component = {"name": name, "version": version, "purl": f"pkg:rpm/fedora/{name}@{version}"}
    statement = {"predicate": {"components": [component]}}
    return json.dumps({"payload": base64.b64encode(json.dumps(statement).encode()).decode()}) + "\n"


def primary(*packages):
    body = "".join(f'<package><name>{n}</name><arch>x86_64</arch><version ver="{v}" rel="1"/></package>'
                   for n, v in packages)
    return f'<metadata xmlns="http://linux.duke.edu/metadata/common">{body}</metadata>'.encode()


def run(sbom, repository):
    files = {"repodata/repomd.xml": REPOMD, "repodata/abc-primary.xml.gz": gzip.compress(repository)}
    with tempfile.NamedTemporaryFile("w", suffix=".jsonl") as f:
        f.write(sbom)
        f.flush()
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            watch.main(["brave-watch.py", f.name], get=files.__getitem__)
    return out.getvalue()


class BraveWatch(unittest.TestCase):
    def test_newer_in_the_repository(self):
        out = run(attestation("1.9.0-1"), primary(("brave-origin", "1.9.0"), ("brave-origin", "1.10.0")))
        self.assertEqual(out, "NEW_VERSION=1.10.0-1\nIMAGE_VERSION=1.9.0-1\n")

    def test_up_to_date_says_nothing(self):
        self.assertEqual(run(attestation("1.10.0-1"), primary(("brave-origin", "1.10.0"))), "")

    def test_other_packages_do_not_count(self):
        self.assertEqual(run(attestation("1.9.0-1"), primary(("brave-origin", "1.9.0"), ("brave-browser", "2.0.0"))), "")

    def test_missing_in_the_sbom_is_an_error(self):
        with self.assertRaises(ValueError):
            run(attestation("1.9.0-1", name="other"), primary(("brave-origin", "1.9.0")))

    def test_missing_in_the_repository_is_an_error(self):
        with self.assertRaises(ValueError):
            run(attestation("1.9.0-1"), primary(("brave-browser", "2.0.0")))

    def test_a_version_with_shell_characters_is_refused(self):
        with self.assertRaises(ValueError):
            run(attestation("1.9.0-1"), primary(("brave-origin", "2.0.0;id")))


if __name__ == "__main__":
    unittest.main()
