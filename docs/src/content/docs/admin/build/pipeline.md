---
title: "The pipeline: build, test, release"
description: "One pipeline made of stage scripts that run the same on GitHub and on your machine: which tools check what, what stops a release, how Fedora and tool updates are noticed."
sidebar:
  order: 33
---

The image is built, tested and released by GitHub Actions and published as **`ghcr.io/htcosta/quarkos-tst`**. A machine installed from quarkos follows the tag `stable` (`run0 bootc switch ghcr.io/htcosta/quarkos-tst:stable`, see [Updates](/guide/using/updates/)). How the image is named and numbered is under [Names and versions](#names-and-versions).

## The idea: the work is in scripts, the platform file only orders them

Every stage is **one script in `ci/stages/`**, and there is **one way to run it, everywhere**:

```
ci/run.sh STAGE        (mise run ci:STAGE does the same)
```

`ci/run.sh` installs what the stage needs (the Wolfi packages and the mise tools it lists at its top), then runs it. A GitHub job is nothing more than "start a Wolfi container, run `ci/run.sh <stage>`". The workflow file only says **in which order** the stages run and **what each may touch** (permissions, secrets), so moving to another platform later means writing that one file again, not the checks.

A red box in the run names the **stage**; the **job summary** of that stage lists every tool with its result, and ends with the command to reproduce it. Inside a stage every tool runs even when an earlier one failed, so one run shows everything that is wrong.

## The stages

| Stage | Tools | What stops the release |
|---|---|---|
| **lint** | hadolint (Containerfile), shellcheck, actionlint, zizmor (workflow security), yamllint, taplo (TOML), typos (spelling), gofmt, and the repository's own rules (comments are at most 100 characters wide; every workflow container is the Wolfi image pinned in `ci/wolfi-image`; the container policy is valid JSON) | any of them. Reports only, until they are clean: shfmt, golangci-lint, ruff, shellcheck on the programs without `.sh`, zizmor's lower findings |
| **secrets** | **betterleaks** on the git history and on the files, **xgrep**'s secret rules over every commit | a secret of medium or high confidence. Low confidence (the generic "key = value" rules, which hit the installer's demo mode and the tests) is only reported |
| **sast** | **xgrep**, built-in rules, no account, no upload | an ERROR-level finding. A false positive gets an inline `# nosemgrep: <rule> (why)` where it is |
| **deps** | **osv-scanner** (Go modules, the docs' lock file), **govulncheck** (only vulnerabilities whose function the code calls), **syft** + **grant** (SBOM of the source and its licences, reported) | CVSS 7 or more; a reachable Go vulnerability |
| **test-go**, **test-scripts**, **docs** | `go vet` and `go test`; `tests/test_scripts.sh` and the Python tests (`quarkos-vpn`, `fetch-tools`); the documentation site builds (no broken link) | a failure |
| **tools** | fetches the newest release of each command-line tool (`build_files/fetch-tools.py`, described in `build_files/tools/*.toml`), verifies it, and lays the files out as a tree that the image build copies in. See [Command-line tools](/admin/build/tools/) | a check fails: nothing unverified is used |
| **build** | buildah builds the image; the build runs `quarkos-audit --static` and `bootc container lint` and fails if a promised setting is missing. Pushes the **candidate** `:sha-<commit>` (a pull request builds and pushes nothing). The Fedora base's digest is stored in the image as a label | the build or its audit fails |
| **scan** | **syft** makes the SBOM of the candidate, **grype** reads that SBOM (accepted findings: `ci/policy/grype.yaml`), **grant** reports the licences. Every finding goes to the Security tab | a **critical** vulnerability with a fix; a **High** one with a fix in a **Fedora package**; the guards of the kernel exceptions (the kernel is not older than 6.7.12, `smc`, `rose` and `jfs` are still blocked). A vulnerability with no fix does not stop it |
| **audit** | the image's own audit, run on the image that was **pushed** | a failure |
| **posture** | **cnspec** on the repository's own settings (branch protection, secret scanning...) | nothing yet: a report, until its first results are read |
| **release** | only for a version tag cut on `main` (see [Cutting a release](#cutting-a-release)), only when everything above passed: **cosign** signs the candidate, the signature is checked the way a machine does, the SBOM is attached as a signed attestation, **then** the version tag and `stable` are set on it and the GitHub release is published | no signing key; a signature that does not verify |

The tag `stable` therefore never points at an image that was not tested and signed. A push to `main` builds, scans and audits the image as a candidate (`sha-<commit>`) and releases nothing. The quick stages run at once (a few minutes); `build` waits for them and for `tools`, so a lint error does not cost a 40 minute build.

Where the output goes: the job summary (a table per stage, the end of the log of a failed tool), annotations on the file and line for what a tool names, the **Security tab** (xgrep's SAST and secret findings, grype's image findings, one category each), and the **artifacts** of the run (`ci-out-<stage>`: the logs, the SBOMs, the SARIF and JSON reports).

## Cutting a release

`main` holds the next release; a release is **a git tag on a commit of `main`**, named with the version. Releases are weekly, and at once when a security problem is fixed.

```bash
mise run release              # shows the next version and what it contains
mise run release -- --push    # cuts the tag YYYYMMDD.N on main and pushes it
```

The script refuses unless you are on `main`, with nothing uncommitted and the same commit as `origin/main`. Pushing the tag starts the pipeline on it: the image is built **with that version** (in `os-release` and the labels), tested, scanned, audited, signed, and only then do the tags `<version>` and `stable` move to it and the GitHub release page appear. The release stage refuses a tag that is not on `main` and a version that already exists in the registry. Check that the pipeline of the commit on `main` is green before you cut the tag: the tag builds the commit again, on the packages of that moment.

## Names and versions

quarkos is a **rolling release**: there is no release number to move between, only newer builds. The Fedora release the packages come from is not part of the name or the version; when Fedora 46 is out the image is rebased on it and machines follow without a change.

| What | Standard |
|---|---|
| Image | `ghcr.io/<owner>/quarkos` (here `quarkos-tst` until the project moves to its permanent repository). The name has no desktop and no Fedora number in it |
| Version | `YYYYMMDD.N`, for example `20261217.0`: the UTC day of the build and a counter from 0 (a second release the same day is a fix that could not wait). The pipeline takes the next free number from the registry's tags |
| Tags | `<version>` (never moves; a version that exists is not released again), `stable` (the newest release, the one machines follow; it moves only when a release is made), `sha-<commit>` (a candidate that is built and scanned but not released) |
| Inside the image | `/usr/lib/os-release`: `NAME="quarkos"`, `PRETTY_NAME="quarkos"`, `IMAGE_ID=quarkos`, `IMAGE_VERSION` and `BUILD_ID` set to the version. `VERSION_ID` stays the Fedora release the packages come from, because vulnerability feeds and package tools read it (the MOTD scan, grype); it is not shown as the version of quarkos. The image labels carry `org.opencontainers.image.title`, `.version`, `.created`, `.revision`, `.source` and the base image's name and digest; `bootc status` shows the version |
| Git tag and release page | the version, for example `20261217.0`: cutting the tag is what makes the release |
| Files | `quarkos-<version>.oci.tar` and `quarkos-installer-<version>.iso`. A local build is `dev-<commit>` (for example `quarkos-dev-88d8706f.oci.tar`): not a release, and says so |

## Tools and versions

The tools are pinned **exactly** in `mise.toml`, with checksums in `mise.lock`, and installed inside the stage's container by `ci/bootstrap.sh` (mise itself is downloaded at a pinned version with a pinned checksum). The same files pin the same tools on your machine. Each stage lists only the tools it uses, and the GitHub runs keep them in a cache keyed on `mise.lock`.

| Area | Tools |
|---|---|
| Secrets and code | betterleaks, xgrep |
| Vulnerabilities and licences | osv-scanner, govulncheck, syft, grype, grant |
| Posture | cnspec |
| Signing | cosign **2.5.3**, on purpose not the newest: cosign 3 stores the signature in a form that podman and bootc (containers/image) do not read, so a machine with the quarkos policy would refuse the image. The signature was tested against `policy.json` with both versions |
| Linters | hadolint, shellcheck, shfmt, actionlint, zizmor, golangci-lint, ruff, yamllint, taplo, typos |
| Build and test | go, node, pnpm, gh, jq, lefthook; buildah and skopeo come from Wolfi's packages (they need system privileges) |

All containers are **Wolfi** (`cgr.dev/chainguard/wolfi-base`, pinned by digest in `ci/wolfi-image`; lint fails if a workflow uses another one). GitHub's runners are Ubuntu virtual machines of which only the kernel and the disk are used. The jobs that build or open an image are privileged and keep the image storage on the VM's second disk (`/mnt`); nothing else of the host is mounted.

## Noticing what changes

| Workflow | When | What it does |
|---|---|---|
| **base-watch** | every day | asks Fedora's release system whether a Fedora release newer than the one in the Containerfile is out, and opens an issue when it is, which GitHub mails to you: moving to a new release is a decision. A release counts only when Bodhi says it is `current`: `fedora-bootc:46` is built every day from the development branch long before Fedora 46 is released, and does not count. A new build of the base image starts nothing: the release takes the base that is current when it is cut |
| **tools-watch** | weekly | lists the pipeline tools in `mise.toml` that have a newer version, in one issue (cosign is left out on purpose, see below). It does not look at the command-line tools of the image: those are fetched at their newest release on every build |
| **Dependabot** | weekly, 7-day cooldown | Go modules of `control/` and `installer/`, the docs' npm packages, the actions (including the local action in `.github/actions`); grouped |
| **pipeline** | every Monday as well | builds and tests `main` on the current Fedora packages, so that the weekly release can be cut when it is green. It releases nothing |

Dependabot's alerts and security updates, dependency review on pull requests, CodeQL, secret scanning with push protection and private vulnerability reporting are on as well (`SECURITY.md`).

## Signing

The key pair is cosign (EC P-256). The public key is in the image (`/etc/pki/containers/quarkos-cosign.pub`, `system_files/etc/pki/containers/quarkos-cosign.pub` in the repository); the private key and its password are the repository secrets `COSIGN_PRIVATE_KEY` and `COSIGN_PASSWORD`. What a machine enforces is in `/etc/containers/policy.json`, see the hardening inventory, J1 and J2.

## Checking on your own machine, before a push

| Command | What it does | Time |
|---|---|---|
| `mise run verify` | the quick stages (lint, secrets, sast, deps, test-go, test-scripts, docs, tools), each in the pipeline's Wolfi container on a clean checkout | about 5 minutes the first time (the tools download once into `~/.cache/quarkos-ci/mise`), about 3 after |
| `mise run verify:image` | builds the image from a clean checkout, then the scan stage on it (syft, grype, grant) | about 15 minutes |
| `mise run ci:<stage>` | one stage, with this machine's tools, without the container | |

Three things make it match GitHub: the stages run in **the same Wolfi container**, on **a clean checkout of your tracked files** (a clone of `HEAD` with your edits to tracked files laid over it, so a file you forgot to `git add`, or an empty folder that git does not keep, is missing here as it would be on GitHub), and with **the same tool versions**. On a machine with its own podman set-up `PODMAN` overrides the command, and `QUARKOS_CI_TMP` is a folder with 10 GB free for the checkout and the image archive.

## Why the Security tab shows more than the gate stops

The Security tab receives **every** finding of the image scan, the gate only the ones that can be acted on. The scan reads the SBOM that syft writes, which sees more inside the Go binaries than grype's own image scan does (201 findings against 111 for the same image; the extra 70 are the same kind: Go libraries inside Fedora's `grype`, `restic`, `podman`, `skopeo` and `betterleaks`). The first published image had 173 by the older scan: 99 are Go libraries inside the binaries of Fedora's `restic`, `grype` and `betterleaks`, 67 were matches of old kernel CVEs by version number, 7 were Fedora packages. The scan stage prints the same numbers by severity, by fix and by kind.
Each of the 67 kernel matches was reviewed: 60 do not apply to this kernel and are listed with the reason in `ci/policy/grype.yaml`, 7 are real or open and stay visible ([Kernel findings of the image scan](/admin/hardening/kernel-findings/)).

## Known findings that the gate accepts

`ci/policy/grype.yaml` lists the findings the gate accepts, each with the reason and the way out. The first scan of the image found 10 critical vulnerabilities with a fix, all Go libraries inside Fedora's `grype`, `betterleaks` and `restic`; they were listed until those three tools came from their upstream releases (see [Command-line tools](/admin/build/tools/)), which removed most of them (grype's Go-library findings went from 94 to 12, restic's from 32 to 10) and made those lines obsolete.
The upstream releases bring their own: **age 1.4.0** was built with Go 1.27.0, and two Critical findings in the Go standard library (GO-2026-6612, GO-2026-6604) are listed for `age`, `age-keygen` and `age-inspect`. `govulncheck -mode=binary` reports `age` and `age-keygen` as not affected (the vulnerable code is not called); the fix is the next age release. The lines are reviewed no later than 2027-01-15.

**A line that is no longer needed is reported.** Every scan lists the lines of the file that matched nothing in the image (`ci/policy/grype-stale.py`, in the scan stage's summary as `grype-stale-rules`): the package was updated, or the finding is gone. It is a report and never a failure; delete the lines it names.

## Not done yet

- No boot test of the built image in a virtual machine (the bootrig rig runs by hand, see [Testing](/admin/build/testing/)).
- Branch protection (a required pipeline before a merge) is not set: the project pushes to `main` directly.
- Linters that report and do not gate yet: shfmt, golangci-lint, ruff, shellcheck on the programs without `.sh`.
- cnspec cannot assess the image itself (it does not know the distribution `quarkos`); it runs on the repository's settings.
