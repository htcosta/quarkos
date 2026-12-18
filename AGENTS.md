# Instructions for AI agents (and people) working in this repository

Read this before changing anything. It is short on purpose.

## Writing rules

- **Comments are at most 100 characters wide.** Wrap a longer comment onto the next line, and
  move a comment that trails code onto its own line above it. This applies to every comment in every
  kind of file (shell, Containerfile, YAML, TOML, Python, Go, configuration files). The lint stage
  checks it (`ci/policy/comment-width.py`). Code and strings are not comments: do not reflow them
  only to fix their width. The generated files get the same rule from the generators
  (`design/wrapcomments.py`), so change the generator, not the output.
- **No em-dashes** in chat, comments, commit messages or documentation. Use commas, colons or
  periods.
- **Comments say why, not what**, and only what is true today. When the thing a comment describes
  changes, change the comment in the same commit.
- Documentation is in `docs/src/content/docs`. A change of behavior is documented in the same
  commit: search all the pages that cover the subject, not only the obvious one.

## Commits

- Commit messages are plain: a short subject line in the imperative, and a body only when the why
  is not obvious. **No AI attribution lines** (no `Co-Authored-By`, no session links).
- Never commit `ci-out/` or `tools-out/` (they are in `.gitignore`), tokens, private keys or
  signing material.

## Checking your work

- `mise run verify` runs the quick pipeline stages (lint, secrets, sast, deps, tests, docs, tools)
  in the same Wolfi container as GitHub, on a clean checkout. Run it before pushing.
- The pipeline is the same on every platform: one script per stage in `ci/stages/`, started with
  `ci/run.sh STAGE`. The workflow files only order the stages. See
  `docs/src/content/docs/admin/build/pipeline.md`.

## Names

- The image is `quarkos`, a rolling release. The version is `YYYYMMDD.N`; the tags are the version
  and `stable` (the one machines follow). A release is a git tag `YYYYMMDD.N` on main, cut by a
  person with `mise run release`; a push to main never releases. Neither the desktop (sway) nor the
  Fedora release goes into the image name or the version. Program names such as
  `quarkos-sway-session` are not image names.
- The VPN clients (NetBird, Twingate) and the 1Password CLI are in the image, taken from their
  developers like the other tools that Fedora lacks (`build_files/tools/*.toml`). Developer tools
  you install yourself come from mise.
