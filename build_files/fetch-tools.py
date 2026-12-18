#!/usr/bin/env python3
"""Download the command-line tools of the image from their developers, verify them, and lay them out as a root file system.

    build_files/fetch-tools.py --out tools-out [--only NAME ...] [--list]

Each tool is described in build_files/tools/<name>.toml: where it comes from, how it is verified, and what to install.
A tool comes from a GitHub release (the newest one, "latest": no pre-release) or, with `source = "rpm-repo"`, from the vendor's RPM repository (the
newest package; the repository's index, hashes and, when the description names the vendor's key, the signatures are followed down to the package).
Nothing is trusted that cannot be checked. For a GitHub release:
  sigstore        the release's checksum list is signed (cosign, keyless): the signature must verify AND come from the project's own release workflow
  gpg             the release's checksum list is signed with the project's GPG key, whose fingerprint is pinned in the description
  checksums       the release publishes a checksum list (or one .sha256 file per release file); the download must match it
  github-digest   the project publishes nothing: the download must match the SHA-256 that GitHub recorded when the file was uploaded
For the last two, the GitHub digest is also compared when GitHub has one. For an RPM repository the check is the signature of the index and of the package
against a pinned key fingerprint (`gpg_key`, `gpg_fingerprint`), or, when the vendor signs nothing, the SHA-256 chain of the index (HTTPS is all there is).
A failed check stops everything: no partial result is used.

--out gets the files in their place (usr/bin/grype, usr/share/zsh/site-functions/_grype, ...); the Containerfile copies it into the image. The folder also
gets tools.lock.json: for every tool its version, file, URL, SHA-256 and the way it was checked, which goes into the release.
The download and signature helpers are in build_files/verify.py.
"""
import argparse
import bz2
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
OIDC_GITHUB = "https://token.actions.githubusercontent.com"
sys.path.insert(0, HERE)
import verify as R  # noqa: E402


def die(msg):
    print(f"fetch-tools: {msg}", file=sys.stderr)
    sys.exit(1)


def say(msg):
    print(msg, flush=True)


# --------------------------------------------------------------------------------------------------
# GitHub
def gh_json(path):
    """GitHub's API, with the token of the pipeline when there is one (without it, 60 requests an hour per address)"""
    headers = {"User-Agent": R.UA, "Accept": "application/vnd.github+json"}
    if os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    req = urllib.request.Request("https://api.github.com/" + path, headers=headers)
    last = None
    for attempt in range(3):
        try:
            # the token goes to api.github.com and nowhere else (the URL is built above from a fixed
            # host)
            resp = urllib.request.urlopen(req, timeout=R.TIMEOUT)  # nosemgrep: python-sensitive-data-exfiltration
            with resp:
                return json.load(resp)
        except Exception as e:
            last = e
            import time
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"GitHub API {path}: {last}")


def latest_tag(repo):
    """the tag of the newest release (the page 'releases/latest' redirects to it; no pre-release, no draft)"""
    req = urllib.request.Request(f"https://github.com/{repo}/releases/latest", method="HEAD", headers={"User-Agent": R.UA})
    with urllib.request.urlopen(req, timeout=R.TIMEOUT) as resp:
        return resp.geturl().rstrip("/").rsplit("/", 1)[-1]


def release_digests(repo, tag):
    """{asset name: 'sha256:...'} as GitHub recorded them at upload"""
    rel = gh_json(f"repos/{repo}/releases/tags/{tag}")
    return {a["name"]: (a.get("digest") or "").lower() for a in rel["assets"]}


# --------------------------------------------------------------------------------------------------
# checks
def parse_sums(text, asset):
    """the hash of `asset` in a checksum list ('<hash>  <name>' per line, as sha256sum writes it)"""
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == asset:
            return parts[0].lower()
    return None


def check_digest(data, asset, digests):
    """GitHub's own record of the file; returns True when there was one and it matched"""
    want = digests.get(asset, "")
    if not want.startswith("sha256:"):
        return False
    if R.sha256(data) != want[7:]:
        die(f"{asset}: SHA-256 {R.sha256(data)} differs from the one GitHub recorded for the release file ({want[7:]})")
    return True


def verify(t, base, tag, version, asset, data, work, digests):
    """returns a sentence for the lock file naming what was checked"""
    method = t["check"]
    fmt = lambda s: s.format(version=version, tag=tag)
    if method == "sigstore":
        sums_name, bundle_name = fmt(t["checksums"]), fmt(t["bundle"])
        sums, bundle = R.fetch(base + sums_name), R.fetch(base + bundle_name)
        sp, bp = os.path.join(work, "sums"), os.path.join(work, "bundle.json")
        open(sp, "wb").write(sums)
        open(bp, "wb").write(bundle)
        r = subprocess.run(["cosign", "verify-blob", "--bundle", bp, "--certificate-identity-regexp", t["identity"],
                            "--certificate-oidc-issuer", OIDC_GITHUB, sp], capture_output=True)
        if r.returncode != 0:
            die(f"{t['name']}: the signature of {sums_name} is not valid for the project's release workflow: " + r.stderr.decode(errors="replace")[-300:])
        want = parse_sums(sums.decode(), asset)
        if not want:
            die(f"{t['name']}: {asset} is not in the signed checksum list {sums_name}")
        if R.sha256(data) != want:
            die(f"{t['name']}: {asset} has SHA-256 {R.sha256(data)}, the signed list says {want}")
        return f"signed checksum list ({sums_name}), cosign keyless, signer {t['identity']}"
    if method == "gpg":
        sums_name, sig_name = fmt(t["checksums"]), fmt(t["signature"])
        sums, sig = R.fetch(base + sums_name), R.fetch(base + sig_name)
        key = R.VendorKey({"gpg_key": t["gpg_key"], "gpg_fingerprint": t["gpg_fingerprint"]}, work)
        key.verify_detached(sums, sig, work, sums_name)
        want = parse_sums(sums.decode(), asset)
        if not want:
            die(f"{t['name']}: {asset} is not in the signed checksum list {sums_name}")
        if R.sha256(data) != want:
            die(f"{t['name']}: {asset} has SHA-256 {R.sha256(data)}, the signed list says {want}")
        return f"GPG-signed checksum list ({sums_name}), key {t['gpg_fingerprint']}"
    if method == "checksums":
        sums_name = fmt(t["checksums"])
        want = parse_sums(R.fetch(base + sums_name, binary=False), asset)
        if not want:
            die(f"{t['name']}: {asset} is not in the checksum list {sums_name}")
        if R.sha256(data) != want:
            die(f"{t['name']}: {asset} has SHA-256 {R.sha256(data)}, the project's checksum list says {want}")
        extra = "; GitHub's recorded SHA-256 matches too" if check_digest(data, asset, digests) else ""
        return f"checksum list of the same release ({sums_name}), not signed{extra}"
    if method == "sha256-file":
        txt = R.fetch(base + asset + ".sha256", binary=False).split()
        want = (txt[0] if txt else "").lower()
        if R.sha256(data) != want:
            die(f"{t['name']}: {asset} has SHA-256 {R.sha256(data)}, {asset}.sha256 says {want}")
        extra = "; GitHub's recorded SHA-256 matches too" if check_digest(data, asset, digests) else ""
        return f"{asset}.sha256 of the same release, not signed{extra}"
    if method == "github-digest":
        if not check_digest(data, asset, digests):
            die(f"{t['name']}: GitHub records no SHA-256 for {asset}, and the project publishes nothing else to check: refused")
        return "SHA-256 recorded by GitHub for the release file (the project publishes no signature or checksum list)"
    die(f"{t['name']}: unknown check '{method}'")


# --------------------------------------------------------------------------------------------------
# unpack and install
def members(data, asset):
    """{path inside the archive: bytes or None for a folder}, with a leading './' removed"""
    out = {}
    if asset.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            for m in zf.infolist():
                out[m.filename.lstrip("./")] = None if m.is_dir() else (zf.read(m), (m.external_attr >> 16) & 0o777)
    elif asset.endswith(".bz2") and not asset.endswith(".tar.bz2"):
        out[asset[:-4]] = (bz2.decompress(data), 0o755)
    else:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as tf:
            for m in tf.getmembers():
                name = m.name[2:] if m.name.startswith("./") else m.name
                if not name or name == ".":
                    continue
                if m.isdir():
                    out[name.rstrip("/")] = None
                elif m.isfile():
                    out[name] = (tf.extractfile(m).read(), m.mode & 0o777)
    for name in list(out):
        if name.startswith("/") or ".." in name.split("/"):
            die(f"the archive has an unsafe path: {name}")
    return out


def glob(pattern, name):
    """a path pattern where * stands for the characters of ONE folder or file name (it does not cross a /)"""
    return re.fullmatch("[^/]*".join(re.escape(p) for p in pattern.split("*")), name) is not None


def one(files, pattern, what):
    hits = [n for n in files if files[n] is not None and glob(pattern, n)]
    if len(hits) != 1:
        die(f"{what}: '{pattern}' matches {len(hits)} files in the archive (expected one): {hits[:5]}")
    return hits[0]


def put(out, rel, data, mode):
    path = os.path.join(out, rel)
    os.makedirs(os.path.dirname(path), mode=0o755, exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)
    os.chmod(path, mode)


def install(t, files, out, extra):
    """lay out the files of one tool; returns what was installed. `extra(asset)` fetches another file of the same release (checked like the first)"""
    done = []
    for item in t.get("install", []):
        to = item["to"]
        if "asset" in item:
            files_here = extra(item["asset"])
        else:
            files_here = files
        if "symlink" in item:
            path = os.path.join(out, to)
            os.makedirs(os.path.dirname(path), mode=0o755, exist_ok=True)
            if os.path.lexists(path):
                os.unlink(path)
            os.symlink(item["symlink"], path)
            done.append(f"/{to} -> {item['symlink']}")
        elif item.get("dir"):
            # `from` names a folder of the archive (a pattern, so the folder with the version in its
            # name can be matched: "*/runtime")
            pat = item["from"].rstrip("/")
            n = 0
            for name, val in files_here.items():
                if val is None:
                    continue
                parts = name.split("/")
                for i in range(1, len(parts)):
                    if glob(pat, "/".join(parts[:i])):
                        put(out, os.path.join(to, "/".join(parts[i:])), val[0], 0o755 if val[1] & 0o100 else 0o644)
                        n += 1
                        break
            if n == 0:
                die(f"{t['name']}: nothing under '{pat}' in the archive")
            done.append(f"/{to}/ ({n} files)")
        elif "text" in item:
            # a file whose content is in the description (a systemd unit or a drop-in), not in the
            # download
            put(out, to, item["text"].encode(), int(item.get("mode", "0644"), 8))
            done.append(f"/{to} (written by the description)")
        elif "generate" in item:
            exe = os.path.join(out, item["binary"])
            cmd = [exe if a == "{binary}" else a for a in item["generate"]]
            r = subprocess.run(cmd, capture_output=True, timeout=60)
            if r.returncode != 0 or len(r.stdout) < 200:
                die(f"{t['name']}: {' '.join(cmd)} did not produce a completion file: {r.stderr.decode(errors='replace')[-200:]}")
            put(out, to, r.stdout, 0o644)
            done.append(f"/{to} (generated by `{' '.join(a if a != '{binary}' else os.path.basename(item['binary']) for a in item['generate'])}`)")
        else:
            name = one(files_here, item["from"], t["name"])
            data, mode = files_here[name]
            put(out, to, data, int(item["mode"], 8) if "mode" in item else (0o755 if mode & 0o100 else 0o644))
            done.append(f"/{to}")
    return done


# --------------------------------------------------------------------------------------------------
# main
def load_tools(only):
    tools = []
    d = os.path.join(HERE, "tools")
    for fn in sorted(os.listdir(d)):
        if fn.endswith(".toml"):
            with open(os.path.join(d, fn), "rb") as fh:
                t = tomllib.load(fh)
            if t["name"] + ".toml" != fn:
                die(f"{fn}: name '{t['name']}' does not match the file name")
            if not only or t["name"] in only:
                tools.append(t)
    if only and len(tools) != len(set(only)):
        die("unknown tool in --only: " + ", ".join(set(only) - {t["name"] for t in tools}))
    return tools


def from_rpm_repo(t, out):
    """a tool taken from the vendor's RPM repository: the newest package, checked down from the index
    (see verify.py), unpacked, and laid out like a release archive. Returns the lock entry."""
    src = {k: t[k] for k in ("base", "package", "gpg_key", "gpg_fingerprint") if k in t}
    say(f"== {t['name']}: package {src['package']} from {src['base']}")
    try:
        version = R.rpm_latest(src)
        data, _, how, _ = R.rpm_get(src, version)
    except RuntimeError as e:
        die(f"{t['name']}: {e}")
    say(f"   {version}; checked: {how}")
    p = subprocess.run(["rpm2archive", "-"], input=data, capture_output=True)
    if p.returncode != 0:
        die(f"{t['name']}: rpm2archive failed: " + p.stderr.decode(errors="replace")[:200])
    done = install(t, members(p.stdout, "package.tar.gz"), out, None)
    for d in done:
        say(f"   {d}")
    return {"name": t["name"], "repo": src["base"], "version": version, "tag": version, "file": src["package"],
            "url": src["base"], "sha256": R.sha256(data), "checked": how, "installed": done}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", help="the folder to lay the files out in (created; must be empty or missing)")
    ap.add_argument("--only", nargs="*", default=[], help="only these tools")
    ap.add_argument("--list", action="store_true", help="show the newest version of each tool and stop")
    a = ap.parse_args()
    tools = load_tools(a.only)
    if a.list:
        for t in tools:
            if t.get("source") == "rpm-repo":
                try:
                    print(f"{t['name']:12} {R.rpm_latest(t):12} {t['base']}  (rpm-repo)")
                except RuntimeError as e:
                    die(f"{t['name']}: {e}")
                continue
            tag = latest_tag(t["repo"])
            print(f"{t['name']:12} {tag:12} {t['repo']}  ({t['check']})")
        return
    if not a.out:
        ap.error("--out is needed")
    if os.path.exists(a.out) and os.listdir(a.out):
        die(f"{a.out} is not empty")
    os.makedirs(a.out, exist_ok=True)
    lock = []
    for t in tools:
        if t.get("source") == "rpm-repo":
            lock.append(from_rpm_repo(t, a.out))
            continue
        repo = t["repo"]
        tag = latest_tag(repo)
        prefix = t.get("tag_prefix", "v")
        version = tag[len(prefix):] if tag.startswith(prefix) else tag
        asset = t["asset"].format(version=version, tag=tag)
        base = f"https://github.com/{repo}/releases/download/{tag}/"
        say(f"== {t['name']} {tag}: {asset}")
        with tempfile.TemporaryDirectory() as work:
            try:
                data = R.fetch(base + asset)
            except RuntimeError as e:
                die(f"{t['name']}: {e}")
            try:
                digests = release_digests(repo, tag)
            except RuntimeError as e:
                digests = {}
                if t["check"] == "github-digest":
                    die(str(e))
                say(f"   (GitHub's record of the SHA-256 is not available: {e})")
            try:
                how = verify(t, base, tag, version, asset, data, work, digests)
            except RuntimeError as e:
                die(f"{t['name']}: {e}")
            say(f"   checked: {how}")
            files = members(data, asset)
            def extra(name, t=t, base=base, digests=digests, tag=tag, version=version):
                """another file of the release (the completions of eza): it must pass the digest check, the project publishes nothing for it"""
                name = name.format(version=version, tag=tag)
                blob = R.fetch(base + name)
                if not check_digest(blob, name, digests):
                    die(f"{t['name']}: GitHub records no SHA-256 for {name}: refused")
                return members(blob, name)
            done = install(t, files, a.out, extra)
        for d in done:
            say(f"   {d}")
        lock.append({"name": t["name"], "repo": repo, "version": version, "tag": tag, "file": asset, "url": base + asset,
                     "sha256": R.sha256(data), "checked": how, "installed": done})
    with open(os.path.join(a.out, "tools.lock.json"), "w") as fh:
        json.dump({"tools": lock}, fh, indent=2)
        fh.write("\n")
    say(f"{len(lock)} tools laid out in {a.out}")


if __name__ == "__main__":
    main()
