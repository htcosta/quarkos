# Security policy

quarkos is a hardened workstation image, so a security report is welcome.

**Report privately.** Use GitHub's private vulnerability reporting: the **Security** tab of this repository, then **Report a vulnerability**. Please do not open a public issue for a vulnerability.

**What is supported.** The image that the `stable` tag of `ghcr.io/htcosta/quarkos` points at, which is the newest release. Older images are not patched; update to the latest.

**How to check what you run.** Every released image is signed with cosign, and a machine installed from quarkos refuses an image that is not (see `system_files/etc/containers/policy.json` and the hardening inventory in the documentation, J1 and J2).
The public key is `system_files/etc/pki/containers/quarkos-cosign.pub`.

**Scope.** The image, the installer, quarkos-control and the build pipeline. Vulnerabilities in Fedora packages are fixed by Fedora and arrive with the weekly rebuild once Fedora ships the fix; report them to Fedora. A program that Fedora lets fall behind is taken from its developer instead (restic is). What the scan of the image reports and the project accepts is listed, with the reasons, on <https://quarkos.org/security/image-findings/>.
