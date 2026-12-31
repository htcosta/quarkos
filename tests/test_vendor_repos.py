#!/usr/bin/env python3
"""The vendor repositories of the image: every one checks the signatures of its packages with a key
that is a file of the image, and the fingerprints that its repo file names are the keys of that file.
(none of the repositories of the image is unsigned any more: Twingate, whose vendor signs nothing, is an add-on).
Run: python3 tests/test_vendor_repos.py"""
import base64
import configparser
import glob
import hashlib
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPOS = os.path.join(ROOT, "system_files", "etc", "yum.repos.d")
KEYS = os.path.join(ROOT, "system_files", "usr", "share", "quarkos", "rpm-keys")
KEY_URL = "file:///usr/share/quarkos/rpm-keys/"
UNSIGNED = set()


def primary_fingerprints(path):
    """the fingerprints of the primary keys in an OpenPGP key file (armoured or binary)"""
    with open(path, "rb") as fh:
        raw = fh.read()
    if b"-----BEGIN PGP" in raw:
        data = b""
        for blk in re.findall(rb"-----BEGIN PGP PUBLIC KEY BLOCK-----(.*?)-----END PGP PUBLIC KEY BLOCK-----", raw, re.S):
            lines = [ln for ln in blk.strip().splitlines() if ln and not ln.startswith(b"=") and b":" not in ln]
            data += base64.b64decode(b"".join(lines))
    else:
        data = raw
    found, i = set(), 0
    while i < len(data):
        head = data[i]
        i += 1
        if head & 0x40:
            tag, first = head & 0x3F, data[i]
            i += 1
            if first < 192:
                size = first
            elif first < 224:
                size = ((first - 192) << 8) + data[i] + 192
                i += 1
            else:
                size = int.from_bytes(data[i:i + 4], "big")
                i += 4
        else:
            tag, width = (head >> 2) & 0x0F, (1, 2, 4)[head & 3]
            size = int.from_bytes(data[i:i + width], "big")
            i += width
        body = data[i:i + size]
        i += size
        if tag == 6 and body[0] == 4:
            found.add(hashlib.sha1(b"\x99" + len(body).to_bytes(2, "big") + body).hexdigest().upper())
    return found


def repos():
    for path in sorted(glob.glob(os.path.join(REPOS, "*.repo"))):
        cp = configparser.ConfigParser(interpolation=None, comment_prefixes=("#",))
        cp.read(path, encoding="utf-8")
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        for name in cp.sections():
            yield os.path.basename(path), name, cp[name], text


class VendorRepos(unittest.TestCase):
    def test_there_are_repositories(self):
        self.assertGreaterEqual(len(list(repos())), 2)

    def test_every_repository_is_https(self):
        for fn, name, sec, _ in repos():
            self.assertTrue(sec.get("baseurl", "").startswith("https://"), f"{fn}: baseurl is not https")

    def test_every_repository_checks_signatures_except_the_named_one(self):
        for fn, name, sec, _ in repos():
            if name in UNSIGNED:
                self.assertEqual(sec.get("gpgcheck"), "0", f"{fn}: {name} is listed as unsigned but checks signatures: remove it from UNSIGNED")
            else:
                self.assertEqual(sec.get("gpgcheck"), "1", f"{fn}: gpgcheck is not 1")

    def test_every_key_is_a_file_of_the_image(self):
        for fn, name, sec, _ in repos():
            if name in UNSIGNED:
                continue
            url = sec.get("gpgkey", "")
            self.assertTrue(url.startswith(KEY_URL), f"{fn}: the key is {url or 'missing'}, not a file under {KEY_URL}")
            self.assertTrue(os.path.isfile(os.path.join(KEYS, url[len(KEY_URL):])), f"{fn}: {url} is not in system_files")

    def test_the_fingerprints_a_repo_file_names_are_the_keys_of_its_file(self):
        for fn, name, sec, text in repos():
            if name in UNSIGNED:
                continue
            named = set(re.findall(r"\b[0-9A-F]{40}\b", text))
            actual = primary_fingerprints(os.path.join(KEYS, sec["gpgkey"][len(KEY_URL):]))
            self.assertTrue(named, f"{fn}: names no fingerprint")
            self.assertEqual(named, actual, f"{fn}: the fingerprints in the file and the keys of the key file differ")


if __name__ == "__main__":
    unittest.main()
