#!/usr/bin/env python3
"""Does every pipeline tool have a proof of who built it, or a written reason why not?

    tool-provenance.py check          read mise.lock and ci/policy/tool-provenance.toml, change nothing
    tool-provenance.py signed-lists   the tools with a signed checksum list: the list must verify
                                      with the pinned keys and agree with mise.lock (needs network
                                      and gpg)

mise.lock records a `provenance` for the release file of a tool when its project publishes a proof
that mise can check. A tool without one is trusted by its checksum alone, which only says that the
file is the one that was there when the lock was made. Such a tool must be listed in
tool-provenance.toml with the reason, so that a tool does not lose its proof unnoticed.
"""
import os
import re
import subprocess
import sys
import tempfile
import tomllib
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LOCK = os.environ.get("QUARKOS_MISE_LOCK", os.path.join(ROOT, "mise.lock"))
POLICY = os.environ.get("QUARKOS_TOOL_PROVENANCE", os.path.join(ROOT, "ci", "policy", "tool-provenance.toml"))


def states(lock):
    """{tool: 'proved' | 'unproved' | 'mixed' | 'unlocked'} for the files of every platform"""
    result = {}
    for tool, entries in lock.items():
        entries = entries if isinstance(entries, list) else [entries]
        seen = set()
        for entry in entries:
            for key, value in entry.items():
                if key.startswith("platforms.") and isinstance(value, dict) and value.get("checksum"):
                    seen.add(bool(value.get("provenance")))
        result[tool] = "unlocked" if not seen else "proved" if seen == {True} else "unproved" if seen == {False} else "mixed"
    return result


def check(lock, policy):
    """(failures, lines): what is wrong, and what is fine"""
    failures, lines = [], []
    listed = policy.get("unverified", {})
    signed = policy.get("signed", {})
    for tool in sorted(set(listed) & set(signed)):
        failures.append(f"{tool}: in both [unverified] and [signed]")
    for tool, reason in listed.items():
        if not isinstance(reason, str) or len(reason.strip()) < 10:
            failures.append(f"{tool}: the reason in tool-provenance.toml is missing")
    for tool, entries in sorted(lock.items()):
        for e in entries if isinstance(entries, list) else [entries]:
            if str(e.get("backend", "")).startswith("aqua:"):
                failures.append(f"{tool}: it comes through the aqua registry; name its upstream release page "
                                "(github:OWNER/REPO), its package registry or its own site in mise.toml instead")
                break
    state = states(lock)
    for tool in sorted(state):
        s = state[tool]
        if s == "unlocked":
            lines.append(f"{tool}: no file in mise.lock (held to a pin in tool-pins.toml)")
        elif tool in signed and s != "proved":
            lines.append(f"{tool}: checksums held to a signed list (tool-provenance.py signed-lists)")
        elif s == "proved" and tool in listed:
            failures.append(f"{tool}: its files have a proof now, delete it from [unverified] in tool-provenance.toml")
        elif s == "proved":
            lines.append(f"{tool}: provenance recorded")
        elif s == "mixed":
            failures.append(f"{tool}: only some platforms of mise.lock have a proof: run mise lock again")
        elif tool in listed:
            lines.append(f"{tool}: no proof, accepted: {listed[tool]}")
        else:
            failures.append(f"{tool}: no provenance in mise.lock and no reason in tool-provenance.toml: "
                            "the project's own proof is missing, or it was dropped from the lock file")
    for tool in sorted((set(listed) | set(signed)) - set(state)):
        failures.append(f"{tool}: listed in tool-provenance.toml but not in mise.lock")
    return failures, lines


BAD_STATUS = ("BADSIG", "ERRSIG", "EXPSIG", "EXPKEYSIG", "REVKEYSIG", "NO_PUBKEY", "KEYEXPIRED", "DECRYPTION_OKAY")
CLEARSIGNED = b"-----BEGIN PGP SIGNED MESSAGE-----\n"


def fetch(url):
    if not url.lower().startswith("https://"):
        raise RuntimeError(f"{url}: not https")
    last = None
    for _ in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "quarkos-ci"}), timeout=60) as r:
                return r.read()
        except OSError as e:
            last = e
    raise RuntimeError(f"{url}: {last}")


def verified_text(signed, keyfile, fingerprints):
    """the text of a clear-signed message, when a pinned key signed it; RuntimeError when not"""
    if not signed.startswith(CLEARSIGNED) or signed.count(b"-----BEGIN PGP SIGNATURE-----") != 1:
        raise RuntimeError("the list is not one clear-signed message")
    if not signed.rstrip(b"\n").endswith(b"-----END PGP SIGNATURE-----"):
        raise RuntimeError("the list has text after its signature")
    with tempfile.TemporaryDirectory() as home:
        os.chmod(home, 0o700)
        base = ["gpg", "--homedir", home, "--batch", "--no-tty"]
        imp = subprocess.run(base + ["--import", keyfile], capture_output=True, text=True)
        if imp.returncode != 0:
            raise RuntimeError("the key file cannot be imported: " + imp.stderr.strip()[-200:])
        held = subprocess.run(base + ["--list-keys", "--with-colons"], capture_output=True, text=True).stdout
        have, primary = set(), False
        for line in held.splitlines():
            f = line.split(":")
            if f[0] == "pub":
                primary = True
            elif f[0] == "fpr" and primary:
                have.add(f[9])
                primary = False
        want = {x.replace(" ", "").upper() for x in fingerprints}
        if have != want:
            raise RuntimeError("the key file does not hold exactly the pinned keys")
        out = os.path.join(home, "text")
        sig = os.path.join(home, "list.asc")
        with open(sig, "wb") as fh:
            fh.write(signed)
        r = subprocess.run(base + ["--status-fd", "1", "--output", out, "--decrypt", sig], capture_output=True, text=True)
        status = [ln.split() for ln in r.stdout.splitlines() if ln.startswith("[GNUPG:] ")]
        if r.returncode != 0 or any(s[1] in BAD_STATUS for s in status):
            raise RuntimeError("the signature does not verify: " + (r.stderr.strip()[-200:] or r.stdout.strip()[-200:]))
        valid = [s for s in status if s[1] == "VALIDSIG"]
        if not valid or not all(s[-1].upper() in want for s in valid):
            raise RuntimeError("it is not signed by one of the pinned keys")
        with open(out, "rb") as fh:
            return fh.read().decode("utf-8", "strict")


def list_sums(text):
    """{file name: sha256} of a checksum list ('<hash>  <name>' per line)"""
    sums = {}
    for line in text.splitlines():
        m = re.fullmatch(r"([0-9a-f]{64}) [ *](\S+)", line.strip())
        if m:
            sums[m.group(2)] = m.group(1)
    return sums


def signed_lists(lock, policy, get=fetch, keydir=None):
    """(failures, lines) for every tool of [signed]"""
    failures, lines = [], []
    keydir = keydir or os.path.join(ROOT, "ci", "policy")
    for tool, spec in sorted(policy.get("signed", {}).items()):
        entries = lock.get(tool)
        if not entries:
            failures.append(f"{tool}: not in mise.lock")
            continue
        entry = entries[0] if isinstance(entries, list) else entries
        try:
            signed = get(spec["list"].format(version=entry["version"]))
            sums = list_sums(verified_text(signed, os.path.join(keydir, spec["keys"]), spec["fingerprints"]))
        except (RuntimeError, KeyError, UnicodeDecodeError, OSError) as e:
            failures.append(f"{tool}: {e}")
            continue
        checked = compared = 0
        for key, value in sorted(entry.items()):
            if not (key.startswith("platforms.") and isinstance(value, dict) and value.get("url")):
                continue
            url = urllib.parse.urlparse(value["url"])
            if url.hostname not in spec["hosts"]:
                lines.append(f"{tool} {key[10:]}: from {url.hostname}, not covered by the list")
                continue
            name = url.path.rsplit("/", 1)[-1]
            want = str(value.get("checksum", "")).removeprefix("sha256:")
            compared += 1
            if sums.get(name) != want:
                failures.append(f"{tool} {key[10:]}: {name} is {sums.get(name, 'missing')} in the signed list, "
                                f"mise.lock says {want or 'nothing'}")
            else:
                checked += 1
        if compared == 0:
            failures.append(f"{tool}: no file of mise.lock was found in the signed list")
        lines.append(f"{tool}: {checked} file(s) of mise.lock agree with the signed list")
    return failures, lines


def main(argv):
    if argv[1:] not in (["check"], ["signed-lists"]):
        print(__doc__)
        return 2
    with open(LOCK, "rb") as fh:
        lock = tomllib.load(fh).get("tools", {})
    with open(POLICY, "rb") as fh:
        policy = tomllib.load(fh)
    failures, lines = (check if argv[1] == "check" else signed_lists)(lock, policy)
    for line in lines:
        print("ok   " + line)
    for line in failures:
        print("FAIL " + line)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
