"""Compares the newest brave-origin of Brave's repository with the one in an image's SBOM.

    brave-watch.py ATTESTATIONS

ATTESTATIONS is the output of `cosign verify-attestation --type cyclonedx`: one JSON envelope on
each line, with the statement, and in it the SBOM, as base64. Prints NEW_VERSION=V and
IMAGE_VERSION=V when Brave has a newer version than the image, and nothing when it has not. A
version that cannot be read on either side is an error: silence has to mean "up to date".
"""
import base64
import gzip
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET

PACKAGE = "brave-origin"
REPO = "https://brave-browser-rpm-release.s3.brave.com/x86_64"
# version-release, digits and dots only: what is printed ends up in a shell file and an issue
VERSION = re.compile(r"\d+(\.\d+)*-\d+")
COMMON = "{http://linux.duke.edu/metadata/common}"
REPOMD = "{http://linux.duke.edu/metadata/repo}"


def key(version):
    return tuple(int(part) for part in re.split(r"[.-]", version))


def checked(version):
    if not VERSION.fullmatch(version):
        raise ValueError(f"not a version of {PACKAGE}: {version!r}")
    return version


def image_version(lines):
    """The version in the SBOM. Several attestations of one image: the newest version counts."""
    found = []
    for line in lines:
        if not line.strip():
            continue
        statement = json.loads(base64.b64decode(json.loads(line)["payload"]))
        for component in statement["predicate"].get("components", []):
            if component.get("name") == PACKAGE and component.get("purl", "").startswith("pkg:rpm/"):
                # an rpm version can carry an epoch ("1:2.3-4"), which Brave's do not use
                found.append(checked(component["version"].split(":")[-1]))
    if not found:
        raise ValueError(f"{PACKAGE} is not in the SBOM of the image")
    return max(found, key=key)


def primary_path(repomd):
    for data in ET.fromstring(repomd).findall(f"{REPOMD}data"):
        if data.get("type") == "primary":
            href = data.find(f"{REPOMD}location").get("href")
            if re.fullmatch(r"repodata/[A-Za-z0-9._-]+", href):
                return href
    raise ValueError("the repository lists no primary metadata")


def repo_version(primary):
    found = []
    for package in ET.fromstring(primary).findall(f"{COMMON}package"):
        if package.findtext(f"{COMMON}name") != PACKAGE or package.findtext(f"{COMMON}arch") != "x86_64":
            continue
        version = package.find(f"{COMMON}version")
        found.append(checked(f"{version.get('ver')}-{version.get('rel')}"))
    if not found:
        raise ValueError(f"{PACKAGE} is not in the repository")
    return max(found, key=key)


def decompress(path, data):
    if path.endswith(".gz"):
        return gzip.decompress(data)
    if path.endswith(".zst"):
        from compression import zstd  # Python 3.14, what the stage installs
        return zstd.decompress(data)
    return data


def fetch(path):
    with urllib.request.urlopen(f"{REPO}/{path}", timeout=60) as answer:
        return answer.read()


def main(argv, get=fetch):
    with open(argv[1], encoding="utf-8") as attestations:
        have = image_version(attestations)
    path = primary_path(get("repodata/repomd.xml"))
    newest = repo_version(decompress(path, get(path)))
    print(f"image: {have}, Brave's repository: {newest}", file=sys.stderr)
    if key(newest) > key(have):
        print(f"NEW_VERSION={newest}\nIMAGE_VERSION={have}")


if __name__ == "__main__":
    main(sys.argv)
