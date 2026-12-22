"""The pipeline's final gate: one verdict on the whole run, for the one required check.

A job that a condition skips counts as passed for a required check, so a required job that was
skipped by mistake (an upstream job failed, a condition was wrong) looks green while its work was
never done. This reads the result of every job (the `needs` context as JSON) and says, for the
kind of run it is, which jobs had to succeed, and fails on one that did not, whether it failed, was
cancelled or was skipped.

    gate.py EVENT REF IMAGE        the jobs' results as JSON on standard input
      EVENT  github.event_name (pull_request, push, schedule, workflow_dispatch)
      REF    github.ref
      IMAGE  the output of the changes job: 'false' only when the change is the documentation's
             content, anything else (also empty) means the image was to be built and tested

What has to succeed:
  always        changes, lint, secrets, docs
  an image      sast, deps, test-go, test-scripts, tools, build
  not a pull    scan, audit, vmtest, vminstall, vmupdate (they run on the image that was built)
  request
  the soak      vmsoak, on a tag, the weekly run and a manual run
What is left out on purpose: pages (a deployment, after docs), posture (a report) and release and
iso (they need this gate's own jobs, and release waits for an approval).
"""
import json
import sys

ALWAYS = ("changes", "lint", "secrets", "docs")
IMAGE = ("sast", "deps", "test-go", "test-scripts", "tools", "build")
ON_THE_IMAGE = ("scan", "audit", "vmtest", "vminstall", "vmupdate")
SOAK = "vmsoak"
KNOWN = ALWAYS + IMAGE + ON_THE_IMAGE + (SOAK,)


def soaks(event, ref):
    return event in ("schedule", "workflow_dispatch") or ref.startswith("refs/tags/")


def required(event, ref, image):
    """the jobs that had to succeed in this kind of run"""
    jobs = list(ALWAYS)
    if image != "false":
        jobs += IMAGE
        if event != "pull_request":
            jobs += ON_THE_IMAGE
            if soaks(event, ref):
                jobs.append(SOAK)
    return jobs


def judge(results, event, ref, image):
    """(ok, lines): results is {job: 'success' | 'failure' | 'cancelled' | 'skipped'}"""
    lines, ok = [], True
    need = required(event, ref, image)
    for job in need:
        got = results.get(job, "missing")
        good = got == "success"
        ok = ok and good
        lines.append(f"{'ok  ' if good else 'FAIL'} {job}: {got}")
    # a job that was not required (so it may be skipped) must still not have failed
    for job in KNOWN:
        if job not in need and results.get(job) in ("failure", "cancelled"):
            ok = False
            lines.append(f"FAIL {job}: {results[job]}")
    skipped = [j for j in KNOWN if j not in need and results.get(j, "skipped") == "skipped"]
    if skipped:
        lines.append("left out of this run, as it should be: " + ", ".join(skipped))
    return ok, lines


def main(argv):
    event, ref, image = argv[1], argv[2], argv[3]
    needs = json.load(sys.stdin)
    results = {name: (v or {}).get("result", "missing") for name, v in needs.items()}
    ok, lines = judge(results, event, ref, image)
    print("\n".join(lines))
    print("the gate is open" if ok else "the gate is shut: a job that had to succeed did not")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
