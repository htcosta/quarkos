#!/usr/bin/env python3
"""Build the add-ons package of quarkos addons from a folder of add-ons, as an OCI image layout:
one layer with index.toml and the add-ons, and the same bytes for the same input, so a second
publish of a commit is the same image. The package is checked with the code that reads it on a
machine (system_files/usr/share/quarkos/addonpkg.py): what a machine would refuse is not built.

    addons-package.py --addons DIR --serial N --out LAYOUT
"""
import argparse
import gzip
import hashlib
import io
import json
import os
import sys
import tarfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "system_files", "usr", "share", "quarkos"))
import addonpkg  # noqa: E402

LABELS = {"org.opencontainers.image.source": "https://github.com/htcosta/quarkos",
          "org.opencontainers.image.description": "The add-ons of quarkos addons (data only, not a runnable image)"}


def files_in(folder, serial):
    """{path in the package: bytes}"""
    files = {"index.toml": f"format = {addonpkg.FORMAT}\nserial = {serial}\n".encode()}
    for dp, dirs, names in os.walk(folder):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for n in names:
            path = os.path.join(dp, n)
            rel = os.path.relpath(path, folder)
            if os.path.islink(path) or not addonpkg.MEMBER_RE.fullmatch(rel):
                raise SystemExit(f"{rel} does not belong in an add-ons package")
            with open(path, "rb") as fh:
                files[rel] = fh.read()
    for name in sorted({p.split("/")[0] for p in files if "/" in p and not p.startswith("keys/")}):
        addonpkg.read_addon(os.path.join(folder, name))
    return files


def tar_gz(files):
    """(the gzipped tar, the digest of the tar)"""
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for name in sorted(files):
            info = tarfile.TarInfo(name)
            info.size, info.mode, info.mtime = len(files[name]), 0o644, 0
            tar.addfile(info, io.BytesIO(files[name]))
    out = io.BytesIO()
    with gzip.GzipFile(filename="", fileobj=out, mode="wb", mtime=0) as fh:
        fh.write(raw.getvalue())
    return out.getvalue(), hashlib.sha256(raw.getvalue()).hexdigest()


def build(folder, serial, out):
    """write the OCI layout to out; the digest of the image"""
    files = files_in(folder, serial)
    layer, diff_id = tar_gz(files)
    # what a machine checks, checked here
    assert addonpkg.check(addonpkg.files_of(gzip.decompress(layer))) == serial
    if len(layer) > addonpkg.MAX_LAYER:
        raise SystemExit("the package is larger than a machine takes")
    blobs = os.path.join(out, "blobs", "sha256")
    os.makedirs(blobs)

    def blob(data, kind, **more):
        digest = hashlib.sha256(data).hexdigest()
        with open(os.path.join(blobs, digest), "wb") as fh:
            fh.write(data)
        return {"mediaType": "application/vnd.oci.image." + kind, "digest": "sha256:" + digest, "size": len(data), **more}

    def as_json(value):
        return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()

    config = {"architecture": "amd64", "os": "linux", "config": {"Labels": LABELS},
              "rootfs": {"type": "layers", "diff_ids": ["sha256:" + diff_id]}}
    manifest = {"schemaVersion": 2, "mediaType": "application/vnd.oci.image.manifest.v1+json",
                "config": blob(as_json(config), "config.v1+json"), "layers": [blob(layer, "layer.v1.tar+gzip")],
                "annotations": LABELS}
    top = blob(as_json(manifest), "manifest.v1+json")
    with open(os.path.join(out, "index.json"), "wb") as fh:
        fh.write(as_json({"schemaVersion": 2, "manifests": [top]}))
    with open(os.path.join(out, "oci-layout"), "w") as fh:
        fh.write('{"imageLayoutVersion":"1.0.0"}')
    return top["digest"]


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--addons", required=True)
    ap.add_argument("--serial", type=int, required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if a.serial < 1:
        ap.error("the serial is a positive number")
    print(build(a.addons, a.serial, a.out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
