"""Was an image built with a blocked version (build_files/blocked.toml)?

    blocked.py --sbom FILE [--lock FILE]

FILE of --sbom is the output of `cosign verify-attestation --type cyclonedx`: it names the RPM
packages. The fetched programs are named by the lock of the image's commit (--lock). Exit 1 when a
blocked version is in the image.
"""
import argparse
import importlib.util
import os
import sys
import tomllib

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("image_watch", os.path.join(HERE, "image-watch.py"))
watch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(watch)


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--sbom", required=True)
    parser.add_argument("--lock")
    parser.add_argument("--blocked", default=os.path.join(HERE, "..", "build_files", "blocked.toml"))
    args = parser.parse_args(argv[1:])
    with open(args.blocked, "rb") as fh:  # nosemgrep: python-path-traversal
        blocked = tomllib.load(fh).get("blocked", {})
    with open(args.sbom, encoding="utf-8") as fh:  # nosemgrep: python-path-traversal
        have = {f"{name}@{value[1]}" for (name, _), value in watch.image_packages(fh).items()}
    if args.lock:
        with open(args.lock, "rb") as fh:  # nosemgrep: python-path-traversal
            have |= {f"{name}@{entry['tag'].removeprefix('v')}" for name, entry in tomllib.load(fh).items()}
    found = sorted(have & set(blocked))
    for key in found:
        print(f"{key} is blocked: {blocked[key]}")
    if not found:
        print(f"none of the {len(blocked)} blocked versions is in the image")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
