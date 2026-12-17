#!/usr/bin/env python3
"""Writes the quarkos Brave themes (dark and light) from the design tokens (design/earth.py). Run from the repo root: python3 design/gen-brave.py

Brave (Chromium) takes its colours from a theme extension, and a theme has ONE set of colours. So there are two themes, and the managed policy names the one
that matches the desktop. This builds both, packs each as a CRX3 file and writes the pieces that make Brave install one by itself, with no click and no network:
  system_files/usr/share/quarkos/brave/quarkos-theme-{dark,light}.crx   the packed themes
  system_files/usr/share/quarkos/brave/update-{dark,light}.xml          the update manifests the policies point at (file:// URLs)
  system_files/usr/share/quarkos/brave/policy-{dark,light}.json         the two managed policies: force-install that theme
  system_files/etc/brave/policies/managed/10-quarkos-theme.json         the policy in use (the dark one in the image); quarkos-theme-switch swaps it
                                                                        through /usr/libexec/quarkos/brave-theme, which needs the administrator password
Brave reads a changed policy file live (a new theme is installed within seconds, no restart), so the swap is all it takes. Each extension id comes from its
signing key (design/brave/quarkos-theme.pem for dark, quarkos-theme-light.pem for light). Those keys sign nothing but these themes. They are NOT in the git repository
(design/brave/*.pem is ignored, the repository is public): keep them in a safe place and copy them to design/brave/ before running this script, so that the ids
(and so the policies) stay the same whenever the colours are regenerated; without them the script makes new keys and new ids. Bump VERSION when the colours change, Brave only updates to a higher
version.

Needs only python3 and the openssl command."""
import base64, hashlib, io, json, os, struct, subprocess, sys, zipfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import earth as g
SF = os.path.join(os.path.dirname(HERE), "system_files")
VERSION = "1.0.0"


def openssl(*args, data=None):
    return subprocess.run(["openssl", *args], input=data, capture_output=True, check=True).stdout



def rgb(h):
    h = h.lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)]


def varint(n):
    out = b""
    while True:
        b = n & 0x7F
        n >>= 7
        out += bytes([b | (0x80 if n else 0)])
        if not n:
            return out


def field(num, data):  # length-delimited protobuf field
    return varint((num << 3) | 2) + varint(len(data)) + data


def write(rel, data):
    p = os.path.join(SF, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "wb" if isinstance(data, bytes) else "w").write(data)




def build(scheme):
    """Builds the theme of one scheme; returns its extension id."""
    key = os.path.join(HERE, "brave", "quarkos-theme.pem" if scheme == "dark" else "quarkos-theme-light.pem")
    if not os.path.exists(key):
        os.makedirs(os.path.dirname(key), exist_ok=True)
        open(key, "wb").write(openssl("genrsa", "2048"))
        os.chmod(key, 0o600)
    pub_der = openssl("rsa", "-in", key, "-pubout", "-outform", "DER")
    crx_id_bytes = hashlib.sha256(pub_der).digest()[:16]
    ext_id = "".join(chr(ord("a") + int(c, 16)) for c in crx_id_bytes.hex())
    v = lambda k: g.val(scheme, k)
    colors = {
        # tab strip and everything behind the tabs; the active tab, toolbar and bookmarks bar are
        # the "window" ground, the address field is raised
        "frame": rgb(v("canvas")), "frame_inactive": rgb(v("canvas")),
        "toolbar": rgb(v("window")),
        "tab_text": rgb(v("text")),
        "tab_background_text": rgb(v("text-muted")), "tab_background_text_inactive": rgb(v("text-muted")),
        "bookmark_text": rgb(v("text")),
        "toolbar_button_icon": rgb(v("text")),
        "button_background": rgb(v("window")),
        "omnibox_background": rgb(v("raised")), "omnibox_text": rgb(v("text")),
        # the new tab page (when its background picture is off)
        "ntp_background": rgb(v("canvas")), "ntp_text": rgb(v("text")), "ntp_link": rgb(v("accent")), "ntp_section": rgb(v("window")),
    }
    if scheme == "dark":  # a private window is darker still; the light theme leaves private windows to Brave's own dark one
        colors.update({"frame_incognito": rgb("#0E0C0A"), "frame_incognito_inactive": rgb("#0E0C0A")})
    manifest = {
        "manifest_version": 3, "name": f"quarkos {scheme}", "version": VERSION,
        "description": f"quarkos {scheme} theme, generated from the design system tokens (design/gen-brave.py)",
        "key": base64.b64encode(pub_der).decode(),
        "theme": {"colors": colors},
    }
    # --- CRX3: "Cr24", version 3, header length, CrxFileHeader (protobuf), the zip.
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        info = zipfile.ZipInfo("manifest.json", date_time=(2026, 1, 1, 0, 0, 0))  # fixed time: the output only changes when the colours do
        info.compress_type = zipfile.ZIP_DEFLATED
        z.writestr(info, json.dumps(manifest, indent=2) + "\n")
    zip_bytes = buf.getvalue()
    signed_header = field(1, crx_id_bytes)                       # SignedData { crx_id }
    signed_data = b"CRX3 SignedData\x00" + struct.pack("<I", len(signed_header)) + signed_header + zip_bytes
    signature = openssl("dgst", "-sha256", "-sign", key, data=signed_data)
    proof = field(1, pub_der) + field(2, signature)               # AsymmetricKeyProof { public_key, signature }
    header = field(2, proof) + field(10000, signed_header)        # sha256_with_rsa, signed_header_data
    crx = b"Cr24" + struct.pack("<II", 3, len(header)) + header + zip_bytes
    crx_path = f"/usr/share/quarkos/brave/quarkos-theme-{scheme}.crx"
    write(f"usr/share/quarkos/brave/quarkos-theme-{scheme}.crx", crx)
    write(f"usr/share/quarkos/brave/update-{scheme}.xml",
          "<?xml version='1.0' encoding='UTF-8'?>\n<gupdate xmlns='http://www.google.com/update2/response' protocol='2.0'>\n"
          f"  <app appid='{ext_id}'>\n    <updatecheck codebase='file://{crx_path}' version='{VERSION}' />\n  </app>\n</gupdate>\n")
    policy = json.dumps({"ExtensionSettings": {ext_id: {"installation_mode": "force_installed",
                                                       "update_url": f"file:///usr/share/quarkos/brave/update-{scheme}.xml"}}}, indent=2) + "\n"
    write(f"usr/share/quarkos/brave/policy-{scheme}.json", policy)
    print("extension id", ext_id, scheme, "version", VERSION, "crx", len(crx), "bytes")
    return policy


policies = {s: build(s) for s in ("dark", "light")}
write("etc/brave/policies/managed/10-quarkos-theme.json", policies["dark"])   # the image starts dark; quarkos-theme-switch swaps this file
for old in ("usr/share/quarkos/brave/quarkos-theme.crx", "usr/share/quarkos/brave/update.xml"):   # the single theme of earlier builds
    if os.path.exists(os.path.join(SF, old)):
        os.remove(os.path.join(SF, old))
