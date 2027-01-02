# Instructions for AI agents (and people) working in this repository

Read this before changing anything. It is short on purpose.

## Writing rules

- **Comments are at most 100 characters wide.** Wrap a longer comment onto the next line, and
  move a comment that trails code onto its own line above it. This applies to every comment in every
  kind of file (shell, Containerfile, YAML, TOML, Python, Go, SELinux policy, JSONC, JavaScript, CSS,
  XML and configuration files). The lint stage checks it (`ci/policy/comment-style.py`). Code and strings are not comments: do not reflow them
  only to fix their width. The generated files get the same rule from the generators
  (`scripts/wrapcomments.py`), so change the generator, not the output.
- **No em-dashes** in chat, comments, commit messages or documentation. Use commas, colons or
  periods. The lint stage fails on one in a tracked file.
- **Comments are plain sentences.** No separator lines or banners (a line of dashes or equal signs,
  or a title between two of them), no ASCII art, no decoration: a part of a long file is named by
  one ordinary comment line above it. Use the same style in every kind of file. The lint stage
  rejects a banner too.
- **Comments say why, not what**, and only what is true today. When the thing a comment describes
  changes, change the comment in the same commit.
- Documentation is in `docs/src/content/docs`. A change of behavior is documented in the same
  commit: search all the pages that cover the subject, not only the obvious one.

## Commits

- **Use Conventional Commits** for commit messages, pull request titles and the title of a merge
  commit: `type(scope): subject`, for example `fix(addons): clear a failed state after removal`.
  Types: `feat`, `fix`, `docs`, `refactor`, `test`, `build`, `ci`, `chore`. The scope is optional.
  Mark a breaking change with `!` and explain it in a `BREAKING CHANGE:` footer.
- Keep messages plain: a short subject in the imperative, and a body only when the why is not
  obvious. **No AI attribution lines** (no `Co-Authored-By`, no session links).
- Never commit `ci-out/` or `tools-out/` (they are in `.gitignore`), tokens, private keys or
  signing material.

## Tests

- Tests are in `tests/`, and every file there starts with `test_` (`test_scripts.sh`,
  `test_fetch_tools.py`, `test_addons.py`). A test of a new program is a new `test_*` file, started by
  the `test-scripts` stage (`ci/stages/test-scripts.sh`); Go tests sit next to their code
  (`*_test.go`).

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
- Sensitive software that not everybody uses (the VPN clients NetBird, Twingate and Tailscale, the
  1Password app, the password manager CLIs of 1Password, Bitwarden and Proton Pass) is an add-on in
  `system_files/usr/share/quarkos/addons`, taken from the developer and installed on the machine by
  `quarkos addons`, not in the image. So are the fonts for scripts beyond Latin, Greek and Cyrillic
  (`extra-fonts`, Fedora's packages). Developer tools you install yourself come from mise.
