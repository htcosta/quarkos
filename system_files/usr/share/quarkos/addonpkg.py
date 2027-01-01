"""The add-ons package of quarkos addons: one signed OCI image that holds all add-ons.

The image of the system keeps only the mechanism and the public key. The package is fetched with skopeo,
which checks the sigstore signature before it downloads anything, and is stored under
<add-ons root>/.package. What it holds is data only:

  index.toml       format = 1 (what this program can read) and serial = N (only ever goes up)
  <name>/          one add-on per folder: addon.toml, and next to it what the add-on brings as files
                   (units/, user-units/, support/, keys/), see read_addon
  <name>.toml      or one add-on in a single file, with those as text (your own in addons.d, too)

Without the public key on the machine the whole feature is off and the add-ons of the image are used.
Environment (tests): QUARKOS_ADDONS_SOURCE, QUARKOS_ADDONS_KEY, QUARKOS_SKOPEO.
"""
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import time
import tomllib
import zlib

SOURCE = os.environ.get("QUARKOS_ADDONS_SOURCE", "ghcr.io/htcosta/quarkos-addons:latest")
KEY = os.environ.get("QUARKOS_ADDONS_KEY", "/etc/pki/containers/quarkos-addons-cosign.pub")
SKOPEO = os.environ.get("QUARKOS_SKOPEO", "skopeo")
FORMAT = 1
# add-ons are a few kilobytes each: these are far above that and far below what could hurt
MAX_LAYER = 1024 * 1024
MAX_TAR = 4 * 1024 * 1024
MAX_FILE = 256 * 1024
MAX_MEMBERS = 500
# no part of a path starts with a dot, so none leads upwards
NAME = r"[a-z0-9][a-z0-9-]{0,30}"
PART = r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}"
FOLDERS = r"(?:support|units|user-units|keys)"
MEMBER_RE = re.compile(rf"{NAME}\.toml|keys/{PART}|{NAME}/addon\.toml|{NAME}/{FOLDERS}/{PART}(?:/{PART})?")
FOLDER_RE = re.compile(rf"keys|{NAME}(?:/{FOLDERS}(?:/{PART})?)?")
DIGEST_RE = re.compile(r"sha256:([0-9a-f]{64})")


class PackageError(Exception):
    """why a package was not taken; what is on the machine stays as it is"""


def texts_of(folder):
    """(path below folder, text) of every file in it, in a stable order"""
    for dp, dirs, files in os.walk(folder):
        dirs.sort()
        for f in sorted(files):
            path = os.path.join(dp, f)
            with open(path, encoding="utf-8") as fh:
                yield os.path.relpath(path, folder), fh.read()


def read_addon(path):
    """an add-on as one dict, from a folder or a single .toml file. In a folder, addon.toml says what
    the add-on is, and what it brings are files:
      units/<unit>.service      the service that [unit] names (or it comes from the vendor's package)
      units/<unit>.service.d/   drop-ins of that service
      units/<other>.service     more units, started by it
      user-units/               units of the user session
      support/                  scripts and other files; those that start with #! are executable
    A ValueError when a file has no place there."""
    if not os.path.isdir(path):
        with open(path, "rb") as fh:
            return tomllib.load(fh)
    with open(os.path.join(path, "addon.toml"), "rb") as fh:
        addon = tomllib.load(fh)
    for rel, text in texts_of(os.path.join(path, "support")):
        addon.setdefault("support", {})[rel] = {"exec": text.startswith("#!"), "text": text}
    for rel, text in texts_of(os.path.join(path, "user-units")):
        addon.setdefault("user_units", {})[rel] = text
    unit = addon.get("unit")
    for rel, text in texts_of(os.path.join(path, "units")):
        if not unit or "name" not in unit:
            raise ValueError("units/ needs a [unit] with a name")
        parent, _, leaf = rel.rpartition("/")
        if parent == unit["name"] + ".d" and leaf.endswith(".conf"):
            unit.setdefault("dropins", {})[leaf[:-5]] = text
        elif not parent and leaf == unit["name"]:
            unit["text"] = text
        elif not parent and leaf.endswith(".service"):
            unit.setdefault("extra", {})[leaf] = text
        else:
            raise ValueError(f"units/{rel} is not the unit, a drop-in of it or another service")
    return addon


def configured():
    return bool(SOURCE) and os.path.isfile(KEY)


def base(root):
    return os.path.join(root, ".package")


def read_index(text):
    """the serial of an index.toml that this program can read"""
    try:
        index = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise PackageError(f"index.toml does not parse: {e}") from None
    if index.get("format") != FORMAT:
        raise PackageError(f"package format {index.get('format')!r}: this system reads format {FORMAT}, update quarkos")
    serial = index.get("serial")
    if type(serial) is not int or serial < 1:
        raise PackageError("index.toml has no serial number")
    return serial


def stored(root):
    """(folder, serial) of the package in use, or None. A package that a newer system stored in a format
    this one cannot read counts as none."""
    if not configured():
        return None
    folder = os.path.realpath(os.path.join(base(root), "current"))
    try:
        with open(os.path.join(folder, "index.toml"), encoding="utf-8") as fh:
            return folder, read_index(fh.read())
    except (OSError, UnicodeDecodeError, PackageError):
        return None


def read_state(root):
    try:
        with open(os.path.join(base(root), "state.json")) as fh:
            state = json.load(fh)
        return state if isinstance(state, dict) else {}
    except (OSError, ValueError):
        return {}


def write_state(root, state):
    path = os.path.join(base(root), "state.json")
    with open(path + ".tmp", "w") as fh:
        json.dump(state, fh, indent=1)
        fh.write("\n")
    os.chmod(path + ".tmp", 0o644)
    os.replace(path + ".tmp", path)


def record_error(root, error):
    os.makedirs(base(root), exist_ok=True)
    write_state(root, dict(read_state(root), error=str(error)[:300], checked=int(time.time())))


def copy_signed(work):
    """copy the package from the registry into work/image; skopeo refuses it unless our key signed it"""
    repo = SOURCE.split("@")[0]
    if ":" in repo.rsplit("/", 1)[-1]:
        repo = repo.rsplit(":", 1)[0]
    # a policy and registry settings of our own: nothing under /etc/containers can weaken the check
    policy = {"default": [{"type": "reject"}], "transports": {"docker": {repo: [
        {"type": "sigstoreSigned", "keyPath": KEY, "signedIdentity": {"type": "matchRepository"}}]}}}
    settings = os.path.join(work, "registries.d")
    os.makedirs(settings)
    with open(os.path.join(settings, "addons.yaml"), "w") as fh:
        # JSON is YAML: cosign keeps its signatures next to the image, this says to read them
        json.dump({"docker": {repo: {"use-sigstore-attachments": True}}}, fh)
    with open(os.path.join(work, "policy.json"), "w") as fh:
        json.dump(policy, fh)
    image = os.path.join(work, "image")
    cmd = [SKOPEO, "--policy", os.path.join(work, "policy.json"), "--registries.d", settings, "--command-timeout", "5m",
           "copy", "--quiet", "--src-no-creds", f"docker://{SOURCE}", f"dir:{image}"]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=360, check=False, env=dict(os.environ, HOME=work))
    except (OSError, subprocess.TimeoutExpired) as e:
        raise PackageError(f"skopeo: {e}") from None
    if p.returncode != 0:
        lines = p.stderr.strip().splitlines()
        raise PackageError(lines[-1] if lines else f"skopeo ended with status {p.returncode}")
    return image


def read_limited(path, limit):
    with open(path, "rb") as fh:
        data = fh.read(limit + 1)
    if len(data) > limit:
        raise PackageError(f"{os.path.basename(path)[:20]} is larger than an add-ons package may be")
    return data


def layer_of(image):
    """(the tar of the one layer, the digest of the image manifest)"""
    try:
        raw = read_limited(os.path.join(image, "manifest.json"), MAX_LAYER)
        layers = json.loads(raw)["layers"]
        if len(layers) != 1:
            raise PackageError(f"the package has {len(layers)} layers, not one")
        m = DIGEST_RE.fullmatch(layers[0]["digest"])
        if not m:
            raise PackageError("the layer has no sha256 digest")
        blob = read_limited(os.path.join(image, m.group(1)), MAX_LAYER)
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise PackageError(f"not a package image: {e}") from None
    if hashlib.sha256(blob).hexdigest() != m.group(1):
        raise PackageError("the layer does not match its digest")
    if blob[:2] == b"\x1f\x8b":
        try:
            with gzip.GzipFile(fileobj=io.BytesIO(blob)) as fh:
                blob = fh.read(MAX_TAR + 1)
        except (OSError, EOFError, zlib.error) as e:
            raise PackageError(f"the layer does not unpack: {e}") from None
    if len(blob) > MAX_TAR:
        raise PackageError("the package unpacks to more than an add-ons package may")
    return blob, "sha256:" + hashlib.sha256(raw).hexdigest()


def files_of(tar):
    """{path: bytes} of the package. Nothing is extracted by tarfile: only plain files with the names a
    package may have are read, and anything else (a link, another path) refuses the whole package."""
    files = {}
    try:
        with tarfile.open(fileobj=io.BytesIO(tar), mode="r:") as t:
            for count, member in enumerate(t, 1):
                if count > MAX_MEMBERS:
                    raise PackageError("the package has too many files")
                name = member.name.removeprefix("./").rstrip("/")
                if member.isdir() and (name in ("", ".") or FOLDER_RE.fullmatch(name)):
                    continue
                if not member.isreg() or not (name == "index.toml" or MEMBER_RE.fullmatch(name)):
                    raise PackageError(f"{member.name[:60]!r} does not belong in an add-ons package")
                if member.size > MAX_FILE or name in files:
                    raise PackageError(f"{name} is too large or there twice")
                files[name] = t.extractfile(member).read()
    except tarfile.TarError as e:
        raise PackageError(f"the layer is not a tar: {e}") from None
    return files


def check(files):
    """the serial of a package whose files all read"""
    if "index.toml" not in files:
        raise PackageError("no index.toml")
    try:
        serial = read_index(files["index.toml"].decode())
        for name, data in files.items():
            parts = name.split("/")
            if (len(parts) == 1 and name.endswith(".toml")) or parts[1:] == ["addon.toml"]:
                tomllib.loads(data.decode())
            elif len(parts) > 2 and parts[1] != "keys":
                data.decode()
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
        raise PackageError(f"a file of the package does not parse: {e}") from None
    return serial


def download(root):
    """(files, serial, digest) of the newest package, signature and content checked"""
    os.makedirs(base(root), exist_ok=True)
    work = tempfile.mkdtemp(prefix=".fetch-", dir=base(root))
    try:
        tar, digest = layer_of(copy_signed(work))
        files = files_of(tar)
        return files, check(files), digest
    finally:
        shutil.rmtree(work, ignore_errors=True)


def is_newer(root, serial, digest):
    """whether a checked package replaces the one in use; an older one is an error (the caller holds the
    lock of quarkos addons)"""
    state = read_state(root)
    now = stored(root)
    seen = max(state.get("serial") or 0, now[1] if now else 0)
    if serial < seen:
        raise PackageError(f"the registry offers package {serial}, older than {seen}: refused")
    if serial == seen and state.get("digest") not in (None, digest):
        raise PackageError(f"the registry offers another package with serial {serial}: refused")
    return serial > seen or not now


def switch(root, files, serial, digest):
    """make a checked package the one in use (the caller holds the lock of quarkos addons)"""
    top = base(root)
    name = f"serial-{serial}"
    new = tempfile.mkdtemp(prefix=".new-", dir=top)
    os.makedirs(os.path.join(new, "keys"))
    for path, data in files.items():
        os.makedirs(os.path.dirname(os.path.join(new, path)), exist_ok=True)
        with open(os.path.join(new, path), "wb") as fh:
            fh.write(data)
        os.chmod(os.path.join(new, path), 0o644)
    for folder in [top] + [dp for dp, _, _ in os.walk(new)]:
        os.chmod(folder, 0o755)
    shutil.rmtree(os.path.join(top, name), ignore_errors=True)
    os.rename(new, os.path.join(top, name))
    # the serial is recorded before the switch: a crash in between cannot let an older package in
    write_state(root, {"serial": serial, "digest": digest, "checked": int(time.time())})
    before = os.path.basename(os.path.realpath(os.path.join(top, "current")))
    link = os.path.join(top, "current.new")
    if os.path.lexists(link):
        os.unlink(link)
    os.symlink(name, link)
    os.replace(link, os.path.join(top, "current"))
    # the one before stays for a command that is reading it right now
    for entry in os.listdir(top):
        if entry.startswith(("serial-", ".new-")) and entry not in (name, before):
            shutil.rmtree(os.path.join(top, entry), ignore_errors=True)
