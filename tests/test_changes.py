"""tests of ci/changes.sh: when a change is only documentation content, and (more important) every
case in which it must answer 'run everything', because a skipped job counts as passed"""
import os
import subprocess
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ci", "changes.sh")
ZERO = "0" * 40


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


class Repo:
    def __init__(self):
        self.dir = tempfile.mkdtemp(prefix="chg")
        git(self.dir, "init", "-q", "-b", "main")
        self.commit({"README.md": "x", "docs/src/content/docs/a.md": "x", "build_files/build.sh": "x"})

    def commit(self, files):
        for path, text in files.items():
            full = os.path.join(self.dir, path)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8") as fh:
                fh.write(text + "\n")
        git(self.dir, "add", "-A")
        git(self.dir, "commit", "-q", "-m", "c")
        return git(self.dir, "rev-parse", "HEAD")

    def run(self, base="", event="push", ref="refs/heads/main"):
        out = subprocess.run(["bash", SCRIPT, base], cwd=self.dir, env={**os.environ, "EVENT": event, "REF": ref},
                             capture_output=True, text=True)
        return out.stdout.strip()


class Changes(unittest.TestCase):
    def setUp(self):
        self.r = Repo()
        self.base = git(self.r.dir, "rev-parse", "HEAD")

    def test_a_change_of_a_page_of_the_documentation_is_not_an_image(self):
        self.r.commit({"docs/src/content/docs/build/pipeline.md": "new"})
        self.assertEqual(self.r.run(self.base), "image=false")

    def test_pictures_of_the_documentation_and_top_level_markdown_files_are_documentation(self):
        self.r.commit({"docs/public/pic.svg": "<svg/>", "SECURITY.md": "x", "README.md": "y"})
        self.assertEqual(self.r.run(self.base), "image=false")

    def test_several_commits_are_measured_together(self):
        self.r.commit({"docs/src/content/docs/a.md": "1"})
        self.r.commit({"docs/src/content/docs/b.md": "2"})
        self.assertEqual(self.r.run(self.base), "image=false")

    def test_one_file_that_is_not_documentation_makes_the_whole_change_an_image(self):
        self.r.commit({"docs/src/content/docs/a.md": "1", "build_files/build.sh": "changed"})
        self.assertEqual(self.r.run(self.base), "image=true")

    def test_the_dependencies_and_the_configuration_of_the_docs_site_are_not_content(self):
        # deps reads docs/pnpm-lock.yaml: a change of the site's dependencies has to be reviewed
        for path in ("docs/pnpm-lock.yaml", "docs/package.json", "docs/astro.config.mjs", "docs/src/components/x.astro"):
            r = Repo()
            base = git(r.dir, "rev-parse", "HEAD")
            r.commit({path: "x"})
            self.assertEqual(r.run(base), "image=true", path)

    def test_code_a_workflow_a_test_and_a_theme_are_an_image(self):
        for path in (".github/workflows/pipeline.yml", "ci/stages/build.sh", "tests/test_x.py", "design/tokens.json",
                     "system_files/usr/bin/quarkos", "Containerfile", "mise.toml", "docs/note.txt"):
            r = Repo()
            base = git(r.dir, "rev-parse", "HEAD")
            r.commit({path: "x"})
            self.assertEqual(r.run(base), "image=true", path)

    def test_a_markdown_file_in_a_folder_of_the_system_is_not_documentation(self):
        # only the top-level files are: a .md in system_files may be shipped in the image
        self.r.commit({"system_files/usr/share/quarkos/readme.md": "x"})
        self.assertEqual(self.r.run(self.base), "image=true")

    def test_a_tag_the_weekly_run_and_a_manual_run_always_run_everything(self):
        self.r.commit({"docs/src/content/docs/a.md": "1"})
        self.assertEqual(self.r.run(self.base, ref="refs/tags/20261222.0"), "image=true")
        self.assertEqual(self.r.run(self.base, event="schedule"), "image=true")
        self.assertEqual(self.r.run(self.base, event="workflow_dispatch"), "image=true")

    def test_when_it_cannot_tell_it_says_everything(self):
        self.r.commit({"docs/src/content/docs/a.md": "1"})
        self.assertEqual(self.r.run(""), "image=true")  # no base
        self.assertEqual(self.r.run(ZERO), "image=true")  # a new branch
        # a commit that is not there (a forced push)
        self.assertEqual(self.r.run("f" * 40), "image=true")
        # nothing changed: do not guess
        self.assertEqual(self.r.run(git(self.r.dir, "rev-parse", "HEAD")), "image=true")

    def test_a_pull_request_is_measured_from_the_first_parent_of_its_merge_commit(self):
        git(self.r.dir, "checkout", "-q", "-b", "pr")
        self.r.commit({"docs/src/content/docs/a.md": "1"})
        git(self.r.dir, "checkout", "-q", "main")
        # something else landed on main meanwhile
        self.r.commit({"build_files/build.sh": "a newer main"})
        git(self.r.dir, "merge", "-q", "--no-ff", "-m", "merge", "pr")
        self.assertEqual(self.r.run("", event="pull_request"), "image=false")

    def test_a_pull_request_that_touches_code_is_an_image(self):
        git(self.r.dir, "checkout", "-q", "-b", "pr")
        self.r.commit({"docs/src/content/docs/a.md": "1", "ci/stages/lint.sh": "x"})
        git(self.r.dir, "checkout", "-q", "main")
        self.r.commit({"README.md": "newer"})
        git(self.r.dir, "merge", "-q", "--no-ff", "-m", "merge", "pr")
        self.assertEqual(self.r.run("", event="pull_request"), "image=true")

    def test_a_pull_request_without_a_merge_commit_says_everything(self):
        # a checkout of the head only: HEAD has a parent but it is not a merge, and the diff is
        # still right; with no parent at all (a first commit) it cannot tell
        lonely = Repo()
        git(lonely.dir, "checkout", "-q", "--orphan", "x")
        git(lonely.dir, "rm", "-rf", "-q", ".")
        lonely.commit({"docs/src/content/docs/a.md": "1"})
        self.assertEqual(lonely.run("", event="pull_request"), "image=true")


if __name__ == "__main__":
    unittest.main()
