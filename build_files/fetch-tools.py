#!/usr/bin/env python3
"""Download the command-line tools of the image from their developers' GitHub releases, verify them, and lay them out as a root file system.

    build_files/fetch-tools.py --out tools-out [--only NAME ...] [--list]
    build_files/fetch-tools.py --update-lock

Each tool is described in build_files/tools/<name>.toml: the project, the release file to take, how it is verified, and what to install.
A tool that build_files/tools.lock.toml lists is taken at that release, and every file must have the SHA-256 written there, on top of the check of its project.
--update-lock writes that file: the newest release of each project that is old enough, downloaded and verified. A person merges the change.

For a tool that is not locked, the newest release of each project that is old enough is taken (no pre-release, no draft; the age is in
ci/policy/release-age.toml), so a release that is pulled or replaced within days never reaches an image. Nothing is trusted that cannot be checked:
  sigstore        the release's checksum list is signed (cosign, keyless): the signature must verify AND come from the project's own release workflow
  pgp             the release's checksum list (or the file itself) has a detached PGP signature: it must verify with the project's key, which is kept in build_files/tools/keys, and the key's fingerprint must be the one written in the manifest
  sigsum          the file has a Sigsum proof: a signature of the project that is in a public transparency log; it must verify (sigsum-verify) with the project's keys, kept in build_files/tools/keys
  checksums       the release publishes a checksum list (or one .sha256 file per release file); the download must match it
  github-digest   the project publishes nothing: the download must match the SHA-256 that GitHub recorded when the file was uploaded
For the last two, the GitHub digest is also compared when GitHub has one. A failed check stops everything: no partial result is used.
A tool with `source = true` is compiled in the image build: its files are handed over as they are, and it has to be locked. GitHub records no
SHA-256 for the archive of a tag (`archive = true`), so the one in the lock is the check.

--out gets the files in their place (usr/bin/grype, usr/share/zsh/site-functions/_grype, ...); the Containerfile copies it into the image. The folder also
gets tools.lock.json: for every tool its version, the day the release was published, file, URL, SHA-256 and the way it was
checked, which goes into the release.

QUARKOS_TOOLS_MIN_AGE_DAYS replaces the minimum age (0 turns it off, for a security fix that cannot wait).
"""
import argparse
import bz2
import datetime
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import time
import tomllib
import urllib.error
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
OIDC_GITHUB = "https://token.actions.githubusercontent.com"
UA = "quarkos-build"
KEYS = os.path.join(HERE, "tools", "keys")
LOCKED = os.path.join(HERE, "tools.lock.toml")
BLOCKED = os.path.join(HERE, "blocked.toml")
LOCK_HEADER = """# The releases of the fetched tools an image is built from, and the SHA-256 of every file taken.
# Written by `build_files/fetch-tools.py --update-lock` (the tools-lock workflow proposes a change).
"""
TIMEOUT = 60
POLICY = os.path.join(HERE, "..", "ci", "policy", "release-age.toml")


class Refused(Exception):
    """A download that is refused for good: it is not tried again"""


class HttpsOnlyRedirects(urllib.request.HTTPRedirectHandler):
    """Every check of a tool rests on HTTPS to its project: a redirect to plain http would end it"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.lower().startswith("https://"):
            raise Refused(f"{req.full_url} redirects to {newurl}, which is not https")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


urllib.request.install_opener(urllib.request.build_opener(HttpsOnlyRedirects))


def fetch(url, binary=True):
    """a download, tried three times: network errors are retried, then reported. Only https."""
    if not url.lower().startswith("https://"):
        raise RuntimeError(f"download of {url} refused: it is not https")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    last = None
    for attempt in range(3):
        try:
            # only the address is sent: the one variable read in this file is a day count
            resp = urllib.request.urlopen(req, timeout=TIMEOUT)  # nosemgrep: python-sensitive-data-exfiltration
            with resp:
                data = resp.read()
            return data if binary else data.decode()
        except Refused as e:
            raise RuntimeError(f"download of {url} refused: {e}") from None
        except Exception as e:
            last = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"download of {url} failed: {last}")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def die(msg):
    print(f"fetch-tools: {msg}", file=sys.stderr)
    sys.exit(1)


def say(msg):
    print(msg, flush=True)


# GitHub
def gh_json(path):
    """GitHub's API, with the token of the pipeline when there is one (without it, 60 requests an hour per address)"""
    headers = {"User-Agent": UA, "Accept": "application/vnd.github+json"}
    if os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    req = urllib.request.Request("https://api.github.com/" + path, headers=headers)
    last = None
    for attempt in range(3):
        try:
            # the token goes to api.github.com and nowhere else (the URL is built above from a fixed
            # host)
            resp = urllib.request.urlopen(req, timeout=TIMEOUT)  # nosemgrep: python-sensitive-data-exfiltration
            with resp:
                return json.load(resp)
        except Exception as e:
            last = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"GitHub API {path}: {last}")


def min_age_days():
    """days a release must have been public before it is used: ci/policy/release-age.toml, or
    QUARKOS_TOOLS_MIN_AGE_DAYS"""
    raw = os.environ.get("QUARKOS_TOOLS_MIN_AGE_DAYS", "").strip()
    if not raw:
        try:
            with open(POLICY, "rb") as fh:
                policy = tomllib.load(fh)
            days = policy.get("overrides", {}).get("image-tools", policy["default_days"])
        except (OSError, KeyError, tomllib.TOMLDecodeError) as e:
            die(f"{POLICY}: the minimum age of a release cannot be read: {e}")
        if not isinstance(days, int) or isinstance(days, bool) or days < 0:
            die(f"{POLICY}: the minimum age must be a whole number of days")
        return days
    if not raw.isdigit():
        die(f"QUARKOS_TOOLS_MIN_AGE_DAYS must be a whole number of days, not '{raw}'")
    return int(raw)


def choose_release(releases, now, days, excepted=(), blocked=()):
    """(tag, published) of the newest release, no draft or pre-release, at least `days` old.
    A version in `excepted` counts however young it is."""
    best = None
    for r in releases:
        if r.get("draft") or r.get("prerelease") or not r.get("published_at") or not r.get("tag_name"):
            continue
        if r["tag_name"].removeprefix("v") in blocked:
            continue
        when = datetime.datetime.strptime(r["published_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
        if now - when < datetime.timedelta(days=days) and r["tag_name"].removeprefix("v") not in excepted:
            continue
        if best is None or when > best[2]:
            best = (r["tag_name"], r["published_at"], when)
    return best and best[:2]


def excepted_versions(name):
    """versions of a tool that are taken before they are old enough: the NAME@VERSION keys of
    [exceptions] in ci/policy/release-age.toml, each with its reason"""
    try:
        with open(POLICY, "rb") as fh:
            exceptions = tomllib.load(fh).get("exceptions", {})
    except (OSError, tomllib.TOMLDecodeError) as e:
        die(f"{POLICY}: the exceptions cannot be read: {e}")
    return {key.removeprefix(f"{name}@") for key, reason in exceptions.items() if name and key.startswith(f"{name}@") and str(reason).strip()}


def read_lock(path=None):
    """{name: {tag, published, sha256: {file: hex}}}; no file is an empty lock"""
    path = path or LOCKED
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "rb") as fh:
            return tomllib.load(fh)
    except (OSError, tomllib.TOMLDecodeError) as e:
        die(f"{path}: the lock cannot be read: {e}")


def write_lock(entries, path=None):
    """TOML by hand: the standard library only reads it. json.dumps quotes a string as TOML does."""
    out = [LOCK_HEADER]
    for name, entry in sorted(entries.items()):
        out.append(f"\n[{name}]\ntag = {json.dumps(entry['tag'])}\npublished = {json.dumps(entry['published'])}\n\n[{name}.sha256]\n")
        out += [f"{json.dumps(asset)} = {json.dumps(digest)}\n" for asset, digest in sorted(entry["sha256"].items())]
    with open(path or LOCKED, "w", encoding="utf-8") as fh:
        fh.write("".join(out))


def check_locked(name, entry, asset, data):
    want = entry.get("sha256", {}).get(asset)
    if not want:
        die(f"{name}: the lock has no SHA-256 for {asset}: refused")
    if sha256(data) != want:
        die(f"{name}: {asset} has SHA-256 {sha256(data)}, the lock says {want}: the release was changed after it was locked")


def blocked_versions(name):
    """{version: reason} of the versions of a tool that are never used (build_files/blocked.toml)"""
    try:
        with open(BLOCKED, "rb") as fh:
            blocked = tomllib.load(fh).get("blocked", {})
    except (OSError, tomllib.TOMLDecodeError) as e:
        die(f"{BLOCKED}: the block list cannot be read: {e}")
    return {key.removeprefix(f"{name}@"): reason for key, reason in blocked.items() if key.startswith(f"{name}@")}


def newest_release(repo, name=""):
    """(tag, published) of the release to take; a failed lookup is no reason to take 'latest' unchecked"""
    days = min_age_days()
    try:
        releases = gh_json(f"repos/{repo}/releases?per_page=30")
    except RuntimeError as e:
        die(str(e))
    found = choose_release(releases, datetime.datetime.now(datetime.timezone.utc), days, excepted_versions(name), blocked_versions(name))
    if not found:
        die(f"{repo}: no release that is at least {days} days old among the newest 30")
    return found


def release_digests(repo, tag):
    """{asset name: 'sha256:...'} as GitHub recorded them at upload"""
    rel = gh_json(f"repos/{repo}/releases/tags/{tag}")
    return {a["name"]: (a.get("digest") or "").lower() for a in rel["assets"]}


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
    if sha256(data) != want[7:]:
        die(f"{asset}: SHA-256 {sha256(data)} differs from the one GitHub recorded for the release file ({want[7:]})")
    return True


def detached_signature(sig):
    """True when `sig` holds detached signatures and nothing else. `gpg --verify SIG FILE` checks FILE only against those: given a signed message (an inline signature, a clear-signed text) it checks the message, warns that FILE 'was NOT verified' and still exits 0, so a message that the project's key signed once could pass for the signature of any file."""
    if sig.lstrip().startswith(b"-----BEGIN PGP "):
        heads = re.findall(rb"^-----BEGIN PGP ([A-Z ]+)-----[ \t\r]*$", sig, re.M)
        return bool(heads) and all(h == b"SIGNATURE" for h in heads)
    # not armoured: one signature packet (tag 2), in the old format (a length of 1, 2 or 4 bytes)
    # or in the new one
    return len(sig) > 2 and sig[0] in (0x88, 0x89, 0x8A, 0xC2)


def pgp_verify(name, target, sig, keyfile, fingerprint, work):
    """True when `sig` is a good detached signature of `target` made by the key with this fingerprint (the primary key; a subkey may have signed). Only the key in `keyfile` is trusted."""
    fingerprint = re.sub(r"\s", "", fingerprint).upper()
    if not re.fullmatch("[0-9A-F]{40}", fingerprint):
        die(f"{name}: the fingerprint in the manifest is not 40 hex digits")
    if not detached_signature(sig):
        die(f"{name}: the signature file is not a detached PGP signature, so gpg would not check the file against it")
    # an absolute path cannot start with '-', which gpg would read as an option
    work = os.path.abspath(work)
    home = os.path.join(work, "gnupg")
    os.makedirs(home, mode=0o700, exist_ok=True)
    for fn, blob in (("target", target), ("sig", sig)):
        with open(os.path.join(work, fn), "wb") as fh:
            fh.write(blob)
    gpg = ["gpg", "--homedir", home, "--batch", "--no-tty", "--no-autostart"]
    try:
        # Both calls take an argument list, so no shell runs. What reaches gpg is fixed options, a
        # key file of this repository and two absolute paths made above, none of them from a
        # download. The scanner's rule cannot tell, hence the markers.
        r = subprocess.run(gpg + ["--import", keyfile], capture_output=True, check=False, timeout=60)  # nosemgrep: python-command-injection
        if r.returncode != 0:
            die(f"{name}: gpg could not read the key {os.path.basename(keyfile)}: " + r.stderr.decode(errors="replace")[-300:])
        check = ["--status-fd", "1", "--verify", os.path.join(work, "sig"), os.path.join(work, "target")]
        r = subprocess.run(gpg + check, capture_output=True, check=False, timeout=60)  # nosemgrep: python-command-injection
    except FileNotFoundError:
        die(f"{name}: gpg is not installed, so the PGP signature cannot be checked")
    status = [ln.split() for ln in r.stdout.decode(errors="replace").splitlines() if ln.startswith("[GNUPG:] ")]
    bad = [ln[1] for ln in status if len(ln) > 1 and ln[1] in ("BADSIG", "EXPKEYSIG", "EXPSIG", "REVKEYSIG", "ERRSIG", "NO_PUBKEY")]
    good = any(ln[1] == "GOODSIG" for ln in status if len(ln) > 1)
    valid = [ln for ln in status if len(ln) > 11 and ln[1] == "VALIDSIG"]
    # detached_signature() has refused such a file already; gpg saying so is a second reason to stop
    if b"not a detached signature" in r.stderr:
        die(f"{name}: gpg says the signature is not a detached one: the file was not checked")
    if r.returncode != 0 or bad or not good or not valid:
        die(f"{name}: the PGP signature does not verify with the project's key ({', '.join(bad) or 'no good signature'})")
    if valid[0][11].upper() != fingerprint:
        die(f"{name}: the PGP signature was made by key {valid[0][11]}, the manifest pins {fingerprint}")
    return True


def key_file(t):
    """the key of a tool: a file of build_files/tools/keys, named without a path"""
    if t["key"] != os.path.basename(t["key"]) or t["key"].startswith("."):
        die(f"{t['name']}: the key '{t['key']}' must be a file name in build_files/tools/keys")
    return os.path.join(KEYS, t["key"])


def verify(t, base, tag, version, asset, data, work, digests):
    """returns a sentence for the lock file naming what was checked"""
    method = t["check"]
    if method == "rpm-signature":
        # no rpm in the container of this stage: build.sh checks the signature before it installs
        return "PGP signature of the RPM, checked in the image build with the key of the image"
    fmt = lambda s: s.format(version=version, tag=tag, asset=asset)
    if method == "pgp":
        # the signature covers the checksum list when the manifest names one, else the file itself
        # the key is a file of build_files/tools/keys, named without a path
        keyfile = key_file(t)
        sig_name = fmt(t["signature"])
        sig = fetch(base + sig_name)
        if "checksums" in t:
            sums_name = fmt(t["checksums"])
            sums = fetch(base + sums_name)
            pgp_verify(t["name"], sums, sig, keyfile, t["fingerprint"], work)
            want = parse_sums(sums.decode(), asset)
            if not want:
                die(f"{t['name']}: {asset} is not in the signed checksum list {sums_name}")
            if sha256(data) != want:
                die(f"{t['name']}: {asset} has SHA-256 {sha256(data)}, the signed list says {want}")
            what = f"PGP-signed checksum list ({sums_name}, signature {sig_name})"
        else:
            pgp_verify(t["name"], data, sig, keyfile, t["fingerprint"], work)
            what = f"PGP signature of the file itself ({sig_name})"
        extra = "; GitHub's recorded SHA-256 matches too" if check_digest(data, asset, digests) else ""
        return f"{what}, key {re.sub(chr(32), '', t['fingerprint']).upper()}{extra}"
    if method == "sigsum":
        keyfile = key_file(t)
        proof = fetch(base + asset + ".proof")
        pp = os.path.join(work, "proof")
        with open(pp, "wb") as fh:
            fh.write(proof)
        try:
            r = subprocess.run(["sigsum-verify", "-k", keyfile, "-P", t["policy"], pp], input=data, capture_output=True, check=False, timeout=300)
        except FileNotFoundError:
            die(f"{t['name']}: sigsum-verify is not installed, so the Sigsum proof cannot be checked")
        if r.returncode != 0:
            die(f"{t['name']}: the Sigsum proof of {asset} does not verify: " + r.stderr.decode(errors="replace")[-300:])
        extra = "; GitHub's recorded SHA-256 matches too" if check_digest(data, asset, digests) else ""
        return f"Sigsum proof ({asset}.proof), the project's key, policy {t['policy']}{extra}"
    if method == "sigstore":
        sums_name, bundle_name = fmt(t["checksums"]), fmt(t["bundle"])
        sums, bundle = fetch(base + sums_name), fetch(base + bundle_name)
        sp, bp = os.path.join(work, "sums"), os.path.join(work, "bundle.json")
        open(sp, "wb").write(sums)
        open(bp, "wb").write(bundle)
        r = subprocess.run(["cosign", "verify-blob", "--bundle", bp, "--certificate-identity-regexp", t["identity"],
                            "--certificate-oidc-issuer", OIDC_GITHUB, sp], capture_output=True, check=False)
        if r.returncode != 0:
            die(f"{t['name']}: the signature of {sums_name} is not valid for the project's release workflow: " + r.stderr.decode(errors="replace")[-300:])
        want = parse_sums(sums.decode(), asset)
        if not want:
            die(f"{t['name']}: {asset} is not in the signed checksum list {sums_name}")
        if sha256(data) != want:
            die(f"{t['name']}: {asset} has SHA-256 {sha256(data)}, the signed list says {want}")
        return f"signed checksum list ({sums_name}), cosign keyless, signer {t['identity']}"
    if method == "checksums":
        sums_name = fmt(t["checksums"])
        want = parse_sums(fetch(base + sums_name, binary=False), asset)
        if not want:
            die(f"{t['name']}: {asset} is not in the checksum list {sums_name}")
        if sha256(data) != want:
            die(f"{t['name']}: {asset} has SHA-256 {sha256(data)}, the project's checksum list says {want}")
        extra = "; GitHub's recorded SHA-256 matches too" if check_digest(data, asset, digests) else ""
        return f"checksum list of the same release ({sums_name}), not signed{extra}"
    if method == "sha256-file":
        txt = fetch(base + asset + ".sha256", binary=False).split()
        want = (txt[0] if txt else "").lower()
        if sha256(data) != want:
            die(f"{t['name']}: {asset} has SHA-256 {sha256(data)}, {asset}.sha256 says {want}")
        extra = "; GitHub's recorded SHA-256 matches too" if check_digest(data, asset, digests) else ""
        return f"{asset}.sha256 of the same release, not signed{extra}"
    if method == "github-digest":
        if not check_digest(data, asset, digests):
            die(f"{t['name']}: GitHub records no SHA-256 for {asset}, and the project publishes nothing else to check: refused")
        return "SHA-256 recorded by GitHub for the release file (the project publishes no signature or checksum list)"
    die(f"{t['name']}: unknown check '{method}'")


# unpack and install
def members(data, asset):
    """{path inside the archive: bytes or None for a folder}, with a leading './' removed"""
    out = {}
    if asset.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            for m in zf.infolist():
                out[m.filename.removeprefix("./")] = None if m.is_dir() else (zf.read(m), (m.external_attr >> 16) & 0o777)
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


def install(t, files, out, extra, archive=None):
    """lay out the files of one tool; returns what was installed. `extra(asset)` fetches another file of the same release (checked like the first), `archive()` the source of the tag"""
    done = []
    for item in t.get("install", []):
        to = item["to"]
        if t.get("source"):
            data = archive() if item.get("archive") else files[next(iter(files))][0]
            put(out, to, data, 0o644)
            done.append(f"/{to}")
            continue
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
        elif "generate" in item:
            exe = os.path.join(out, item["binary"])
            cmd = [exe if a == "{binary}" else a for a in item["generate"]]
            r = subprocess.run(cmd, capture_output=True, timeout=60, check=False)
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


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", help="the folder to lay the files out in (created; must be empty or missing)")
    ap.add_argument("--only", nargs="*", default=[], help="only these tools")
    ap.add_argument("--update-lock", action="store_true", help="write build_files/tools.lock.toml from the newest releases that are old enough")
    ap.add_argument("--list", action="store_true", help="show the version that would be taken of each tool and stop")
    a = ap.parse_args()
    tools = load_tools(a.only)
    if a.list:
        for t in tools:
            tag, published = newest_release(t["repo"], t["name"])
            print(f"{t['name']:12} {tag:12} {published[:10]}  {t['repo']}  ({t['check']})")
        return
    if a.update_lock:
        if a.out:
            ap.error("--update-lock writes the lock and nothing else: no --out")
        a.out = tempfile.mkdtemp()
    if not a.out:
        ap.error("--out is needed")
    if os.path.exists(a.out) and os.listdir(a.out):
        die(f"{a.out} is not empty")
    os.makedirs(a.out, exist_ok=True)
    lock = []
    locked = read_lock()
    taken = {}
    for t in tools:
        repo = t["repo"]
        entry = locked.get(t["name"])
        if a.update_lock:
            tag, published = newest_release(repo, t["name"])
        elif entry:
            tag, published = entry["tag"], entry["published"]
        else:
            say(f"!! {t['name']} is not locked: the newest release that is old enough is taken")
            tag, published = newest_release(repo, t["name"])
        why = blocked_versions(t["name"]).get(tag.removeprefix("v"))
        if why:
            die(f"{t['name']} {tag} is blocked ({why}): run the tools-lock workflow for another release")
        if t.get("source") and not entry and not a.update_lock:
            die(f"{t['name']} is compiled from source and is not locked: run fetch-tools.py --update-lock --only {t['name']}")
        # the same release as locked must still be the same files, also while the lock is updated
        pinned = entry if entry and entry["tag"] == tag else None
        hashes = {}
        taken[t["name"]] = {"tag": tag, "published": published, "sha256": hashes}
        prefix = t.get("tag_prefix", "v")
        version = tag[len(prefix):] if tag.startswith(prefix) else tag
        asset = t["asset"].format(version=version, tag=tag)
        base = t.get("base") or f"https://github.com/{repo}/releases/download/{tag}/"
        say(f"== {t['name']} {tag}: {asset}")
        with tempfile.TemporaryDirectory() as work:
            try:
                data = fetch(base + asset)
            except RuntimeError as e:
                die(f"{t['name']}: {e}")
            if pinned:
                check_locked(t["name"], pinned, asset, data)
            hashes[asset] = sha256(data)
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
            # an RPM and the source of a program are not unpacked here: the build does that
            whole = t["check"] == "rpm-signature" or t.get("source")
            files = {asset: (data, 0o644)} if whole else members(data, asset)
            def extra(name, t=t, base=base, digests=digests, tag=tag, version=version, pinned=pinned, hashes=hashes):
                """another file of the release (the completions of eza): it must pass the digest check, the project publishes nothing for it"""
                name = name.format(version=version, tag=tag)
                blob = fetch(base + name)
                if pinned:
                    check_locked(t["name"], pinned, name, blob)
                hashes[name] = sha256(blob)
                if not check_digest(blob, name, digests):
                    die(f"{t['name']}: GitHub records no SHA-256 for {name}: refused")
                return members(blob, name)

            def archive(t=t, repo=repo, tag=tag, pinned=pinned, hashes=hashes):
                """the source of the tag, which only the lock can vouch for"""
                name = f"{tag}.tar.gz"
                blob = fetch(f"https://github.com/{repo}/archive/refs/tags/{name}")
                if pinned:
                    check_locked(t["name"], pinned, name, blob)
                hashes[name] = sha256(blob)
                return blob
            try:
                done = install(t, files, a.out, extra, archive)
            except RuntimeError as e:
                die(f"{t['name']}: {e}")
        for d in done:
            say(f"   {d}")
        # a package is recorded in the rpm database: the lock file is the list of the tools that are
        # not packages
        if whole:
            continue
        lock.append({"name": t["name"], "repo": repo, "version": version, "tag": tag, "published": published, "file": asset, "url": base + asset,
                     "sha256": sha256(data), "checked": how, "installed": done})
    if a.update_lock:
        # --only updates those tools and keeps the others
        write_lock({**locked, **taken})
        say(f"{len(taken)} tools locked in {LOCKED}")
        return
    with open(os.path.join(a.out, "tools.lock.json"), "w") as fh:
        json.dump({"tools": lock}, fh, indent=2)
        fh.write("\n")
    say(f"{len(lock)} tools laid out in {a.out}")


if __name__ == "__main__":
    main()
