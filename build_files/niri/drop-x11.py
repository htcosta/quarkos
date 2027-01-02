"""Takes the X11 half out of winit, a library of niri: drop-x11.py VENDOR_FOLDER

niri uses winit only to run in a window of another desktop, and there over Wayland. The feature is
switched on by the Cargo.toml of smithay, whose checksum file has to follow the change."""
import hashlib
import json
import os
import sys

folder = os.path.join(sys.argv[1], "smithay")
manifest = os.path.join(folder, "Cargo.toml")
checksums = os.path.join(folder, ".cargo-checksum.json")

with open(manifest, encoding="utf-8") as fh:
    text = fh.read()
start = text.index("[dependencies.winit]")
end = text.index("]", text.index("features", start))
part = text[start:end]
if '    "x11",\n' not in part:
    sys.exit("drop-x11: winit has no x11 feature here any more: is this step still needed?")
text = text[:start] + part.replace('    "x11",\n', "") + text[end:]
with open(manifest, "w", encoding="utf-8") as fh:
    fh.write(text)

with open(checksums, encoding="utf-8") as fh:
    sums = json.load(fh)
sums["files"]["Cargo.toml"] = hashlib.sha256(text.encode()).hexdigest()
with open(checksums, "w", encoding="utf-8") as fh:
    json.dump(sums, fh)
