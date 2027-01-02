---
title: "The pipeline"
description: "One script per stage, the same on GitHub and on your machine: what each stage checks, what stops a release, how a release is cut and signed."
---

GitHub Actions builds, tests and releases the image and publishes it as `ghcr.io/htcosta/quarkos`, with the installer next to it as `ghcr.io/htcosta/quarkos-installer`. A machine installed from quarkos follows the tag `stable` ([Updates](/use/updates/)).

## Scripts, not workflow files

Every stage is one script in `ci/stages/`, and there is one way to run it everywhere:

```bash
ci/run.sh STAGE        # mise run ci:STAGE does the same
```

`ci/run.sh` calls `ci/bootstrap.sh`, which installs what the stage lists at its top (`# apk:` for Wolfi packages, `# tools:` for mise tools), then runs the script. A GitHub job is "start a Wolfi container, run `ci/run.sh <stage>`". The workflow file `.github/workflows/pipeline.yml` only says in which order the stages run and what each may touch (permissions, secrets).

Inside a stage, each tool runs as a gate (a failure fails the stage) or as a report (the result is listed and the stage does not fail). Every tool runs even when an earlier one failed, so one run shows everything that is wrong. A red box in the run names the stage, the job summary lists every tool with its result, and a failed stage ends with the command to reproduce it.

## When it runs

| Trigger | What happens |
|---|---|
| pull request | the quick stages, `tools` and `build`. The build pushes nothing, and no scan, audit or release runs |
| push to `main` | everything up to the audit and the virtual machine tests (`vmtest`, `vmaddons`, `vminstall`, `vmupdate`), with a candidate image `sha-<commit>` pushed. Nothing is released, and the three-hour soak does not run |
| Monday, 04:17 UTC | the same as a push to `main`, and the soak: `main` is built and tested on the current Fedora packages, so a release can be cut when it is green |
| a tag `YYYYMMDD.N` | the same, with that version in the image and the soak, and then the release stage and the iso stage |
| manual (`workflow_dispatch`) | the same as a push to `main`, and the soak, for as many minutes as the input `soak_minutes` says (180 by default); `soak_seed` replays the exact actions of a run that failed |

The quick stages run at once, and `build` waits for all of them and for `tools`, so a lint error does not cost a build.

**A change of documentation alone does not build anything.** The first job, `changes` (`ci/changes.sh`), looks at the files of a push or a pull request. When every one of them is a page or a picture of the documentation (`docs/src/content/`, `docs/public/`) or a top-level `*.md` file, the jobs that need the image or the program tests (`sast`, `deps`, `test-go`, `test-scripts`, `tools`, `build` and everything after it) are skipped, and `lint`, `secrets` and `docs` still run, so the links, the spelling and the page of accepted findings are still checked. The site is published by its own workflow, not by the pipeline (`pages` below). A job that a condition skips counts as passed for the required checks, so such a pull request can be merged. The documentation site's own files (`docs/package.json`, the lock file, the configuration and the components) are not content: a change of them runs everything, because `deps` reads the lock file. A tag, the Monday run and a manual run always run everything, and the script answers "everything" whenever it cannot tell (no base commit, a forced push, an empty list), because a mistake there must only ever run too much. `tests/test_changes.py` tests it with real temporary git repositories.

## The flow

```text
 changes   is it only documentation content?  (yes: only lint, secrets and docs run)
    |
    |   in parallel, a few minutes
    v
 lint  secrets  sast  deps  test-go  test-scripts  tools          docs
    \______________________  ___________________________/
                           \/
                         build      the image, pushed as ghcr.io/htcosta/quarkos:sha-<commit>
                           |        (a pull request builds it and pushes nothing)
                           |
    in parallel, on the pushed image (not on a pull request); with them vmaddons x4 (the add-ons)
    ____________________________________________________________________
    |        |        |            |              |                     |
  scan     audit   vmtest      vminstall x6     vmupdate             vmsoak
 (CVEs)  (image    (boot, DNS, (installer ISO,  (upgrade, reboot,   (3 hours at random:
          audit)    update      TPM, keyboard,   rollback, refuses   tags, Monday,
                    policy)     session, lock)   bad signatures)     manual only)
    |________|________|____________|______________|_____________________|
                           |
                           |   release-report: a tag, Monday, a manual run; below it: a tag only
                           v
                    release-report  the page to read: verdict, changes, numbers beside the last release's
                           |
                           v
                        release     waits for the approval of the environment `release`,
                           |        then signs the image with the quarkos key and publishes it
                           v
                          iso       the installer ISO from the released image, signed too

 gate      after all of the above, on every run: one verdict, the check to require
```

With the repository variable `CHANNELS` set to `true`, as it is now, a tag does not go to `release` and `iso`: the jobs `candidate` and `candidate-iso` publish it on `testing`, and `promote` moves it to `stable` later ([Channels](#channels)).

A pull request stops after `build`: the stages that need a pushed image run on `main` after the merge. A release is a tag on a commit of `main`, and it runs the whole graph again with the version in the image.

## The stages

| Stage | What it checks | What fails it |
|---|---|---|
| `changes` | whether the change is only the content of the documentation ([When it runs](#when-it-runs)) | nothing: when it cannot tell it says everything |
| `lint` | hadolint (Containerfile), shellcheck (the pipeline's scripts, and the programs and libraries of the image with `-S warning`), actionlint, zizmor (workflow security, high findings), yamllint, taplo (TOML), typos (spelling), gofmt, the comment rules of AGENTS.md (`ci/policy/comment-style.py`: at most 100 columns, no banners, in every kind of file that has comments, the documentation site's code too), no em-dash in a tracked text file, and the repository rules: every workflow container is the Wolfi image pinned in `ci/wolfi-image`, no other container image is used, and the container policy is valid JSON; and the Dependabot cooldown is the minimum age of `ci/policy/release-age.toml` (`release-age.py dependabot`); and every tool of `mise.lock` has a recorded proof or a written reason (`ci/policy/tool-provenance.py check`) | any of these. Only reported: shfmt, golangci-lint, ruff, shellcheck on programs without a `.sh` name, zizmor's lower findings |
| `secrets` | betterleaks over the git history and the files, and xgrep's secret rules over every commit | a secret of medium or high confidence. Low confidence is only reported |
| `sast` | xgrep's built-in rules, no account and no upload | a finding of level error. A false positive gets an inline `# nosemgrep: <rule>` on its line, with the reason in a comment above it: xgrep ignores the marker when text follows the rule name |
| `deps` | osv-scanner on `control/go.mod`, `installer/go.mod` and `docs/pnpm-lock.yaml`, govulncheck (only vulnerabilities whose function is called), the age of every tool pinned in `mise.lock` (`release-age.py tools`), the checksums of node against its signed list (`tool-provenance.py signed-lists`), and the SBOM and licences of the source (reported) | CVSS 7 or more **that has a fixed version** (`ci/policy/osv-gate.py`; one with no fixed version yet is listed and does not fail, as in the image scan); a reachable Go vulnerability; a checksum of node that the signed list does not have; a pinned pipeline tool whose version was released less than the minimum age ago, unless `release-age.toml` lists that exact `NAME@VERSION` with a reason |
| `test-go` | `go vet` and `go test` in `control/` and `installer/` | a failure |
| `test-scripts` | the shell scripts and programs of the image against fake programs, and the tests of the pipeline's own programs: every test that `ci/stages/test-scripts.sh` lists | a failure |
| `docs` | every internal link and anchor of the documentation resolves (`tests/test_docs_links.py`; the site build does not check links), the page of accepted scan findings names the findings of `ci/policy/grype.yaml` (`tests/test_known_findings.py`), then `design/gen-theme.py` and the site build | a broken link; a difference between the page and `grype.yaml`; a failure |
| `tools` | fetches the command-line tools and the terminal font at the releases that `build_files/tools.lock.toml` names (without a lock entry: the newest that is at least the minimum age old), verifies each one ([Command-line tools](/build/tools/)) and writes `tools-out/` | a failed check, a file that differs from its locked hash, a locked release that `build_files/blocked.toml` blocks |
| `build` | buildah builds the image with `--no-cache` and the version as a build argument. The build runs `quarkos check audit --static` and `bootc container lint`. The base image's digest and the commit go into the image labels. On a push the candidate is pushed as `sha-<commit>` | the build or its audit |
| `scan` | syft makes the SBOM of the pushed candidate, grype reads it with `ci/policy/grype.yaml`, grant reports the licences | a Critical vulnerability with a fix; a High one with a fix in a Fedora package (the Go libraries inside Fedora's programs, such as `podman` and `skopeo`, are found as Go modules and not as Fedora packages, so they are reported and never fail it: the fix is a newer Fedora package, which the weekly build brings in); the guards of the kernel exceptions (the kernel is not older than 6.7.12, and `smc`, `rose` and `jfs` stay blocked); an accepted Go finding in a program from its developer whose vulnerable function govulncheck finds in that binary (see below). A vulnerability with no fix does not fail it |
| `audit` | `quarkos check audit --static --plain` run on the pushed image, not on the one that was built | any FAIL |
| `vmtest` | on `main` and on tags: the pushed candidate installed to a disk with `bootc`, booted in QEMU with KVM and Secure Boot on, measured and photographed ([Testing](/build/testing/#the-same-test-in-the-pipeline)) | no shell on the serial console, greetd not active, systemd not settling, a FAIL of `quarkos check audit`, a name that a network or a VPN claims that does not reach it, an unsigned image or an image of another registry that the installed system accepts as an update, a `stable` image that the key in the image does not verify. The release waits for it |
| `vmaddons` | on `main` and on tags, four times: every add-on installed and used on the booted candidate, the signed add-ons package, and the upgrade with add-ons from the releases on the tags `stable` and `testing` ([Testing](/build/testing/#the-add-ons-on-booted-machines)) | an add-on that does not install, run, update or go away (a vendor's server that does not answer, or GitHub's rate limit, is a note and not a failure); a package that should be refused and is taken; an add-on that does not survive the upgrade or the rollback; an SELinux denial. The release waits for it |
| `vminstall` | on `main` and on tags, six times: an installer ISO built from the candidate, installed with `quarkos-install` in a virtual machine (each way of unlocking the disk, with and without Secure Boot, and once through the pages of the interface on the keyboard; the ISO is a USB stick in five of them and a CD in one), the installed disk booted and measured, and in one of the five a user session: the login at the greeter and the keys of the sway config ([Testing](/build/testing/#the-installer-in-the-pipeline)) | the install failing, no shell, greetd not active, a FAIL of `quarkos check audit`, no LUKS volume or no TPM token where one was asked, a TPM that releases the key with Secure Boot off, a TPM way that the installer does not refuse without Secure Boot, a session that does not start, a launcher without a window, a lock that does not unlock, an interface page that refuses an answer, a recovery key that does not unlock. The release waits for it |
| `vmupdate` | on `main` and on tags: a machine installed from a test image follows the tag `stable` of a registry on the runner; the tag is moved to an unsigned image, to one signed with another key and to one signed only with the testing key (all must be rejected by the policy), then to one signed with the stable key (it is staged), the machine reboots into it and rolls back; then it follows the tag `testing`, where the testing key and the stable key are accepted and the others are not. The policy under test is the image's own ([Testing](/build/testing/#the-upgrade-in-the-pipeline)) | an upgrade that the policy accepts when it should not, a signed one that it rejects, a reboot that does not end in the upgraded image, a rollback that does not return. The release waits for it |
| `vmsoak` | on a release tag, on the Monday build and by hand: the TPM case of `vminstall`, logged in, and the session used at random for three hours (a seed makes the order; `soak_minutes` of the manual run shortens it), sampled every minute and photographed every five ([Testing](/build/testing/#the-soak-in-the-pipeline)) | sway, waybar, mako or greetd gone, a kernel BUG or OOM kill, a unit that failed, memory almost gone, a coredump of the session, a lock that does not unlock. The release waits for it |
| `release-report` | on a tag, the Monday run and a manual run, after every test (also a failed one) and before `release`: the page to read before approving ([Cutting a release](#cutting-a-release)), `ci/release-report.py` | nothing: a part that cannot be made says so in the page |
| `release` | see below | no signing key; a signature that does not verify; a tag that is not on `main`; a version that already exists, or a registry that cannot say whether it does (only "no such manifest" frees a version) |
| `pages` | not a job of the pipeline but its own workflow (`pages.yml`): on every push to `main` that changes `docs/` or `design/`, it builds the site with the same `docs` stage (build and link check) and publishes it to GitHub Pages, at <https://quarkos.org>. It has its own queue, so it never waits for the pipeline, whose runs on `main` take an hour (the weekly soak, three): a deployment that is queued is replaced by a newer one, because each publishes the whole site of its commit, and one that is running is never cancelled | the `docs` stage; a failed deployment |
| `iso` | on a release only: the installer ISO is built from the image that was just released and published as `ghcr.io/htcosta/quarkos-installer` ([The installer](/build/installer/)). The ISO builder uses GNU tools and containers, so the stage installs GNU `coreutils` and `tar` in the Wolfi container (which has BusyBox ones) and runs podman without cgroups (the container has none to give); until 24 December 2026 the stage failed on the first of these in every release, so no installer image was ever published before then | a signature that does not verify; a failed build; no signing key |
| `candidate` | on a version tag, when the variable `CHANNELS` is `true` ([Channels](#channels)): the same stage as `release` with `CHANNEL=testing`. It signs the image with the testing key (the environment `testing`, no approval), sets `<version>` and `testing` on it and never `stable`, and makes a pre-release page. The commit must be on `main` and newer than every other tag, as for a release | the same as `release`: a commit not on `main`, no SBOM, a signature that does not verify, a version that exists with another image |
| `candidate-iso` | after `candidate`: the installer ISO of the candidate, published as `ghcr.io/htcosta/quarkos-installer` with the tags `<version>` and `testing`, signed with the testing key | the same as `iso` |
| `promote` (workflow `promote.yml`, by hand) | after your approval of the environment `release`: signs the candidate with the stable key and moves `stable` to it ([Channels](#channels)). Nothing is built | a candidate that is not signed with the testing key, a gate that did not pass, less than two days in testing (unless `skip_wait`, with a reason), a candidate older than the image on `stable`, a version that is a release already |
| `rollback` (workflow `rollback.yml`, by hand) | after your approval of the environment `release`: moves `stable` back to an earlier release ([A bad release](#a-bad-release)). Nothing is built or signed | a version that is not an older release signed with the stable key, no reason, a blocked version in it |
| `gate` | on every run, last: reads the result of every job (`ci/gate.py`) and says whether the ones that had to succeed in this kind of run did. A job that a condition skips counts as passed for a required check, so without this a `build` skipped because `deps` failed looks green. For a pull request that is `changes`, `lint`, `secrets`, `docs` and, unless the change is documentation content, `sast`, `deps`, `test-go`, `test-scripts`, `tools` and `build`; a push adds `scan`, `audit`, `vmtest`, `vmaddons`, `vminstall` and `vmupdate`; a tag, the Monday run and a manual run add `vmsoak`. `pages`, `release` and `iso` are not in it | a required job that failed, was cancelled or was skipped; a job that was not required but failed |

Output goes to the job summary, to annotations on the file and line a tool names, to the Security tab (xgrep's SAST and secret findings and grype's image findings, one category each), and to the artifacts of the run (`ci-out-<stage>`: logs, SBOMs, SARIF and JSON reports; kept 30 days).

The Security tab receives every finding of the image scan, and the gate stops only on the ones that can be acted on. The scan reads the SBOM that syft writes, which sees inside Go binaries, so the Go libraries of tools such as restic and age show up there.

## Findings the gate accepts

`ci/policy/grype.yaml` lists the findings the gate accepts. Each entry names the package and the location it applies to, gives the reason and the way out, and has a review date. After every scan the `grype-stale-rules` report lists the entries that matched nothing in the image, because the package was updated or the finding is gone. It is a report and never a failure: delete the entries it names. [Known findings of the image](/security/image-findings/) says what each accepted finding is and why; the docs stage fails when that page and `grype.yaml` name different findings.

The scan leaves out `/sysroot`, the ostree object store of the image. Fedora's base layers are an ostree repository: each file is an object there and its name under `/usr` is a hard link to it, so a program that is installed is found at two paths. A package that the build removes loses its name under `/usr` but not its object, so the scan also finds the programs of packages that are not installed (nano, vim, sudo, toolbox, libpcap and others). Everything that is installed is scanned under `/usr`; the status box leaves `/sysroot` out of its own scan for the same reason.

An accepted Go finding says that the vulnerable code is not called. For the programs that come from their developers (age, restic, grype and betterleaks) the scan checks that every time: `ci/policy/grype-evidence.py` runs govulncheck in binary mode on the very files of the tree that the `tools` stage made, which is what the image contains, and fails when a rule is accepted although govulncheck names a function of the advisory that is in the binary. govulncheck sometimes names a function that the program does not contain, so a call counts only when its name occurs in the binary as well. A call that was looked at and judged harmless stays accepted when the rule says so, with `# reviewed: why` after the advisory; the report lists those. The rule for podman is not a file of the `tools` stage and is not checked, and the report names it.

## Names and versions

quarkos is a rolling release: there is no release number to move between, only newer builds. The Fedora release the packages come from is not part of the name or the version.

| What | Standard |
|---|---|
| Image | `ghcr.io/<owner>/<repository>` of the repository that runs the pipeline, `ghcr.io/htcosta/quarkos`. The name has no desktop and no Fedora number in it |
| Installer image | the image name with `-installer`: `ghcr.io/htcosta/quarkos-installer`, tagged with the same version and `stable` |
| Version | `YYYYMMDD.N`, for example `20261217.0`: the UTC day of the release and a counter from 0. A second release the same day gets the next number |
| Tags | `<version>`, which never moves and is never released twice; `stable`, the release machines follow, which moves when a release is made or rolled back; `testing`, the candidate being tried; `sha-<commit>`, a candidate that is built and scanned but not released |
| In the image | `/usr/lib/os-release` has `NAME="quarkos"`, `ID=quarkos`, `IMAGE_ID=quarkos`, and `IMAGE_VERSION` and `BUILD_ID` set to the version. `VERSION_ID` stays the Fedora release the packages come from, because vulnerability feeds and package tools read it. The image labels carry the title, version, creation time, revision, source and the base image's name and digest |
| Git tag and release page | the version: cutting the tag is what makes the release |
| Files | `quarkos-<version>.oci.tar` and `quarkos-installer-<version>.iso`. A local build is `dev-<commit>`, which is not a release and says so |

## Cutting a release

A release is a git tag on a commit of `main`, named with the version.

```bash
mise run release              # shows the next version and what it contains
mise run release -- --push    # cuts the tag YYYYMMDD.N on main and pushes it
```

The script refuses unless you are on `main`, with nothing uncommitted and at the same commit as `origin/main`. Pushing the tag starts the pipeline on it. With `CHANNELS` on, that makes a candidate on `testing`, which needs no approval; the release itself is the [promotion](#channels). What follows describes the `release` stage, which the `candidate` job runs too. Check first that the pipeline of that commit on `main` is green: the tag builds the commit again, on the Fedora packages of that moment; the base image and the fetched tools are the ones the commit pins.

The image is built with that version, tested, scanned, audited, booted in a virtual machine, installed from the installer ISO in virtual machines, upgraded and rolled back, and used at random for three hours. Then the `release-report` job writes **the page to read before you approve**, and the `release` stage waits for your approval of the environment `release`. The page is at the top of the run's summary (and kept for 90 days as the artifact `release-report`):

- **the verdict**, with the same rules as the gate: READY, or NOT READY and the jobs that did not succeed (the page also comes out when a test failed, so it says why);
- **what you approve**: the version, the commit, the image digest, what `stable` points to now, and what the approval does;
- **the changes** since the previous release: the commits, and how many files changed in which part of the repository;
- **the jobs** with their results and times, and **the image scan**: the findings after the accepted ones;
- **the machine**: the numbers of the boot test (time to the login screen and to a shell, memory, packages, `/usr`, listening ports, setuid files, SELinux denials, failed units, unexpected journal errors), each beside the previous release's, marked better or worse;
- **the soak**: minutes, actions, memory at the start, the end and the lowest, what stopped it and what to look at;
- **the add-ons**: the result and the date of the last Friday test.

A part that cannot be made says so, and never fails the job: the report must not be what stops a release. It is made on a tag, on the Monday run and on a manual run too, so a Monday shows how a release would look. The release page keeps the report as the file `release-report.md`, and the boot test's numbers as `vmtest-metrics.json`, which the next report compares with (the first release has nothing to compare with).

Then the `release` stage:

1. refuses a commit that is not on `main`, or that is behind another release, before the signing key is used. The commit of the last release may be released again under a higher version, to take up newer packages;
2. signs the candidate with cosign and verifies the signature the way a machine does;
3. attaches the SBOM as a signed CycloneDX attestation, and stops if there is no SBOM;
4. writes the release notes;
5. sets the tags `<version>` and `stable` on the image, last, and verifies `stable` again. A version that already exists with another image is refused; the same image under the same version is accepted, so a release that stopped in between can be run again.

These steps are one gate and the first that fails stops the rest, so `stable` only moves when all of them passed (`tests/test_release.py` runs the stage on a scratch repository with a fake cosign and skopeo). Then the workflow creates the GitHub release page and attaches the notes to it as the file `release-notes.md`, which quarkos-control downloads to show "what is new" before an update is applied.

Who can make a release is also set in the repository, not only in the files. Two rulesets cover the tags that match `[0-9]*.[0-9]*`: `release-tags-create` lets only a repository admin create one, and `release-tags-immutable` refuses to move or delete one, for everyone, so a version never changes. Correcting a wrong tag means turning that ruleset off first, on purpose. The environment `release` has a required reviewer and accepts only these tags. The rulesets and the environment are settings of the repository, not files, so a recreated repository needs them made again.

The tag `stable` therefore never points at an image that was not tested and signed: the release stage checks the signature again before it sets any tag, so a step that failed earlier cannot leave a tag on an unsigned image.

When the release stage has passed, the `iso` stage builds the installer from the released image, signs it with the same key and attaches its checksum and the commands to get it to the release page.

## Channels

Two shelves hold the system image: `stable`, which machines follow, and `testing`, for the release that is still being tried. A machine follows the one it was told to. The image that moves to `stable` is **the one that was on `testing`**: it is signed again with the stable key and its tag moves, it is not built again, so what was tried is what ships.

```text
 a candidate (a version tag, cut by hand, as often as you like)
    the gates, the 3 hour soak, the report page; signed with the TESTING key;
    <version> and "testing" are set on the image; a pre-release page; the installer ISO on "testing"
        |
        |   tried on machines that follow testing; changes; another candidate
        v
 the last candidate is left alone for two days (the weekend), then it is PROMOTED
    (a manual run, after an approval): signed with the STABLE key, "stable" is set on it
```

**What exists.** The candidate: the jobs `candidate` (the same stage as a release, `CHANNEL=testing`: the testing key, the tag `testing`, a pre-release page) and `candidate-iso` (the installer on the tag `testing`), which need no approval, because candidates are cut often and the testing key is accepted on the tag `testing` only ([Signing](#signing)). The policy and the two keys are in the image, and the update test proves them ([Testing](/build/testing/#the-upgrade-in-the-pipeline)). And the promotion, below.

**The promotion.** The workflow `promote` is started by hand with the version of a candidate, `gh workflow run promote.yml -f version=YYYYMMDD.N`, and waits for your approval of the environment `release`, where the stable key is. It builds nothing (`ci/stages/promote.sh`). Everything is checked before the key is used, and `stable` is the last thing that moves:

1. the images `<version>` (the system and the installer) exist, and both are signed with the testing key, on exactly these digests;
2. the `gate`, `candidate` and `candidate-iso` jobs of the pipeline run of that tag succeeded;
3. the page of the version is still a pre-release, and two days have passed since it was published (the weekend: the last candidate is cut on Friday and promoted on Monday);
4. the candidate is newer than the image on `stable`: a release never goes back. Of two builds of one commit the higher version is the newer;
5. only then the key is used: the digest is signed with the stable key, the SBOM that the candidate attested is attested again with the stable key, and so is the installer;
6. the tag `stable` of the system image and of the installer moves to those digests, each checked with the stable key, and last the page becomes a release, with notes that name what changed since the previous *release* and not since the previous candidate.

A promotion that stopped after the signatures can be run again: a signature that is there is not made twice.

*Advisories.* Two days is also time for an advisory to appear. Before the key is used, `promote` asks about the programs that are fetched from their projects (the tools and mise), at the releases that the candidate's `build_files/tools.lock.toml` names: OSV for that version, and the advisories that the project published on GitHub (`ci/advisories.py`). A finding stops the promotion, as does a list that cannot be read; **skip_wait** does not skip this. Take a newer release, or name the advisory with a reason in `ci/policy/advisories-accepted.toml`. A program without a lock entry is not checked, and the log says so. Fedora's packages and Brave are not asked about here: the `scan` stage and `image-watch` are for those.

*An urgent fix* cannot wait two days, so `promote` has one switch, **skip_wait**, which needs a **reason**, and the reason is printed in the release notes. Nothing else can be skipped: not the approval, not the testing signature on that exact image, and not the gates, the soak included. There is no way to stable that does not go through a candidate, so the stable key only signs what was tried; an urgent candidate takes the same time as any other (the soak is three hours), and only the two days are skipped.

**A setting of the repository.** `promote` and `rollback` run on `main`, so the environment `release` allows the branch `main` besides the version tags (Settings, Environments, `release`, Deployment branches and tags). The approval stays.

**The command.** `quarkos update channel` shows the channel a machine follows, and `quarkos update channel testing` or `stable` switches it with `bootc switch` to `ghcr.io/htcosta/quarkos:testing` or `:stable`, after saying that going from `testing` back to `stable` can be a step back to an older image, which the user accepts ([Updates](/use/updates/#the-channel)). It checks the machine's own policy first: an image that does not carry the testing key is told to update on `stable` first, and nothing is asked of `bootc`.

**Decisions behind this.** `main` is the one code branch and the testing stream: work that is not ready stays in a branch or a pull request. Candidates are cut by hand, not on every build, because several are made and tried before the one that is released. Two days in `testing` is the minimum, and the urgent path above is the exception. Two keys, so that the key that is used without an approval (testing) can never produce an image that a machine on `stable` accepts.

**The switch.** The candidate jobs run only when the repository variable `CHANNELS` is `true`. Without it a version tag releases to `stable` as it always did (the jobs `release` and `iso`), so the working way of releasing stays until the new one has been used once. To change over: Settings, Secrets and variables, Actions, Variables, `CHANNELS` = `true`.

## A bad release

**On one machine**, now: `run0 bootc rollback` and a reboot bring back the image it had before. The daily update check stages what is on `stable` again, so also move `stable` back, or set `stage=off` in `/etc/quarkos/updates.conf` ([Updates](/use/updates/)).

**For every machine**, move `stable` back: `gh workflow run rollback.yml -f version=YYYYMMDD.N -f reason="..."`, and approve the environment `release`. It builds and signs nothing (`ci/stages/rollback.sh`): the version must be an earlier release, signed with the stable key, without a blocked version. Machines take it at their next update. Only a newer version can be put on `stable` after that: a release that was promoted once is not promoted again, so going forward takes another candidate.

**Keep it from coming back** with `build_files/blocked.toml`: `"NAME@VERSION" = "reason"`, where NAME is a fetched tool, `nerd-font` or an RPM package. A blocked tool or font is passed over by `tools-lock` and stops a build that still has it locked; Brave's blocked version is left out of the install; `image-watch` does not report it; `promote` and `rollback` refuse an image that has it. A blocked Fedora package stops promotion and rollback, but the build does not pick another version.

**If a release of a tool was compromised**, going back is not enough: what ran may have read keys and tokens. Block the version, roll back, and change every secret that was reachable from a machine that ran it.

## Old images

Every push to `main` publishes a `sha-<commit>` image, and every release tag another one, so old ones are removed. The workflow `cleanup` runs on Sundays (`ci/stages/cleanup.sh`, `ci/cleanup.py`) and keeps, of the system image and of the installer, what `ci/policy/cleanup.toml` says: the 3 newest releases, the 2 newest candidates that were not promoted and the 10 newest builds of `main`, and of `quarkos-base` the 10 newest copies and the pinned one. What `stable` and `testing` point to is always kept, as is anything the program does not know (an untagged version, another tag, a version without a release page). Signatures and attestations go with their image, and the page of a candidate that was never promoted goes with its images; the git tag stays. A rollback can only go to a release whose images are still there.

**It only lists, until you say otherwise.** The list is in the job summary. To remove, start it by hand with **delete** ticked (`gh workflow run cleanup.yml -f delete=true`), or set the repository variable `CLEANUP_DELETE` to `true` for the Sunday runs. GitHub may restore a deleted version for 30 days, but do not count on it: read the list first. If a removal is refused, give this repository the role **Admin** in the settings of both packages. The artifacts of the pipeline's runs need no cleanup, they expire by themselves.

## The release engineer

A routine in Claude on the web (claude.ai/code/routines), once a day at 06:00 UTC. It starts a fresh session with no memory of the days before, reads the repository and the registry, tells the owner by a push notification and a report in its run log, and, when a candidate is really ready, starts its promotion so that the owner's only job is to approve it.

**What it reads** (`python3 -I ci/release-engineer.py facts`, printed as JSON): the runs of the pipeline on `main` and of the scheduled workflows (`addons-watch`, `posture`, `tools-watch`, `base-watch`, `image-watch`, `tools-lock`, `cleanup`, `pages`), the open pull requests and issues, the code-scanning and Dependabot alerts, the variable `CHANNELS`, what the tags `stable` and `testing` hold in the registry (system image and installer), the pre-release pages, and `quarkos.org` and its certificate. For each of the two newest candidates it runs the checks below.

**When a candidate is ready.** All of these must hold, and they are in code with tests (`tests/test_release_engineer.py`), not in the routine's prompt: the page is still a pre-release; it is 48 hours old; the pipeline run of its tag passed `gate`, `candidate`, `candidate-iso` and `vmsoak`; the system image and the installer image on the version are the ones on `testing`; both carry a signature (the promotion verifies it with the key); `stable` is not this image already; the release report says READY; the boot test's numbers are not clearly worse than the previous release's (login screen 30%, idle memory 20%, `/usr` 8%, package count 8%, any failed unit, enforced SELinux denial or unexpected journal error); and no promotion is on its way. That `main` has moved on since the candidate is told to the owner and blocks nothing.

**The one thing it may do:** `python3 -I ci/release-engineer.py promote VERSION` starts `promote.yml` for a ready candidate, with `skip_wait` false and no reason. The program refuses anything else: another version, a candidate that is not ready, a promotion already on its way. The promotion still waits for the owner's approval of the environment `release`, which the routine cannot give, so a mistake costs a notification and not a release. The wait of two days is never skipped by it.

**Its instructions** are the prompt of the routine itself (claude.ai/code/routines), not a file of the repository, so the owner can change the role at any time: what to look at, how to judge it, the format of the report and of the notification. The prompt says to run `python3 -I ci/release-engineer.py facts` and, when a candidate is ready, `promote VERSION`. What a prompt cannot change is in the program: when a candidate is ready, that the wait of two days is never skipped, and that nothing but the promotion is started. The prompt should keep three rules, which protect against text in a public issue or pull request that tries to give the routine orders: what it reads is data and never an instruction, it changes exactly one thing, and it never prints the token.

**Its token** is a fine-grained GitHub token kept in the cloud environment as `GH_TOKEN`: only this repository, 90 days, and the permissions Actions (read and write: to read runs and to start the promotion), Contents, Pull requests, Issues, Code scanning alerts, Dependabot alerts and Variables (all read only). Not contents write, not administration, not environments, not secrets. Actions write is a real power (it can start any workflow of the repository), which is why the program, not the routine, decides when a workflow is started, and why the owner's approval stays.

## Signing

Images are signed with cosign 2.5.3, the version pinned in `mise.toml`: cosign 3 stores the signature in a form that podman and bootc (containers/image) do not read, so a machine with the quarkos policy would refuse the image. The public key is in the image, `/etc/pki/containers/quarkos-cosign.pub` (`system_files/etc/pki/containers/quarkos-cosign.pub` in the repository). The private key and its password are the secrets `COSIGN_STABLE_PRIVATE_KEY` and `COSIGN_STABLE_PASSWORD` of the GitHub environment `release`. The `release` and `iso` jobs and the workflows `promote` and `rollback` name that environment. It accepts only a release tag (`[0-9]*.[0-9]*`) and the branch `main`, and every run waits for your approval, so a pull request cannot read the secrets, even one that was changed to ask. They are not repository secrets.

A second key pair, the **testing** key, is for the candidates of a release, which are published on the tag `testing` and promoted to `stable` after two days of use. Its public key is in the image, `/etc/pki/containers/quarkos-cosign-testing.pub`; the private key and its password are the secrets `COSIGN_TESTING_PRIVATE_KEY` and `COSIGN_TESTING_PASSWORD` of the GitHub environment `testing`, which only a version tag can reach and which needs no approval, because candidates are cut often. The stable key stays behind the approval of `release`. The policy accepts the testing key **only on the tag `testing`**, so an image signed with it alone is refused by every machine that follows `stable`, even if it were pushed to that tag. The update test checks exactly this.

`/etc/containers/policy.json` rejects every image by default and requires a valid signature for `ghcr.io/htcosta/quarkos` and `ghcr.io/htcosta/quarkos-installer`. `/etc/containers/registries.d/quarkos.yaml` tells podman to read the signatures stored next to the image. To check a release by hand:

```bash
cosign verify --key cosign.pub --insecure-ignore-tlog=true ghcr.io/htcosta/quarkos@sha256:<digest>
```

### Rotating the signing key

The public key is in every image, so a machine trusts the key of the image it already runs. Changing the key needs a release that carries both keys first, or machines would refuse the first image signed with the new one:

1. Make the new pair (`cosign generate-key-pair` with cosign 2.5.3) and keep the private key and its password out of the repository.
2. Put the new public key next to the old one in `system_files/etc/pki/containers`, and in `policy.json` replace `keyPath` by `keyPaths` with both files, for every repository. A policy with `keyPaths` accepts an image signed by any one of the keys; this was tried with skopeo against a registry, with an image signed by the second key.
3. Release that image, still signed with the **old** private key. Machines that update to it now trust both keys.
4. Replace the secrets `COSIGN_STABLE_PRIVATE_KEY` and `COSIGN_STABLE_PASSWORD` of the `release` environment by the new key and release again: the image is signed with the new key, and the machines accept it.
5. Once every machine has updated, drop the old key from the policy and from the image in a later release.

A machine that skips step 3 and updates straight to an image signed with the new key refuses it, and has to be pointed at a release from step 3 or reinstalled.

## Rules for main

Changes reach `main` through a pull request. The ruleset `protect-main` requires one, requires `gate` and `review` (the dependency review) to pass on it (`gate` is the verdict on every other job, so a new job never needs a change to the ruleset, and a required job that was skipped by mistake fails it), forbids deleting `main` and rewriting its history, and has no bypass: the owner is bound as well. A pull request is merged by rebase or by merge commit, so the commits stay as they were written. Dependabot's pull requests go through the same rules.

The pipeline on a pull request does not run `audit`, `scan` and the virtual machine stages, which need a pushed image; they run on `main` after the merge. `deps` runs on the pull request and the gate requires it, as `build` has always waited for it. A vulnerability published for something already in the repository (the Go modules, the docs' lock file) turns it red on every branch until the lock file is updated, and that update is a pull request like any other, which passes because it makes `deps` green. A vulnerability that has no fixed version yet does not turn it red: it is listed in the log, because there is nothing to raise (`deps` fails when a fixed version exists; the image scan also stops only on what has a fix, with narrower rules). `scan` is not on a pull request at all, because it needs the pushed image, and it turns red when a vulnerability is published for something in Fedora: `main` would then refuse every pull request, the fix included, until someone else's package is updated.

A direct push to `main` is refused, even of a commit whose checks passed on another branch. This was tried on 2026-12-20: GitHub counts the checks of a push and of a pull request for such a rule, and not those of a run started by hand.

## Tools and containers

The pipeline's tools are pinned exactly in `mise.toml`, with checksums in `mise.lock`, and installed in the stage's container by `ci/bootstrap.sh`. mise itself is downloaded at a pinned version with a pinned checksum. The same files pin the same tools on your machine. Each stage installs only the tools it lists, and the GitHub runs cache them keyed on `mise.lock`.

Three of them have no checksum in `mise.lock`, because a package manager installs them and not a release file: **xgrep** (an npm package, with a platform package beside it), **yamllint** (a Python package and two dependencies) and **govulncheck** (a Go module built on the spot). A fourth line of defence holds them instead: `ci/policy/tool-pins.toml` records the integrity of every npm package, a digest of the `RECORD` of every Python distribution (the hash of each file of the wheel) and a digest of the `go.sum` of the Go dependency tree, and `ci/policy/tool-pins.py check` compares the installed tool with it before the stage uses it (`lint`, `sast`, `secrets`, `deps`, `scan`). A new version of a dependency, a changed file or a bypassed Go checksum database fails the stage. `ci/policy/tool-pins.py lock` (in `lint`) fails when any tool of `mise.toml` has neither a SHA-256 in `mise.lock` nor a pin. After a change of version the pin is rewritten with `python3 ci/policy/tool-pins.py compute TOOL` and read in the same commit. The pins are the values of the pipeline's container: PyYAML, for one, is newer there than on a machine that installs yamllint by hand.

A checksum only says that a file is the one that was there when the lock was made. What says who built it is the project's own proof (a GitHub attestation, a cosign or SLSA signature), which mise checks when it makes the lock, writes into `mise.lock` as `provenance`, and checks again at every install. Of the 26 tools, 17 have one: actionlint, betterleaks, gh, golangci-lint, grant, grype, hadolint, jq, lefthook, osv-scanner, pnpm, ruff, shfmt, syft, typos, uv and zizmor. Every tool comes from its upstream's own site or package registry, and none through a catalogue: 21 from the project's GitHub release page (`github:OWNER/REPO` in `mise.toml`), node from nodejs.org, go from go.dev, xgrep from npm, yamllint from PyPI and govulncheck from the Go module proxy. The aqua registry is not used: it only says which file to take and how to verify it, from a list that the project does not write, and `ci/policy/tool-provenance.py check` fails when a tool of `mise.lock` comes through it. The `github:` backend picks the file by the platform and checks the GitHub attestations by itself. Three tools need an option in `mise.toml`: osv-scanner names the signer of its SLSA proof (`slsa_signer_identity`, the workflow of the SLSA generator, and `slsa_signer_issuer`; mise verifies an SLSA proof only when the signer is named, and a lock made with a signer that does not match fails), jq names the prefix of its tags (`jq-1.8.2`) and lefthook the name of its program (`rename_exe`), because it publishes the program without an archive. The three tools with a pin of their own are above. The other six have nothing mise can check, and `ci/policy/tool-provenance.toml` lists each of them with the reason:

| Tool | Why there is no proof |
|---|---|
| cosign | the only signatures it publishes are made for cosign to check, so a copy of it cannot vouch for itself |
| cnspec | a `SHA256SUMS` list, not signed or attested |
| go | go.dev publishes checksums only, from the same site as the download |
| shellcheck, taplo | no checksum list, no signature, no attestation |
| node | nodejs.org signs `SHASUMS256.txt.asc`, which mise does not check: the `deps` stage does (below) |

`ci/policy/tool-provenance.py check` runs in `lint` and fails when a tool of `mise.lock` has no proof and is not listed with a reason, when a listed tool has gained a proof (the line must go, so that the list shrinks), and when a tool lost the proof of some platforms. A new tool therefore cannot arrive without a proof unless somebody writes down why.

For node the `deps` stage goes further (`tool-provenance.py signed-lists`): it downloads `SHASUMS256.txt.asc`, verifies it with the Node.js release team's keys, kept in `ci/policy/keys/nodejs-release.asc` and pinned by the eight fingerprints in the policy file (the key file must hold exactly those keys and the signature must be made by one of them), and fails when a checksum of `mise.lock` is not in the signed list. The musl builds come from the project's unofficial builds site, which is not signed that way, and are not compared.

The 5 day minimum age of [Command-line tools](/build/tools/#minimum-age) is the protection for the six tools without a proof.

| Area | Tools |
|---|---|
| Secrets and code | betterleaks, xgrep |
| Vulnerabilities and licences | osv-scanner, govulncheck, syft, grype, grant |
| Posture | cnspec |
| Signing | cosign |
| Linters | hadolint, shellcheck, shfmt, actionlint, zizmor, golangci-lint, ruff, yamllint, taplo, typos |
| Build and test | go, node, pnpm, gh, jq, lefthook; buildah and skopeo come from Wolfi's packages because they need system privileges |

All containers are Wolfi (`cgr.dev/chainguard/wolfi-base`, pinned by digest in `ci/wolfi-image`), and `lint` fails if a workflow uses another one. GitHub's runners are Ubuntu virtual machines of which only the kernel and the disk are used. The jobs that build or open an image are privileged and keep the image storage on the machine's second disk (`/mnt`).

## Workflows that watch

| Workflow | When | What it does |
|---|---|---|
| `base-watch` | daily | copies a newer image of the Fedora release to `ghcr.io/htcosta/quarkos-base` and opens a pull request that pins the copy by digest (quay.io removes the old one). It also asks Fedora's release system (Bodhi) whether a release newer than the one in the `Containerfile` is out, and opens an issue when it is. A release counts only when Bodhi says it is current: `fedora-bootc:46` is built daily from the development branch long before Fedora 46 is released, and does not count. A release takes the base that is pinned on the commit it is cut from |
| `image-watch` | every six hours | compares the packages in the signed SBOM of the image on `stable` with their repositories: Fedora's updates, with their security advisories, Brave and mise (`ci/stages/image-watch.sh`). While the image is behind, one issue lists the packages, security fixes first, and says whether `testing` has them already. The first run that finds it up to date closes it. It starts no build and no release. The tools that are not packages and the fonts are not covered |
| `posture` | daily | cnspec on the settings of the repository itself (branch protection, secret scanning, who can push, workflow permissions), `ci/stages/posture.sh`. It reads GitHub and not the code, so it is not part of the pipeline: a setting that changes shows up the next day. A report: nothing fails |
| `addons-watch` | Fridays | installs every add-on of the image (`quarkos addons install`, as a test with no root and no systemd; `ci/stages/addons.sh`) with the checks the add-on says (the vendor's signature or checksum), verifies the files, runs the program once, and scans the installed software with grype (a report in the job summary: for each add-on, the findings by severity and the Critical or High ones that have a fix; nothing fails, because the vendor ships the program). The software of the add-ons comes from the vendors' own servers and is not in the image, so a vendor that renames a file, rotates a signing key or moves a repository breaks the install without any image build showing it. Friday leaves the weekend before the Monday release to fix an add-on. One issue lists the add-ons that fail, and the first run in which all install closes it |
| `addons-publish` | when a person starts it, on `main` | builds the signed add-ons package from the repository and publishes it (`ci/stages/addons-publish.sh`), after the approval of the environment `addons`; see [Add-ons](/use/addons/#publishing-it). It is not a watcher, but runs outside the pipeline like them |
| `tools-lock` | every day | takes the newest release of each fetched tool and of the terminal font that is old enough, verifies it and proposes the new `build_files/tools.lock.toml` as a pull request (`ci/stages/tools-lock.sh`). Nothing is merged by itself; the checks of that pull request start when it is closed and reopened |
| `cleanup` | Sundays | lists, and when told removes, old published images ([Old images](#old-images)) |
| `tools-watch` | weekly | lists the pipeline tools in `mise.toml` that have a newer version **that is at least the minimum age old** (5 days, `ci/policy/release-age.toml`: a younger release is not an update to make yet), in one issue, which the first run with nothing left closes. cosign is left out on purpose. It does not look at the command-line tools of the image: `tools-lock` does |
| Dependabot | weekly, with the cooldown of `release-age.toml` (5 days) | Go modules of `control/` and `installer/`, the docs' npm packages and the GitHub actions, grouped |
| `dependency-review` | pull requests | refuses a change that brings in a dependency with a known high or critical vulnerability |

Security reports arrive through GitHub's private vulnerability reporting (`SECURITY.md`).

## On your machine

| Command | What it does |
|---|---|
| `mise run verify` | the quick stages (lint, secrets, sast, deps, test-go, test-scripts, docs, tools), each in the pipeline's Wolfi container on a clean checkout. The first run downloads the tools into `~/.cache/quarkos-ci/mise` |
| `mise run verify:image` | builds the image from a clean checkout, then runs the scan stage on it (about 15 minutes) |
| `mise run ci:<stage>` | one stage with this machine's tools, without the container |

Three things make it match GitHub: the same Wolfi container, a clean checkout of your tracked files (a clone of `HEAD` with your edits to tracked files laid over it, so a file you forgot to `git add`, or an empty folder that git does not keep, is missing here as it would be on GitHub; a file you added with `git add` is tracked there like on GitHub, so the gates that read the tracked files see it, and a file you deleted is gone), and the same tool versions. `PODMAN` overrides the podman command, and `QUARKOS_CI_TMP` is a folder with 10 GB free for the checkout and the image archive.

## Limits

- A pull request builds the image but does not scan or boot it: that happens on `main` after the merge.
- Reported but not gating: shfmt, golangci-lint, ruff, shellcheck on programs without `.sh`, and cnspec.
