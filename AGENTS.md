# Instructions for AI agents (and people) working in this repository

Read this before changing anything. It is short on purpose.

## Writing rules

- **Comments are at most 100 characters wide.** Wrap a longer comment onto the next line, and
  move a comment that trails code onto its own line above it. This applies to every comment in every
  kind of file (shell, Containerfile, YAML, TOML, Python, Go, configuration files). The lint stage
  checks it (`ci/policy/comment-style.py`). Code and strings are not comments: do not reflow them
  only to fix their width. The generated files get the same rule from the generators
  (`scripts/wrapcomments.py`), so change the generator, not the output.
- **No em-dashes** in chat, comments, commit messages or documentation. Use commas, colons or
  periods.
- **Comments are plain sentences.** No separator lines or banners (a line of dashes or equal signs,
  or a title between two of them), no ASCII art, no decoration: a part of a long file is named by
  one ordinary comment line above it. Use the same style in every kind of file. The lint stage
  rejects a banner too.
- **Comments say why, not what**, and only what is true today. When the thing a comment describes
  changes, change the comment in the same commit.
- Documentation is in `docs/src/content/docs`. A change of behavior is documented in the same
  commit: search all the pages that cover the subject, not only the obvious one.

## Commits

- Commit messages are plain: a short subject line in the imperative, and a body only when the why
  is not obvious. **No AI attribution lines** (no `Co-Authored-By`, no session links).
- Never commit `ci-out/` or `tools-out/` (they are in `.gitignore`), tokens, private keys or
  signing material.

## Tests

- Tests are in `tests/`, and every file there starts with `test_` (`test_scripts.sh`,
  `test_fetch_tools.py`, `test_vpn.py`). A test of a new program is a new `test_*` file, started by
  the `test-scripts` stage (`ci/stages/test-scripts.sh`); Go tests sit next to their code
  (`*_test.go`).

## The virtual machine tests

Every build of main installs the image in a virtual machine and uses it (`vmtest` and `vminstall`,
described in `docs/src/content/docs/build/testing.md`), and a release waits for them. What they
need from a change:

- **The keys of the sway config** (`system_files/usr/share/quarkos/sway/config`). The session test
  logs in at the greeter and presses every `bindsym ... exec`. A key bound to a terminal,
  `xdg-terminal-exec`, the browser or `quarkos-control` must open a window, the lock key must lock
  and unlock with the password, and `quarkos-screenshot screen` must write a file. A launcher that
  is meant to open a window and is not one of these goes in `WINDOW_PROGRAMS` in `ci/vm/session.py`;
  any other key is pressed and photographed, not judged. The tests name no colour, no theme and no
  terminal: a new theme, terminal or key needs no change in them, and `tests/test_vm_session.py`
  parses the config of the repository on every build.
- **`quarkos-audit`** must report no FAIL on the booted image. A change that moves a file, a
  package, a key or a unit that the audit names changes the audit in the same commit, for example
  the section "VPN clients and the 1Password CLI" when those programs change how they are installed.
- **What is meant.** `EXPECTED_UNITS` and `EXPECTED_ERRORS` in `ci/vm/report.py` name the units and
  the journal errors that are known and meant (Twingate before `twingate setup`, the TDX message of
  a virtual machine). Anything else is listed under "To look at" in the report, for a person to
  read.
- **Screenshots are evidence, not baselines.** The artifacts `vminstall-out-*` hold a screenshot of
  the greeter, the desktop, each window the keys open, the lock screen and every page of the
  installer (`session/`, `installer-pages/`). Look at them to see a theme change.
- Run the parts that need no machine with `python3 tests/test_vm_lib.py` and
  `python3 tests/test_vm_session.py`.

## Checking your work

- `mise run verify` runs the quick pipeline stages (lint, secrets, sast, deps, tests, docs, tools)
  in the same Wolfi container as GitHub, on a clean checkout. Run it before pushing.
- The pipeline is the same on every platform: one script per stage in `ci/stages/`, started with
  `ci/run.sh STAGE`. The workflow files only order the stages. See
  `docs/src/content/docs/build/pipeline.md`.

## Names

- The image is `quarkos`, a rolling release. The version is `YYYYMMDD.N`; the tags are the version
  and `stable` (the one machines follow). A release is a git tag `YYYYMMDD.N` on main, cut by a
  person with `mise run release`; a push to main never releases.
- The VPN clients (NetBird, Twingate) and the 1Password CLI are in the image, taken from their
  developers like the other tools that Fedora lacks (`build_files/tools/*.toml`). Developer tools
  you install yourself come from mise.
