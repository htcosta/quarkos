"""tests of ci/stages/rollback.sh: what it refuses, and that only an earlier release gets the tag.
skopeo, cosign and gh are stand-ins on PATH."""
import base64
import json
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SBOM = {"predicate": {"components": [{"name": "brave-origin", "version": "1.9.0-1", "purl": "pkg:rpm/fedora/brave-origin@1.9.0-1?arch=x86_64"}]}}
FAKES = {
    "skopeo": """case "$*" in
  login*) exit 0 ;;
  *Digest*) echo sha256:abc ;;
  *image.version*) echo "$STABLE_VERSION" ;;
  *image.revision*) echo deadbeef ;;
  copy*) echo "copy $*" >> "$CALLS" ;;
esac""",
    "cosign": """case "$1" in
  verify) [ -z "${UNSIGNED:-}" ] ;;
  verify-attestation) echo "{\\"payload\\":\\"$PAYLOAD\\"}" ;;
esac""",
    "gh": """case "$*" in
  *view*) echo "${PRERELEASE:-false}" ;;
  *) echo "gh $*" >> "$CALLS" ;;
esac""",
}


class Rollback(unittest.TestCase):
    def run_stage(self, version="20260101.0", stable="20260108.0", reason="it does not boot", blocked="", **env):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        for f in ("ci/lib.sh", "ci/stages/rollback.sh", "ci/blocked.py", "ci/image-watch.py"):
            os.makedirs(os.path.dirname(os.path.join(tmp, f)), exist_ok=True)
            shutil.copy(os.path.join(ROOT, f), os.path.join(tmp, f))
        os.makedirs(os.path.join(tmp, "build_files"))
        with open(os.path.join(tmp, "build_files/blocked.toml"), "w") as fh:
            fh.write("[blocked]\n" + blocked)
        os.makedirs(os.path.join(tmp, "bin"))
        for name, body in FAKES.items():
            path = os.path.join(tmp, "bin", name)
            with open(path, "w") as fh:
                fh.write("#!/bin/bash\n" + body + "\n")
            os.chmod(path, 0o755)
        calls = os.path.join(tmp, "calls")
        full = {"PATH": os.path.join(tmp, "bin") + os.pathsep + os.environ["PATH"], "HOME": tmp, "CALLS": calls,
                "VERSION": version, "STABLE_VERSION": stable, "REASON": reason, "IMAGE": "registry.example/q",
                "GITHUB_REPOSITORY": "a/q", "REGISTRY": "registry.example", "REGISTRY_USER": "u", "REGISTRY_TOKEN": "t",
                "PAYLOAD": base64.b64encode(json.dumps(SBOM).encode()).decode(), **env}
        p = subprocess.run(["bash", "ci/stages/rollback.sh"], cwd=tmp, env=full, capture_output=True, text=True, check=False)
        done = ""
        if os.path.exists(calls):
            with open(calls) as fh:
                done = fh.read()
        return p.returncode, done, p.stdout + p.stderr

    def test_stable_goes_back_to_an_earlier_release(self):
        code, done, out = self.run_stage()
        self.assertEqual(code, 0, out)
        self.assertEqual(done.count(":stable"), 2, done)
        self.assertIn("--latest", done)

    def test_what_is_refused_moves_nothing(self):
        cases = ({"reason": " "}, {"version": "stable"}, {"version": "20260108.0"}, {"version": "20260109.0"},
                 {"UNSIGNED": "1"}, {"PRERELEASE": "true"}, {"blocked": '"brave-origin@1.9.0" = "bad"\n'})
        for case in cases:
            code, done, out = self.run_stage(**case)
            self.assertNotEqual(code, 0, (case, out))
            self.assertEqual(done, "", (case, out))


if __name__ == "__main__":
    unittest.main()
