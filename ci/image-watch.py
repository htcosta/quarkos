"""Which packages of an image have a newer version in the repository they come from?

    image-watch.py --release N --stable FILE [--testing FILE] --out REPORT

FILE is the output of `cosign verify-attestation --type cyclonedx`: one JSON envelope on each line,
with the statement, and in it the SBOM, as base64. The sources are the repositories of SOURCES:
Fedora's updates of release N, with its security advisories, and the repositories of the vendors
whose packages the image installs. When stable is behind, REPORT gets the text of the issue and
BEHIND=N is printed; when it is up to date, nothing is. Whatever cannot be read is an error:
silence has to mean "up to date".
"""
import argparse
import base64
import gzip
import importlib.util
import io
import json
import os
import re
import sys
import tomllib
import urllib.request
import xml.etree.ElementTree as ET

# name, address ({release} is Fedora's), and the packages taken from it (None: all but the others')
SOURCES = (
    ("Fedora", "https://dl.fedoraproject.org/pub/fedora/linux/updates/{release}/Everything/x86_64", None),
    ("Brave", "https://brave-browser-rpm-release.s3.brave.com/x86_64", ("brave-origin", "brave-keyring")),
)
# packages the build takes from a GitHub release that is old enough (build_files/fetch-tools.py):
# they are compared with that one, not with the newest
RELEASES = (("mise", "jdx/mise"),)
ARCHES = ("x86_64", "noarch")
COMMON = "{http://linux.duke.edu/metadata/common}"
REPOMD = "{http://linux.duke.edu/metadata/repo}"
# what a version may hold: it ends up in an issue
PART = re.compile(r"[A-Za-z0-9._+~^]+")
# an issue body has a limit of 65536 characters
ROWS = 200


def _segments(text):
    return re.findall(r"~|\^|\d+|[A-Za-z]+", text)


def vercmp(a, b):
    """rpm's order of two version or release strings: -1, 0 or 1"""
    left, right = _segments(a), _segments(b)
    for i in range(max(len(left), len(right))):
        x = left[i] if i < len(left) else None
        y = right[i] if i < len(right) else None
        # "~" sorts before everything, even the end: 1.0~rc1 is older than 1.0
        if x == "~" or y == "~":
            if x != y:
                return -1 if x == "~" else 1
            continue
        # "^" sorts after the end and before anything else: 1.0 < 1.0^git1 < 1.0.1
        if x == "^" or y == "^":
            if x == y:
                continue
            if x is None:
                return -1
            if y is None:
                return 1
            return -1 if x == "^" else 1
        if x is None or y is None:
            return -1 if x is None else 1
        if x.isdigit() != y.isdigit():
            return 1 if x.isdigit() else -1
        if x.isdigit():
            x, y = int(x), int(y)
        if x != y:
            return -1 if x < y else 1
    return 0


def compare(a, b):
    """two (epoch, version, release)"""
    if a[0] != b[0]:
        return -1 if a[0] < b[0] else 1
    return vercmp(a[1], b[1]) or vercmp(a[2], b[2])


def evr(epoch, version, release):
    if not PART.fullmatch(version) or not PART.fullmatch(release):
        raise ValueError(f"not a version: {version!r}-{release!r}")
    return (int(epoch or 0), version, release)


def show(value):
    return (f"{value[0]}:" if value[0] else "") + f"{value[1]}-{value[2]}"


def newest_of(found, key, value):
    if key not in found or compare(value, found[key]) > 0:
        found[key] = value


def image_packages(lines):
    """{(name, arch): evr} of the rpm packages in the SBOM"""
    found = {}
    for line in lines:
        if not line.strip():
            continue
        statement = json.loads(base64.b64decode(json.loads(line)["payload"]))
        for component in statement["predicate"].get("components", []):
            purl = component.get("purl", "")
            if not purl.startswith("pkg:rpm/") or component.get("name") == "gpg-pubkey":
                continue
            arch = re.search(r"[?&]arch=([A-Za-z0-9_]+)", purl)
            if not arch or arch.group(1) not in ARCHES:
                continue
            text, _, release = component["version"].rpartition("-")
            epoch, _, version = text.rpartition(":")
            if not epoch:
                in_purl = re.search(r"[?&]epoch=(\d+)", purl)
                epoch = in_purl.group(1) if in_purl else 0
            newest_of(found, (component["name"], arch.group(1)), evr(epoch, version, release))
    if not found:
        raise ValueError("the SBOM names no rpm package")
    return found


def metadata_paths(repomd):
    found = {}
    for data in ET.fromstring(repomd).findall(f"{REPOMD}data"):
        href = data.find(f"{REPOMD}location").get("href")
        if not re.fullmatch(r"repodata/[A-Za-z0-9._-]+", href):
            raise ValueError(f"unexpected path in a repository: {href!r}")
        found[data.get("type")] = href
    if "primary" not in found:
        raise ValueError("a repository lists no primary metadata")
    return found


def open_metadata(path, data):
    if path.endswith(".gz"):
        return gzip.GzipFile(fileobj=io.BytesIO(data))
    if path.endswith(".zst"):
        from compression import zstd  # Python 3.14, what the stage installs
        return io.BytesIO(zstd.decompress(data))
    return io.BytesIO(data)


def repo_packages(stream, wanted, blocked=frozenset()):
    """{(name, arch): evr} of the newest of each wanted package"""
    found = {}
    for _, element in ET.iterparse(stream):
        if element.tag != f"{COMMON}package":
            continue
        key = (element.findtext(f"{COMMON}name"), element.findtext(f"{COMMON}arch"))
        if key in wanted and f"{key[0]}@{element.find(f'{COMMON}version').get('ver')}" not in blocked:
            version = element.find(f"{COMMON}version")
            newest_of(found, key, evr(version.get("epoch"), version.get("ver"), version.get("rel")))
        element.clear()
    return found


def security_fixes(stream, have):
    """{(name, arch): [advisory, ...]} of the security advisories the image does not have"""
    found = {}
    for _, element in ET.iterparse(stream):
        if element.tag != "update":
            continue
        if element.get("type") == "security":
            advisory = element.findtext("id", "")
            for package in element.iter("package"):
                key = (package.get("name"), package.get("arch"))
                if key in have and compare(evr(package.get("epoch"), package.get("version"), package.get("release")), have[key]) > 0:
                    found.setdefault(key, set()).add(advisory if re.fullmatch(r"[A-Za-z0-9-]+", advisory) else "?")
        element.clear()
    return {key: sorted(value) for key, value in found.items()}


def fetch(url):
    with urllib.request.urlopen(url, timeout=120) as answer:
        return answer.read()


def blocked_list():
    """NAME@VERSION that a build does not take: they are nothing to be behind on"""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "build_files", "blocked.toml")
    with open(path, "rb") as fh:
        return frozenset(tomllib.load(fh).get("blocked", {}))


def repository(release, have, get):
    """the newest version of each package of the image, and the security advisories it lacks"""
    newest, advisories = {}, {}
    vendors = {name for _, _, names in SOURCES if names for name in names} | {name for name, _ in RELEASES}
    for source, url, names in SOURCES:
        base = url.format(release=release)
        wanted = {key for key in have if (key[0] in names if names else key[0] not in vendors)}
        if not wanted:
            continue
        paths = metadata_paths(get(f"{base}/repodata/repomd.xml"))
        found = repo_packages(open_metadata(paths["primary"], get(f"{base}/{paths['primary']}")), wanted, blocked_list())
        # a vendor's repository has all its versions: a package it does not list means that the
        # address or the name changed. Fedora's updates hold only what changed since the release
        if names and wanted - set(found):
            raise ValueError(f"{source} does not list {sorted(k[0] for k in wanted - set(found))}")
        newest.update({key: (source, value) for key, value in found.items()})
        if "updateinfo" in paths:
            advisories.update(security_fixes(open_metadata(paths["updateinfo"], get(f"{base}/{paths['updateinfo']}")), have))
    return newest, advisories


def build_takes(repo, name):
    """the version of the GitHub release that a build would take now"""
    here = os.path.dirname(os.path.abspath(__file__))
    spec = importlib.util.spec_from_file_location("fetch_tools", os.path.join(here, "..", "build_files", "fetch-tools.py"))
    tools = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tools)
    entry = tools.read_lock().get(name)
    if entry and entry["tag"].removeprefix("v") not in tools.blocked_versions(name):
        tag = entry["tag"]
    else:
        tag = tools.newest_release(repo, name)[0]
    return tag.removeprefix("v")


def releases(have, choose):
    found = {}
    for name, repo in RELEASES:
        for key in have:
            if key[0] == name:
                # "1" is the RPM release of these packages
                found[key] = (name, evr(0, choose(repo, name), "1"))
    return found


def behind(have, newest, advisories, testing):
    rows = []
    for key, (source, value) in newest.items():
        if compare(value, have[key]) <= 0:
            continue
        in_testing = bool(testing) and key in testing and compare(testing[key], value) >= 0
        rows.append({"name": key[0], "source": source, "have": show(have[key]), "new": show(value),
                     "security": advisories.get(key, []), "testing": in_testing})
    return sorted(rows, key=lambda r: (not r["security"], r["source"] == "Fedora", r["name"]))


def report(rows):
    security = [r for r in rows if r["security"]]
    waiting = [r for r in rows if not r["testing"]]
    out = [f"**{len(rows)} packages on stable are behind, {len(security)} of them with a security advisory.**", ""]
    if not waiting:
        out.append("The image on testing has all of them: promote it. A fix that cannot wait two days is promoted with skip_wait and a reason.")
    else:
        out.append(f"{len(waiting)} are not in testing either: cut a release (mise run release).")
    out += ["", "| package | source | on stable | newest | security | in testing |", "|---|---|---|---|---|---|"]
    out += [f"| {r['name']} | {r['source']} | {r['have']} | {r['new']} | {', '.join(r['security'])} | {'yes' if r['testing'] else ''} |"
            for r in rows[:ROWS]]
    if len(rows) > ROWS:
        out.append(f"\n{len(rows) - ROWS} more are not listed.")
    return "\n".join(out) + "\n"


def main(argv, get=fetch, choose=build_takes):
    parser = argparse.ArgumentParser()
    parser.add_argument("--release", required=True, type=int)
    parser.add_argument("--stable", required=True)
    parser.add_argument("--testing")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv[1:])
    # the path is the argument of the stage that runs this, not of a person or a download
    with open(args.stable, encoding="utf-8") as f:  # nosemgrep: python-path-traversal
        have = image_packages(f)
    testing = {}
    if args.testing:
        # the path is the argument of the stage that runs this, not of a person or a download
        with open(args.testing, encoding="utf-8") as f:  # nosemgrep: python-path-traversal
            testing = image_packages(f)
    newest, advisories = repository(args.release, have, get)
    newest.update(releases(have, choose))
    rows = behind(have, newest, advisories, testing)
    print(f"{len(have)} packages in the image, {len(rows)} behind", file=sys.stderr)
    if rows:
        # the path is the argument of the stage that runs this, not of a person or a download
        with open(args.out, "w", encoding="utf-8") as f:  # nosemgrep: python-path-traversal
            f.write(report(rows))
        print(f"BEHIND={len(rows)}")


if __name__ == "__main__":
    main(sys.argv)
