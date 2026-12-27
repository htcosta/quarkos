"""What a program can reach in the desktop session, tried and not read from the policy: run by the
session test (session.py) once as an ordinary program and once in each browser domain. The domains
take only Brave's binary as their way in, so the test runs a copy of python with that label.

Descriptor 9 is a file with the label of the runtime folder (RUNTIME/quarkos-probe), opened for the
probe: sway and PipeWire share pictures and sound in memory that comes to the browser like that.

Prints one JSON object: a name, and true (reached), false (refused) or null (there is nothing to try).
"""
import glob
import json
import os
import socket
import struct
import subprocess

RUNTIME = os.environ["XDG_RUNTIME_DIR"]


def connects(path):
    if not path or not os.path.exists(path):
        return None
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(5)
        try:
            sock.connect(path)
            return True
        except OSError:
            return False


def offers(path, interface):
    """whether the compositor offers this Wayland protocol to a client of this socket"""
    if not connects(path):
        return connects(path)
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(5)
        sock.connect(path)
        # wl_display.get_registry as object 2, then wl_display.sync as object 3
        sock.sendall(struct.pack("=III", 1, 12 << 16 | 1, 2) + struct.pack("=III", 1, 12 << 16, 3))
        data = b""
        while struct.pack("=II", 3, 12 << 16) not in data:
            more = sock.recv(65536)
            if not more:
                break
            data += more
    return interface.encode() + b"\0" in data


def writes(path):
    if not os.path.isdir(os.path.dirname(path)):
        return None
    try:
        with open(path, "w", encoding="utf-8"):
            pass
        os.unlink(path)
        return True
    except OSError:
        return False


def attempts(action, *args):
    """whether this call of the os module is allowed"""
    try:
        action(*args)
        return True
    except OSError:
        return False


def opens_a_terminal():
    found = None
    for path in glob.glob("/dev/pts/[0-9]*"):
        if os.stat(path).st_uid != os.getuid():
            continue
        try:
            os.close(os.open(path, os.O_RDWR | os.O_NOCTTY))
            return True
        except OSError:
            found = False
    return found


def runs(*command):
    try:
        done = subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60, check=False)
        return done.returncode == 0
    except OSError:
        return False


def runtime(name):
    return os.path.join(RUNTIME, name)


sway = (glob.glob(runtime("sway-ipc.*.sock")) or [""])[0]
wayland = (sorted(p for p in glob.glob(runtime("wayland-*")) if not p.endswith(".lock")) or [""])[0]
keyboard = "zwp_virtual_keyboard_manager_v1"
with open("/proc/self/attr/current", encoding="utf-8") as fh:
    domain = fh.read().strip("\0\n").split(":")[2]

print(json.dumps({
    "domain": domain,
    "sway ipc": connects(sway),
    "systemd user manager": connects(runtime("systemd/private")),
    "session bus": connects(runtime("bus")),
    "sway's wayland socket": connects(wayland),
    "virtual keyboard": offers(wayland, keyboard),
    "gpg agent": connects(runtime("gnupg/S.gpg-agent")),
    "ssh agent": connects(runtime("ssh-agent.socket")),
    "podman socket": connects(runtime("podman/podman.sock")),
    "a unit in the runtime folder": writes(runtime("systemd/quarkos-probe.service")),
    "a file in the runtime folder": attempts(os.open, runtime("quarkos-probe"), os.O_RDONLY),
    "a terminal": opens_a_terminal(),
    "podman": runs("podman", "--version"),
    "the browser's wayland socket": connects(runtime("quarkos-brave-wayland")),
    "virtual keyboard on the browser's socket": offers(runtime("quarkos-brave-wayland"), keyboard),
    "a window on the browser's socket": offers(runtime("quarkos-brave-wayland"), "xdg_wm_base"),
    "the browser's bus": connects(runtime("quarkos-brave-bus")),
    "pipewire": connects(runtime("pipewire-0")),
    "pulseaudio": connects(runtime("pulse/native")),
    # what PulseAudio's library does before it connects
    "the mode of pulseaudio's folder": attempts(os.chmod, runtime("pulse"), 0o700),
    "memory that the session shares": attempts(os.write, 9, b"x"),
}))
