"""The notes of a release made by promoting a candidate: the notes that the candidate's pre-release
page has (written by ci/stages/release.sh and the installer's adapter, for the tag `testing`) turned
into those of a release on `stable`.

    promote-notes.py VERSION IMAGE WHEN [--previous TAG] [--changes FILE] [--reason TEXT] < notes > notes

What changes: the first paragraph (it said "a candidate", on testing), the command that follows the
image, the installer commands and the tag that the installer note names, and the list of changes, which becomes the list since
the previous RELEASE and not since the previous candidate. When the wait of two days was skipped the
reason is said in the first paragraph. Everything else stays as the candidate's page has it."""
import argparse
import sys


def rewrite(body, version, image, when, previous="", changes="", reason=""):
    lines = body.splitlines()
    # the first paragraph: up to the first empty line
    end = next((i for i, ln in enumerate(lines) if not ln.strip()), len(lines))
    first = [f"quarkos `{version}`: image `{image}:{version}`, the tag `stable` follows it.",
             f"It was a candidate on the tag `testing` and was promoted on {when}: the same image, signed again with the stable key."]
    if reason.strip():
        first.append(f"The wait of two days in `testing` was skipped. Reason: {reason.strip()}")
    lines = first + lines[end:]
    out, skipping = [], False
    for ln in lines:
        if skipping:
            if ln.strip():
                continue
            skipping = False
        if ln.strip() == "Changes:":
            out.append(f"Changes since the release `{previous}`:" if previous else "Changes:")
            out.extend(changes.strip().splitlines())
            skipping = True
            continue
        out.append(ln.replace(f"bootc switch {image}:testing", f"bootc switch {image}:stable")
                     .replace("(the tag `testing` follows it)", "(the tag `stable` follows it)")
                     .replace("-installer:testing", f"-installer:{version}"))
    return "\n".join(out).rstrip("\n") + "\n"


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("version")
    ap.add_argument("image")
    ap.add_argument("when")
    ap.add_argument("--previous", default="")
    ap.add_argument("--changes", default="")
    ap.add_argument("--reason", default="")
    a = ap.parse_args(argv)
    changes = ""
    if a.changes:
        # the path is the list that the promote stage has just written
        with open(a.changes, encoding="utf-8") as fh:  # nosemgrep: python-path-traversal
            changes = fh.read()
    sys.stdout.write(rewrite(sys.stdin.read(), a.version, a.image, a.when, a.previous, changes, a.reason))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
