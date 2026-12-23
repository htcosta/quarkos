#!/usr/bin/env python3
"""Writes the Brave themes (dark and light) of one theme from the design tokens (design/palette.py). Run from the repo root:
python3 design/gen-brave.py   (QUARKOS_THEME=NAME for another theme than iris; QUARKOS_OUT=DIR to write only the files of the theme
into DIR, as quarkos theme add does)

Brave (Chromium) takes its colours from a theme extension, and a theme has ONE set of colours. So a quarkos theme has two Brave
themes, and the managed policy names the one that matches the desktop. This builds both, packs each as a CRX3 file and writes the
pieces that make Brave install one by itself, with no click and no network, in system_files/usr/share/quarkos/themes/NAME/MODE/:
  brave.crx           the packed theme
  brave-update.xml    the update manifest the policy points at (a file:// URL)
  brave-policy.json   the managed policy: force-install that theme
For the default theme (iris) it also writes the policy in use, system_files/etc/brave/policies/managed/10-quarkos-theme.json (the
dark one in the image); quarkos theme swaps it through /usr/libexec/quarkos/brave-theme, which needs the administrator
password. Brave reads a changed policy file live (a new theme is installed within seconds, no restart), so the swap is all it
takes. Each extension id comes from its signing key. Those keys sign nothing but these themes. In the repository they are
design/brave/quarkos-theme.pem (iris dark), quarkos-theme-light.pem (iris light) and quarkos-theme-NAME[-light].pem for the other
themes; they are NOT in the git repository (design/brave/*.pem is ignored, the repository is public): keep them in a safe place
and copy them to design/brave/ before running this script, so that the ids (and so the policies) stay the same whenever the colours
are regenerated; without them the script makes new keys and new ids. A theme built on a machine (quarkos theme add) keeps its keys
in its own folder. Bump VERSION when the colours change, Brave only updates to a higher version (a theme built on a machine gets
the date and time as its version).

Needs only python3 and the openssl command."""
import base64, hashlib, io, json, os, struct, subprocess, sys, zipfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import palette as g
import time
SF = os.path.join(os.path.dirname(HERE), "system_files")
SYSTEM = "QUARKOS_OUT" not in os.environ
OUT = os.environ.get("QUARKOS_OUT") or os.path.join(SF, "usr/share/quarkos/themes", g.NAME)
# where the files are when Brave reads them: the image's folder, or the folder a machine builds a
# theme in
FINAL = os.environ.get("QUARKOS_OUT") or f"/usr/share/quarkos/themes/{g.NAME}"
VERSION = "1.4.0" if SYSTEM else time.strftime("%Y.%m%d.%H%M")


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


def write(rel, data, root=None):
    p = os.path.join(root or OUT, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "wb" if isinstance(data, bytes) else "w").write(data)




def build(scheme):
    """Builds the theme of one scheme; returns its extension id."""
    if not SYSTEM:
        key = os.path.join(OUT, scheme, "brave.pem")
    else:
        stem = "quarkos-theme" if g.NAME == "iris" else f"quarkos-theme-{g.NAME}"
        key = os.path.join(HERE, "brave", stem + ("" if scheme == "dark" else "-light") + ".pem")
    if not os.path.exists(key):
        os.makedirs(os.path.dirname(key), exist_ok=True)
        # private from the first byte: a private key must never exist with the mode of the umask
        with os.fdopen(os.open(key, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as fh:
            fh.write(openssl("genrsa", "2048"))
    pub_der = openssl("rsa", "-in", key, "-pubout", "-outform", "DER")
    crx_id_bytes = hashlib.sha256(pub_der).digest()[:16]
    ext_id = "".join(chr(ord("a") + int(c, 16)) for c in crx_id_bytes.hex())
    v = lambda k: g.val(scheme, k)
    colors = {
        # tab strip and everything behind the tabs; the active tab, toolbar and bookmarks bar are
        # the "window" ground
        "frame": rgb(v("canvas")), "frame_inactive": rgb(v("canvas")),
        "toolbar": rgb(v("window")),
        "tab_text": rgb(v("text")),
        "tab_background_text": rgb(v("text-muted")), "tab_background_text_inactive": rgb(v("text-muted")),
        "bookmark_text": rgb(v("text")),
        "toolbar_button_icon": rgb(v("text")),
        "button_background": rgb(v("window")),
        # the address field, and the box it grows into while you type. Brave draws the idle field
        # as the toolbar mixed a little toward the text colour (measured: about 11 % in the dark
        # looks, 13 % in the light ones) and the open box in this colour, so it has to be the same
        # mix or the open box is a pale slab around a tan field
        "omnibox_background": rgb(g.mix(v("text"), v("window"), 0.106 if scheme == "dark" else 0.13)),
        "omnibox_text": rgb(v("text")),
        # the new tab page (when its background picture is off)
        "ntp_background": rgb(v("canvas")), "ntp_text": rgb(v("text")), "ntp_link": rgb(v("accent")), "ntp_section": rgb(v("window")),
    }
    # a private window is darker still; the light theme leaves private windows to Brave's own dark
    # one
    if scheme == "dark":
        night = g.mix("#000000", v("canvas"), 0.5)
        colors.update({"frame_incognito": rgb(night), "frame_incognito_inactive": rgb(night)})
    manifest = {
        "manifest_version": 3, "name": f"quarkos {g.NAME} {scheme}", "version": VERSION,
        "description": f"quarkos {g.NAME} {scheme} theme, generated from the design system tokens (design/gen-brave.py)",
        "key": base64.b64encode(pub_der).decode(),
        "theme": {"colors": colors},
    }
    # CRX3: "Cr24", version 3, header length, CrxFileHeader (protobuf), the zip.
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        # fixed time: the output only changes when the colours do
        info = zipfile.ZipInfo("manifest.json", date_time=(2026, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        z.writestr(info, json.dumps(manifest, indent=2) + "\n")
    zip_bytes = buf.getvalue()
    signed_header = field(1, crx_id_bytes)                       # SignedData { crx_id }
    signed_data = b"CRX3 SignedData\x00" + struct.pack("<I", len(signed_header)) + signed_header + zip_bytes
    signature = openssl("dgst", "-sha256", "-sign", key, data=signed_data)
    # AsymmetricKeyProof { public_key, signature }
    proof = field(1, pub_der) + field(2, signature)
    # sha256_with_rsa, signed_header_data
    header = field(2, proof) + field(10000, signed_header)
    crx = b"Cr24" + struct.pack("<II", 3, len(header)) + header + zip_bytes
    crx_path = f"{FINAL}/{scheme}/brave.crx"
    write(f"{scheme}/brave.crx", crx)
    write(f"{scheme}/brave-update.xml",
          "<?xml version='1.0' encoding='UTF-8'?>\n<gupdate xmlns='http://www.google.com/update2/response' protocol='2.0'>\n"
          f"  <app appid='{ext_id}'>\n    <updatecheck codebase='file://{crx_path}' version='{VERSION}' />\n  </app>\n</gupdate>\n")
    policy = json.dumps({"ExtensionSettings": {ext_id: {"installation_mode": "force_installed",
                                                       "update_url": f"file://{FINAL}/{scheme}/brave-update.xml"}}}, indent=2) + "\n"
    write(f"{scheme}/brave-policy.json", policy)
    print("extension id", ext_id, scheme, "version", VERSION, "crx", len(crx), "bytes")
    return policy


policies = {s: build(s) for s in ("dark", "light")}
if SYSTEM and g.NAME == "iris":
    # the image starts dark; quarkos theme swaps this file
    write("etc/brave/policies/managed/10-quarkos-theme.json", policies["dark"], root=SF)
    # the files of the single theme of earlier builds
    import shutil
    shutil.rmtree(os.path.join(SF, "usr/share/quarkos/brave"), ignore_errors=True)
