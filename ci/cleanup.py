#!/usr/bin/python3
"""Which published images are old, and (with --delete) remove them. ci/stages/cleanup.sh runs it.

Kept: what the tags stable and testing point to, the newest releases, candidates that were not
promoted and builds of main (ci/policy/cleanup.toml), and anything this program does not know: an
untagged version, another tag, a version without a release page. A signature and an attestation go
with their image. The page of a candidate that was never promoted goes with its images; the git tag
stays. A deletion cannot be undone from here, so nothing is removed without --delete.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tomllib

HERE = os.path.dirname(os.path.abspath(__file__))
VERSION = re.compile(r"^\d{8}\.\d+$")
CANDIDATE = re.compile(r"^sha-[0-9a-f]{7,40}$")
# the tags cosign stores a signature and an attestation under
ATTACHED = re.compile(r"^sha256-([0-9a-f]{64})\.(sig|att|sbom)$")


def order(version):
    day, n = version.split(".")
    return int(day), int(n)


def keep_counts(path=os.path.join(HERE, "policy", "cleanup.toml")):
    with open(path, "rb") as f:
        keep = tomllib.load(f)["keep"]
    for name, least in (("stable", 2), ("testing", 1), ("candidates", 1), ("base", 1)):
        if not isinstance(keep.get(name), int) or keep[name] < least:
            raise ValueError(f"cleanup.toml: keep.{name} is a number of at least {least}")
    return keep


def plan(versions, releases, keep):
    """(what to delete, versions that go) of one package.

    versions: [{"id", "digest", "tags", "created"}]; releases: {tag: is it a pre-release}.
    """
    present = {tag for v in versions for tag in v["tags"]}
    old = set()
    for name, prerelease in (("stable", False), ("testing", True)):
        with_image = sorted((t for t, pre in releases.items() if pre is prerelease and t in present and VERSION.match(t)), key=order, reverse=True)
        old.update(with_image[keep[name]:])
    images = [v for v in versions if v["tags"] and not any(ATTACHED.match(t) for t in v["tags"])]
    builds = sorted((v for v in images if all(CANDIDATE.match(t) for t in v["tags"])), key=lambda v: v["created"], reverse=True)
    old_builds = {v["id"] for v in builds[keep["candidates"]:]}

    gone = []
    for v in images:
        if v["id"] in old_builds:
            gone.append(v)
        # an image goes when it carries an old release and nothing that is still wanted
        elif old.intersection(v["tags"]) and all(t in old or CANDIDATE.match(t) for t in v["tags"]):
            gone.append(v)

    left = {v["digest"] for v in versions} - {v["digest"] for v in gone}
    attached = []
    for v in versions:
        subjects = [ATTACHED.match(t) for t in v["tags"]]
        if v["tags"] and all(subjects) and not any(f"sha256:{m.group(1)}" in left for m in subjects):
            attached.append(v)
    # the images first: a run that stops half way leaves signatures, which the next run removes
    return gone + attached, sorted({t for v in gone for t in v["tags"] if t in old}, key=order)


def pinned_base(path=os.path.join(HERE, os.pardir, "Containerfile")):
    """the digests of our copy of the base image that the Containerfile pins"""
    with open(path, encoding="utf-8") as f:
        return set(re.findall(r"^FROM ghcr\.io/\S+-base:\S+@(sha256:[0-9a-f]{64})", f.read(), re.M))


def plan_base(versions, pinned, keep):
    """the copies of the base image that go: all but the newest and the pinned ones"""
    tagged = sorted((v for v in versions if v["tags"]), key=lambda v: v["created"], reverse=True)
    return [v for v in tagged[keep["base"]:] if v["digest"] not in pinned]


def gh(*args):
    return subprocess.run(["gh", "api", *args], capture_output=True, text=True, check=True).stdout


def lines(path, shape):
    return [json.loads(line) for line in gh("--paginate", path, "--jq", f".[] | {shape}").splitlines() if line]


def package_versions(owner, package):
    return lines(f"users/{owner}/packages/container/{package}/versions?per_page=100",
                 "{id, digest: .name, tags: .metadata.container.tags, created: .created_at}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--delete", action="store_true", help="remove, and not only list")
    args = parser.parse_args(argv)
    repository = os.environ["GITHUB_REPOSITORY"]
    owner, name = repository.split("/")
    keep = keep_counts()

    pages = lines(f"repos/{repository}/releases?per_page=100", "{id, tag: .tag_name, prerelease, draft}")
    releases = {p["tag"]: p["prerelease"] for p in pages if not p["draft"]}
    if not any(pre is False for pre in releases.values()):
        print("no release is listed: that cannot be right, nothing is removed")
        return 1

    packages = {package: package_versions(owner, package) for package in (name, f"{name}-installer")}
    if not any("stable" in v["tags"] for v in packages[name]):
        print(f"no version of {name} has the tag stable: that cannot be right, nothing is removed")
        return 1

    word = "removed" if args.delete else "would be removed"
    dropped, kept_tags = set(), set()
    for package, versions in packages.items():
        gone, old = plan(versions, releases, keep)
        ids = {v["id"] for v in gone}
        untagged = sum(1 for v in versions if not v["tags"])
        print(f"\n## {package}: {len(gone)} of {len(versions)} versions {word} ({untagged} untagged are left alone)")
        for v in gone:
            print(f"- {' '.join(v['tags'])} ({v['digest'][:19]})")
            if args.delete:
                gh("--method", "DELETE", f"users/{owner}/packages/container/{package}/versions/{v['id']}")
        dropped.update(old)
        kept_tags.update(t for v in versions if v["id"] not in ids for t in v["tags"])

    pinned = pinned_base()
    if pinned:
        copies = package_versions(owner, f"{name}-base")
        if not pinned <= {v["digest"] for v in copies}:
            print(f"\nthe pinned copy is not among the versions of {name}-base: that cannot be right, none of them is removed")
            return 1
        gone = plan_base(copies, pinned, keep)
        print(f"\n## {name}-base: {len(gone)} of {len(copies)} versions {word}")
        for v in gone:
            print(f"- {' '.join(v['tags'])}")
            if args.delete:
                gh("--method", "DELETE", f"users/{owner}/packages/container/{name}-base/versions/{v['id']}")

    for page in pages:
        if page["tag"] in dropped - kept_tags and page["prerelease"] and not page["draft"]:
            print(f"\nthe page of the candidate {page['tag']} {word} (the git tag stays)")
            if args.delete:
                gh("--method", "DELETE", f"repos/{repository}/releases/{page['id']}")
    if not args.delete:
        print("\nNothing was removed. To remove: run the workflow with delete ticked, or set the variable CLEANUP_DELETE to true.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
