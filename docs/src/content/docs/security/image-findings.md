---
title: "Known findings of the image"
description: "The vulnerabilities that the scan of the quarkos image reports and the project accepts, why each is accepted, when it ends, and what is still open."
---

Every build of the image is scanned (syft makes the list of what is inside, grype matches it against the known vulnerabilities). The scan reports many findings that are not a problem for this image, and a few that are. This page says which is which, so that a finding in the repository's Security tab can be looked up here. The pipeline is described in [Pipeline](/build/pipeline/#findings-the-gate-accepts).

The list of what is accepted is `ci/policy/grype.yaml`. A test (`tests/test_known_findings.py`) fails the documentation build when that file and the **Accepted** section below name different findings, so a finding cannot be accepted, or stop being accepted, without this page changing.

## How to read it

- **Accepted** findings are in `ci/policy/grype.yaml`, each with a reason and a review date. They are not in the Security tab. Every one is reviewed no later than **2027-01-15**, and the scan prints the lines that no longer match anything in the image: those are deleted.
- **Not accepted** findings stay in the Security tab. Most of them need no decision: they clear when the next release of a program, or the next rebuild of the image, brings the fix. They are listed in the last section with what they wait for.
- A finding is a statement that a vulnerable *version* is present. It is not a statement that the machine can be attacked. For the Go programs, grype matches by module and does not look at what the program calls, so a finding can be about code that is not in the program at all.

State of this page: the image `20261218.0`, scanned on 2026-12-19. The scan found 144 findings that are not accepted.

## Accepted

### NetBird 0.85.2

NetBird is the vendor's own package and 0.85.2 is its newest release (2026-12-17). Its Go libraries and its Go version are older than the fixes, and only NetBird can change that.

| Findings | Where from | Why it is accepted | Ends when |
|---|---|---|---|
| `GHSA-hhpj-h56m-9f2p`, `GHSA-7c2r-jhm9-43vf` (Critical) | pion/dtls 3.0.9 | NetBird uses DTLS only as a client, to reach a TURN server over UDP. The authentication bypass is a flaw of a side that checks client certificates, which NetBird never is. The signature confusion could let someone on the path pose as a TURN server, which only relays traffic that WireGuard has already encrypted | NetBird requires pion/dtls 3.1.14 or later. 3.1.13 and 3.1.14 exist; NetBird's main still has 3.0.9 |
| `GHSA-jm57-r6vj-mwg9`, `GHSA-cqhp-ggp7-58qj`, `GHSA-qpgj-64qg-5m4r`, `GHSA-jp25-wc3w-p9xp`, `GHSA-9f3f-wv7r-qc8r`, `GHSA-wg4g-wm44-ch5j`, `GHSA-34rh-wp3j-6cxc` | pion/dtls 3.0.9, pion/stun 3.1.0 | Denial of service by a malicious TURN server (CPU, memory or a panic of the client), and one weakness of the DTLS session to that server. A loss of availability of the VPN client, not a way into the machine | the same release |
| `GHSA-6r28-9ppf-4hj5`, `GHSA-g6v3-7xmc-w563`, `GHSA-358w-w75h-x6rx`, `GHSA-xhgw-qwwf-pg32` | gopacket 1.4.0, cilium/ebpf 0.19.0 | Linked in only through go-rosenpass. Rosenpass runs only with `--enable-rosenpass`, which is off by default and which NetBird has marked deprecated | a NetBird release with newer versions, or Rosenpass removed |
| `GO-2026-7077`, `GHSA-fpmh-frq8-7rj8` | pkg/sftp 1.13.9, klauspost/compress 1.18.7 | sftp is part of NetBird's own SSH server, which runs only with `--allow-server-ssh` (off by default). klauspost/compress is reached through the log rotation library; no path from network input to it was found | a NetBird release with newer versions |
| `GO-2026-7051`, `GO-2026-6859`, `GO-2026-7037`, `GO-2026-7039`, `GO-2026-7049` | Go 1.26.10 and x/net 0.60.0 | Denial of service in IDNA host names, media types, multipart forms and HTTP/1 servers, and a proxy connection pooled under the wrong host. The code is linked in; whether NetBird's client calls it was not examined | a NetBird release built with Go 1.26.12 or later and x/net 0.64.0 or later |

### False positives

| Findings | Program | Why it is not a problem |
|---|---|---|
| `GHSA-4hq8-gpf5-8p68` | podman 6.2.1 (Fedora) | Its Go programs record a pre-release of 6.0.0 as their own version, so grype thinks they are older than the 6.0.0 that has the fix. The package is 6.2.1 |
| `GO-2026-5932` | NetBird, betterleaks | The advisory is about the deprecated `x/crypto/openpgp` package. Neither program imports it (checked with the build tags of the release, and there is no trace of it in the binary) |
| `GO-2026-6860`, `GO-2026-6866` | NetBird | They are about `x/net/html`, which NetBird does not import |
| `GO-2026-7052` | grype, betterleaks, NetBird | It is about `ReverseProxy`, which none of the three contains |

### Fedora's restic and yq

| Findings | Where from | Why it is accepted | Ends when |
|---|---|---|---|
| `GO-2026-6612` (Critical) | x/net 0.55.0 in restic 0.19.1 and yq 4.53.3 | A double flow control refund on HTTP/2 server streams. Both programs are clients and run no HTTP/2 server | Fedora rebuilds the packages, or the programs come from their developers |

Fedora built both in July 2026 and has not rebuilt them since. They bundle their Go libraries at the versions their developers pinned, so a fix needs a new build by the packager. The other findings of these two programs are not accepted, see below.

### age 1.4.0

| Findings | Where from | Why it is accepted | Ends when |
|---|---|---|---|
| `GO-2026-6612`, `GO-2026-6604` (Critical) | Go 1.27.0 standard library, in `age`, `age-keygen` and `age-inspect` | govulncheck on the binaries reports `age` and `age-keygen` as affected by neither, so the vulnerable code is not called | an age release built with Go 1.27.2 or later |

The other findings of age are not accepted, see below.

### The ostree object store

This is not a finding: it is a place that the scan does not look at, a rule of `ci/policy/grype.yaml` without a vulnerability. Fedora's base layers are an ostree repository. Each file is an object under `/sysroot/ostree/repo/objects`, and its name under `/usr` is a hard link to it: one file, one inode. Two things follow.

- A program that is installed is found at two paths and would be reported twice.
- A package that the build removes only loses its name under `/usr`. The layer below keeps the object, and an image cannot take a layer's content back, so the scan finds programs of packages that are not installed: 30 at the last scan, among them nano, vim, sudo, toolbox and libpcap.

Everything that is installed is scanned under `/usr`. The scan that the status box runs on an installed machine leaves `/sysroot` out too.

### The kernel

grype reads the version of the kernel file (7.3.9) and compares it with the ranges that the NVD gives for the upstream kernel, most of which have no upper bound. Of 67 matches, 60 are listed in `ci/policy/grype.yaml` one by one, each with its reason: fixed upstream in 6.7.12 or earlier, not affected, in a module that the image blocks, or not in Fedora's kernel. The scan fails if the kernel is older than 6.7.12 or if `smc`, `rose` or `jfs` stops being blocked. See [Decisions](/decisions/).

## Not accepted

These stay in the Security tab.

| Program | Findings | Where from | What it waits for |
|---|---|---|---|
| restic 0.19.1 (Fedora) | 32 | Go libraries from July 2026 and the Go 1.27 release candidate it was built with | a rebuild by Fedora, or a release from the developer |
| yq 4.53.3 (Fedora) | 12 | the same | the same |
| age 1.4.0 (3 programs) | 22 each | Go 1.27.0, x/crypto 0.55.0 | an age release built with Go 1.27.5 or later |
| podman, skopeo (Fedora) | 10 and 9 | x/net 0.60.0 and 0.61.0, built in November | the next Fedora build |
| kitten (Fedora) | 3 | built in September | the next Fedora build |
| grype, betterleaks | 1 each | x/net 0.63.0 and 0.62.0 (fixed in 0.64.0, a few days old) | their next release; the image takes the newest at every build |
| shadow-utils (Fedora) | 2 | 4.20.0 in the image, 4.20.5 is in Fedora since 2026-12-18 | the next rebuild of the image. The scan stops a release until then |
| the kernel | 7 | open upstream, no fix exists | a kernel fix |
| `quarkos-control` | 1 (Low) | the image's own program | the next build |

The numbers are those of the scan named above. They change with every build, which is why this page names no more than the counts and the reasons.
