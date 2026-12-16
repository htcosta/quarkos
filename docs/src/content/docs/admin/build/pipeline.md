---
title: "The pipeline: build, test, release"
description: "How GitHub Actions builds, tests and releases the quarkos image, what stops a release, and the security features that are switched on."
sidebar:
  order: 33
---

The image is built, tested and released by GitHub Actions (`.github/workflows/pipeline.yml`), and published as **`ghcr.io/htcosta/quarkos-tst`**. A machine installed from quarkos follows the tag `sway` (`run0 bootc switch ghcr.io/htcosta/quarkos-tst:sway`, see [Updates](/guide/using/updates/)).

## The stages

| Stage | What it does | Stops the release when |
|---|---|---|
| **lint** | `actionlint` on the workflows, `shellcheck` on `build_files/*.sh`, `gofmt`, the container policy is valid JSON, **gitleaks** on the whole history | any of them fails; a secret anywhere in the history |
| **test-go** | `go vet` and `go test` for `control/` and `installer/`, and **osv-scanner** on the Go modules and the documentation lock file | a test fails; a dependency with a known vulnerability of CVSS 7 or more (lower ones are printed) |
| **test-scripts** | `tests/scripts.sh` (the shell scripts in `system_files`, against fake programs) and `tests/recipes_test.py` | a check fails |
| **docs** | the documentation site builds: no broken link, no missing page | the build fails |
| **build** | builds the image with buildah. The build itself runs the image audit (`quarkos-audit --static`) and `bootc container lint`, and fails if a promised setting is missing. Pushes the **candidate** `:sha-<commit>`; a pull request builds and pushes nothing | the build or its audit fails |
| **image-gate** | **grype** on the pushed candidate (every finding goes to the Security tab), and `quarkos-audit --static` run again on what was pushed | a **critical** vulnerability that has a fix; a **High** one that has a fix in a **Fedora package** (the fix is a newer package, which the next build brings in); an audit failure. A vulnerability with no fix does not stop it |
| **release** | only on `main`, only when every stage above passed: signs the candidate with cosign, checks the signature the way a machine does, **then** moves `sway` and `v<date>-<commit>` to it and publishes a GitHub release with the digest, the check command and the changes | no signing key; the signature does not verify |

The tag `sway` therefore never points at an image that was not tested and signed. The pipeline also runs every Monday, to pick up the Fedora updates of the release in use, and by hand (`workflow_dispatch`).

## Where it runs

GitHub's runners are Ubuntu virtual machines, and only their kernel and disk are used: every stage runs inside a **Wolfi** container (Chainguard's glibc distribution, `cgr.dev/chainguard/wolfi-base`), with its tools installed from Wolfi packages. The build container is privileged (it builds a container image, and the build runs `rpm`, `dnf`, `depmod` and the audit as root) and keeps its image storage on the VM's second disk, `/mnt`, so that overlayfs works and the small root disk is not filled; nothing else of the host is mounted.

## Signing

The key pair is cosign (EC P-256). The public key is in the image (`/etc/pki/containers/quarkos-cosign.pub`, the file `system_files/etc/pki/containers/quarkos-cosign.pub` in the repository); the private key and its password are the repository secrets `COSIGN_PRIVATE_KEY` and `COSIGN_PASSWORD`. cosign **2.5.3** is pinned: cosign 3 writes a signature form that containers/image (podman, bootc) does not read. What a machine enforces is in `/etc/containers/policy.json`, see the hardening inventory, J1 and J2.

## Security features

| Feature | State |
|---|---|
| **Dependabot** version updates (`.github/dependabot.yml`): Go modules of `control/` and `installer/`, the documentation's npm packages, the actions used by the workflows; weekly, grouped | on. The base image in the Containerfile is left out on purpose: the next Fedora release is a decision, not an update |
| **Dependabot** alerts and security updates | on |
| **Dependency review** on pull requests (`dependency-review.yml`) | refuses a change that brings in a high or critical vulnerability |
| **Code scanning** (CodeQL, default setup) for Go, Python and the workflows | on |
| **Secret scanning** with push protection, and the extra patterns | on; plus gitleaks in the pipeline, with `.gitleaks.toml` for one made-up value |
| **Private vulnerability reporting** and `SECURITY.md` | on |
| **grype** on the image | in the pipeline (image-gate) |

## Checking on your own machine, before a push

The first runs on GitHub failed on things a laptop would have shown: a folder that git does not keep (empty directories), a tool that the Wolfi container lacks (`libstdc++`, `jq`, a UTF-8 locale) and a vulnerability scan of the finished image. So every stage is a script in `tests/ci/`, and the pipeline only calls those scripts: the same file runs on GitHub and here.

| Command | What it does | Time |
|---|---|---|
| `mise run verify` | lint (actionlint, zizmor, shellcheck, gofmt, the container policy, gitleaks), the Go tests, the shell-script and recipe tests, the documentation build, osv-scanner on the dependencies, xgrep (code) and hadolint (Containerfile) | about 4 minutes |
| `mise run verify:image` | builds the image from a clean checkout, then grype with `.grype.yaml`, and cnspec as a report (cnspec does not know the distribution "quarkos" yet, so it only says so) | about 15 minutes |
| `mise run verify:lint`, `verify:go`, `verify:scripts`, `verify:docs`, `verify:deps`, `verify:code` | one stage | |

Three things make it match GitHub: the stages run in **the same Wolfi container** (pinned by digest in `tests/ci/wolfi-image`; the workflows use the same digest, and lint fails if they differ); they run on **a clean checkout of your tracked files** (a clone of `HEAD` with your edits to tracked files laid over it), so a file you forgot to `git add` is missing here as it would be on GitHub; and the scanners are the same versions (pinned in `mise.toml`).
On a machine with its own podman set-up, `PODMAN` overrides the command (`PODMAN="sudo podman --root ... --runroot ..."`), and `QUARKOS_CI_TMP` is a folder with 10 GB free for the checkout and the image archive.

The scanners: **grype** (the image), **osv-scanner** (the Go modules and the documentation lock file), **gitleaks** (secrets in the history), **zizmor** (security problems in the workflows), **xgrep** (a Semgrep-compatible code scanner from Mondoo, built-in rules, no account and no upload; a HIGH or CRITICAL finding fails, a false positive gets an inline `# nosemgrep: <rule>`), **hadolint** and **shellcheck**, and **cnspec** for a report on the built image.
The actions in the workflows are pinned by commit hash (the version tag is in a comment, and Dependabot updates both).

## Why the Security tab shows more than the gate stops

The Security tab receives **every** finding (about 170 on the first published image), the gate only the ones that can be acted on. Of those 170: 99 are Go libraries inside the binaries of Fedora's `restic`, `grype` and `betterleaks` (the section below), 67 are matches of old kernel CVEs by version number, and 7 are Fedora packages. `image-gate.sh` prints the same numbers by severity, by fix and by kind.
The kernel matches come from the version range that the vulnerability database gives for each old CVE, not from a fix that is missing. Each of the 67 was reviewed: 60 do not apply to this kernel and are listed with the reason in `.grype.yaml`, 7 are real or open and stay visible ([Kernel findings of the image scan](/admin/hardening/kernel-findings/)).

## Known findings that the gate accepts

The first scan of the image found **10 critical vulnerabilities that have a fix**, all in Go libraries inside three Fedora packages: `grype` and `betterleaks` (the MOTD scans) and `restic` (the Backup section). Fedora builds them with older library versions than the fixes need (Fedora has grype 0.105.0, the upstream release is 0.122), so the fix comes with a Fedora update. One of them (the brotli library, GO-2026-6888) is on the list of vulnerabilities known to be exploited.
They are listed one by one, with the file and the fixed version, in `.grype.yaml`; the gate still stops the release on any other critical vulnerability that has a fix. The weekly run picks up Fedora's updates, and the lines are deleted when the packages are updated.
The way out that does not wait for Fedora is the upstream release of each tool, pinned with a checksum the way starship and Yazi are; that is a decision about where those tools come from, and it is not made yet.

## Not done yet

- No boot test of the built image in a virtual machine (the bootrig rig runs by hand, see [Testing](/admin/build/testing/)).
- Branch protection (a required pipeline before a merge) is not set: the project pushes to `main` directly.
- Fedora's packages that a scan finds without a fix are reported and not blocked.
