"""Download and check what the image build takes from outside: used by fetch-tools.py.

Everything here fails loudly (RuntimeError) and trusts nothing it cannot check: a download is
retried, a vendor key is accepted only with the fingerprint the tool description names, and an RPM
repository is followed from its index to the package, hash by hash (and signature by signature,
when the description names the vendor's key).
"""
import gzip
import hashlib
import os
import re
import subprocess
import tempfile
import time
import urllib.request
import xml.etree.ElementTree as ET

UA = "quarkos-build"
TIMEOUT = 60
NS = {"c": "http://linux.duke.edu/metadata/common", "r": "http://linux.duke.edu/metadata/repo"}


def fetch(url, binary=True):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    last = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                data = resp.read()
            return data if binary else data.decode()
        except Exception as e:  # network errors are retried, then reported
            last = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"download of {url} failed: {last}")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def vkey(v):
    """sortable key for a dotted version such as 2026.239.6882 or 0.85.1"""
    return tuple(int(p) if p.isdigit() else 0 for p in re.split(r"[.\-_+~]", str(v)))


def run_tool(cmd, **kw):
    try:
        return subprocess.run(cmd, capture_output=True, **kw)
    except OSError as e:
        raise RuntimeError(f"{cmd[0]} is needed to check the signature and could not be run: {e}")


class VendorKey:
    """the key downloaded from the vendor, accepted only if one of its fingerprints is the one the tool description names"""

    def __init__(self, src, workdir):
        self.fpr = re.sub(r"\s", "", src["gpg_fingerprint"]).upper()
        self.asc = os.path.join(workdir, "vendor-key.asc")
        with open(self.asc, "wb") as fh:
            fh.write(fetch(src["gpg_key"]))
        home = os.path.join(workdir, "gnupg")
        os.makedirs(home, mode=0o700)
        r = run_tool(["gpg", "--homedir", home, "--batch", "--no-tty", "--import", self.asc])
        if r.returncode != 0:
            raise RuntimeError("the vendor's key could not be read: " + r.stderr.decode(errors="replace")[:200])
        r = run_tool(["gpg", "--homedir", home, "--batch", "--with-colons", "--list-keys"])
        fprs = {line.split(":")[9].upper() for line in r.stdout.decode().splitlines() if line.startswith("fpr:")}
        if self.fpr not in fprs:
            raise RuntimeError(f"the key the vendor serves has the fingerprints {', '.join(sorted(fprs)) or 'none'}, not the {self.fpr} the tool description expects: refused")
        self.keyring = os.path.join(workdir, "vendor.gpg")
        r = run_tool(["gpg", "--homedir", home, "--batch", "--export"])
        with open(self.keyring, "wb") as fh:
            fh.write(r.stdout)

    def verify_detached(self, data, sig, workdir, what):
        d, s_ = os.path.join(workdir, "signed.bin"), os.path.join(workdir, "signed.sig")
        with open(d, "wb") as fh:
            fh.write(data)
        with open(s_, "wb") as fh:
            fh.write(sig)
        r = run_tool(["gpgv", "--status-fd", "1", "--keyring", self.keyring, s_, d])
        out = r.stdout.decode(errors="replace")
        ok = r.returncode == 0 and any(line.startswith("[GNUPG:] VALIDSIG") and self.fpr in line.upper() for line in out.splitlines())
        if not ok:
            raise RuntimeError(f"the signature of {what} is not valid for the vendor's key: refused")


def rpm_checksig(key, data, workdir, what):
    pkg = os.path.join(workdir, "pkg.rpm")
    with open(pkg, "wb") as fh:
        fh.write(data)
    db = os.path.join(workdir, "rpmdb")
    os.makedirs(db)
    r = run_tool(["rpmkeys", "--dbpath", db, "--import", key.asc])
    if r.returncode != 0:
        raise RuntimeError("could not import the vendor's key into a scratch rpm database: " + r.stderr.decode(errors="replace")[:200])
    r = run_tool(["rpmkeys", "--dbpath", db, "--checksig", pkg])
    out = (r.stdout + r.stderr).decode(errors="replace")
    if r.returncode != 0 or "signatures OK" not in out:
        raise RuntimeError(f"the signature of {what} does not check against the vendor's key ({out.strip()[:160]}): refused")


def rpm_index(src, key=None, workdir=None):
    base = src["base"].rstrip("/") + "/"
    repomd_raw = fetch(base + "repodata/repomd.xml")
    if key:
        key.verify_detached(repomd_raw, fetch(base + "repodata/repomd.xml.asc"), workdir, "the repository index (repomd.xml)")
    repomd = ET.fromstring(repomd_raw)
    prim = None
    for d in repomd.findall("r:data", NS):
        if d.get("type") == "primary":
            prim = (d.find("r:location", NS).get("href"), d.find("r:checksum", NS).text.strip().lower())
    if not prim:
        raise RuntimeError("repository has no primary metadata")
    raw = fetch(base + prim[0])
    if sha256(raw) != prim[1]:
        raise RuntimeError("repository metadata does not match the hash in repomd.xml")
    root = ET.fromstring(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)
    out = {}
    for p in root.findall("c:package", NS):
        if p.find("c:name", NS).text != src["package"]:
            continue
        if p.find("c:arch", NS).text not in ("x86_64", "noarch"):
            continue
        v = p.find("c:version", NS)
        ver = v.get("ver")
        ck = p.find("c:checksum", NS)
        if ck.get("type") != "sha256":
            continue
        out[ver] = (p.find("c:location", NS).get("href"), ck.text.strip().lower())
    return base, out


def rpm_latest(src):
    with tempfile.TemporaryDirectory() as wd:
        key = VendorKey(src, wd) if src.get("gpg_key") else None
        _, idx = rpm_index(src, key, wd)
    if not idx:
        raise RuntimeError(f"package {src['package']} not found in the repository")
    return max(idx, key=vkey)


def rpm_get(src, version):
    with tempfile.TemporaryDirectory() as wd:
        key = VendorKey(src, wd) if src.get("gpg_key") else None
        base, idx = rpm_index(src, key, wd)
        if version not in idx:
            raise RuntimeError(f"version {version} is not in the repository")
        href, want = idx[version]
        data = fetch(base + href)
        got = sha256(data)
        if got != want:
            raise RuntimeError(f"SHA-256 mismatch for {href}: expected {want}, got {got}")
        if key:
            rpm_checksig(key, data, wd, href)
            return data, "rpm", f"GPG signature of the repository index and of the package, key {key.fpr[-16:]} (fingerprint pinned in the tool description)", "signed"
    return data, "rpm", "SHA-256 from the repository index, which is itself unsigned (trust rests on HTTPS to the vendor)", "index"
