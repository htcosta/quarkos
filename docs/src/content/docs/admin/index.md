---
title: "Admin guide"
description: "How quarkos is built, verified, tested and changed: the procedures, the records of decisions, and the tooling."
sidebar:
  order: 1
---

This is the guide for people who build and maintain quarkos: how the image is made, how it is verified, how it is tested in a virtual machine, and how a change goes from an idea to the image. The [User guide](/guide/) is the one for people who only use it.

## The shape of the work

quarkos is one repository that builds one container image. Everything a running system contains is a file in `system_files/` or a line in `build_files/build.sh`; nothing is set by hand afterwards. A change is **proposed, tested in a virtual machine, then put in the image**, and the audit that runs at the end of every build fails the build if a promised setting is missing.

| Part | What it is |
|---|---|
| [Operational procedures](/admin/procedures/) | the commands, in order: build the image, build the installer, run the checks, change something |
| [Verification](/admin/verification/) | `quarkos-audit`: what it checks, when it runs, how to add a check |
| [Building and testing](/admin/build/building/) | the image build, the installer, the virtual machine test rig |
| [Hardening records](/admin/hardening/deferred/) | what is decided, what waits for a test, the test results, the original inventory |
| [Design system](/admin/design/identity/) | the palette as code and the generators that write every theme file |
| [Project history](/admin/project/current-state/) | the current state, the log of changes, the archive of the first image |

## Principles for changes

1. **Nothing untested goes into the image.** An uncertain item goes to the list of items waiting for a test, with the exact test; it moves into the image only after the test has passed.
2. **Everything is checked by the audit.** A new setting comes with a check in `quarkos-audit`, read from the same file that defines the setting, so the check cannot drift.
3. **One tool for each job.** A change that adds a second tool for a job replaces the first, or is declined. See [Philosophy](/guide/philosophy/).
4. **Say what was verified and how.** The records name the virtual machine test or the hardware that showed a result, and mark what has not been tried.
