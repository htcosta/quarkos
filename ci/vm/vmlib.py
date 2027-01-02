"""Drive a virtual machine from the host: QEMU's monitor (QMP) for screenshots and keys, the serial
console for commands, and the arithmetic that turns screenshots into timings.
The parts that do not need a machine (frames, PNG, parsing) are plain functions, tested in
tests/test_vm_lib.py."""
import base64
import json
import os
import re
import socket
import struct
import subprocess
import threading
import time
import zlib

ANSI = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b[()][0-9A-Za-z]|\x1b[=>]|\r")


def strip_ansi(text):
    return ANSI.sub("", text)


def read_ppm(data):
    """(width, height, rgb bytes) of a binary PPM, which is what QMP's screendump writes"""
    m = re.match(rb"P6\s+(?:#[^\n]*\n\s*)*(\d+)\s+(\d+)\s+(\d+)\s", data)
    if not m:
        raise ValueError("not a binary PPM file")
    w, h, top = (int(x) for x in m.groups())
    pix = data[m.end():]
    if top != 255 or len(pix) < w * h * 3:
        raise ValueError("unsupported or truncated PPM file")
    return w, h, pix[:w * h * 3]


def _chunk(tag, body):
    return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF)


def ppm_to_png(ppm):
    """a PNG of a PPM, with the standard library alone"""
    w, h, pix = read_ppm(ppm)
    stride = w * 3
    raw = b"".join(b"\x00" + pix[y * stride:(y + 1) * stride] for y in range(h))
    return (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + _chunk(b"IDAT", zlib.compress(raw, 6)) + _chunk(b"IEND", b""))


def frame_signature(ppm, cols=64, rows=36):
    """the brightness of a grid of points of the frame: small, and enough to tell one screen from another"""
    w, h, pix = read_ppm(ppm)
    sig = []
    for j in range(rows):
        row = min(h - 1, (2 * j + 1) * h // (2 * rows)) * w * 3
        for i in range(cols):
            o = row + 3 * min(w - 1, (2 * i + 1) * w // (2 * cols))
            sig.append((pix[o] + pix[o + 1] + pix[o + 2]) // 3)
    return sig


def frame_distance(a, b):
    """0 for the same screen, 1 for opposites: the mean difference of two signatures"""
    if len(a) != len(b) or not a:
        return 1.0
    return sum(abs(x - y) for x, y in zip(a, b)) / (255 * len(a))


def first_stable_match(frames, ref, tol=0.03):
    """the time of the first frame after which every frame looks like `ref`; frames are (seconds, signature)"""
    since = None
    for t, sig in frames:
        if frame_distance(sig, ref) <= tol:
            if since is None:
                since = t
        else:
            since = None
    return since


def brightness(sig):
    return sum(sig) / (255 * len(sig)) if sig else 0.0


def to_seconds(text):
    """'1min 3.5s', '567ms', '2.1s' as seconds"""
    total = 0.0
    for num, unit in re.findall(r"([\d.]+)\s*(min|ms|us|s)\b", text):
        total += float(num) * {"min": 60, "s": 1, "ms": 1e-3, "us": 1e-6}[unit]
    return total


def parse_analyze_time(text):
    """systemd-analyze time: 'Startup finished in 1.2s (kernel) + 3s (initrd) + 9.9s (userspace) = 14.1s'"""
    got = {}
    line = next((ln for ln in text.splitlines() if "Startup finished" in ln), "")
    for num, name in re.findall(r"([\d.]+(?:min|ms|us|s)(?:\s*[\d.]+(?:ms|us|s))?)\s*\((\w+)\)", line):
        got[name] = to_seconds(num)
    total = re.search(r"=\s*([\d.]+(?:min|ms|us|s)(?:\s*[\d.]+(?:ms|us|s))?)", line)
    if total:
        got["total"] = to_seconds(total.group(1))
    return got


def parse_sections(text):
    """the output of ci/vm/guest-collect.sh: '### name' lines, each followed by that section's text"""
    sections, name, body = {}, None, []
    for line in text.splitlines():
        m = re.match(r"^### (\S+)\s*$", line)
        if m:
            if name:
                sections[name] = "\n".join(body).strip("\n")
            name, body = m.group(1), []
        elif name:
            body.append(line)
    if name:
        sections[name] = "\n".join(body).strip("\n")
    return sections


def audit_totals(text):
    """quarkos check audit's last line: '12 OK, 0 FAIL, 3 SKIP'"""
    m = re.search(r"(\d+)\s+OK,\s+(\d+)\s+FAIL,\s+(\d+)\s+SKIP", strip_ansi(text))
    return {"ok": int(m.group(1)), "fail": int(m.group(2)), "skip": int(m.group(3))} if m else None


def qemu_command(disk, workdir, code, varsfile, memory=4096, cpus=2, tpm_socket=None, cdrom=None, no_reboot=True, iso_as="cdrom"):
    """the argument list that starts the machine: Secure Boot firmware, the disk, a screen, a serial port and the monitor.
    The firmware and GRUB read keys from every console device that QEMU has (serial ports and virtio consoles alike), so
    the harness types nothing on the serial port before the guest has said it is up (Guest.wait_up)."""
    cmd = ["qemu-system-x86_64", "-machine", "q35,smm=on,accel=kvm", "-cpu", "host", "-smp", str(cpus), "-m", str(memory),
           "-global", "driver=cfi.pflash01,property=secure,value=on",
           "-drive", f"if=pflash,format=raw,unit=0,file={code},readonly=on",
           "-drive", f"if=pflash,format=raw,unit=1,file={varsfile}",
           "-drive", f"file={disk},format=raw,if=none,id=d0,cache=unsafe,aio=threads",
           "-device", "virtio-blk-pci,drive=d0,bootindex=0",
           "-nodefaults", "-no-user-config", "-display", "none", "-monitor", "none",
           "-device", "virtio-vga,max_outputs=2",
           "-serial", f"unix:{workdir}/serial.sock,server=on,wait=off",
           "-qmp", f"unix:{workdir}/qmp.sock,server=on,wait=off",
           "-netdev", "user,id=n0", "-device", "virtio-net-pci,netdev=n0",
           "-device", "virtio-rng-pci", "-usb", "-device", "usb-kbd", "-device", "usb-tablet",
           ]
    # a machine that resets is over, unless a test lets it (shim's fallback resets once)
    if no_reboot:
        cmd.append("-no-reboot")
    if cdrom and iso_as == "usb":
        # a stick on an xHCI controller, as a machine has one: the firmware sees a disk, not a CD,
        # so it boots from the GPT with the EFI partition that the ISO carries, not its boot record
        cmd += ["-device", "qemu-xhci,id=xhci", "-drive", f"file={cdrom},format=raw,readonly=on,if=none,id=usb0",
                "-device", "usb-storage,bus=xhci.0,drive=usb0,bootindex=1,removable=on"]
    elif cdrom:
        cmd += ["-drive", f"file={cdrom},media=cdrom,format=raw,readonly=on,if=none,id=cd0",
                "-device", "ide-cd,drive=cd0,bootindex=1"]
    if tpm_socket:
        cmd += ["-chardev", f"socket,id=chrtpm,path={tpm_socket}", "-tpmdev", "emulator,id=tpm0,chardev=chrtpm", "-device", "tpm-crb,tpmdev=tpm0"]
    return cmd


def connect_unix(path, timeout):
    deadline = time.monotonic() + timeout
    while True:
        try:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.connect(path)
            return s
        except OSError:
            s.close()
            if time.monotonic() > deadline:
                raise
            time.sleep(0.2)


class Qmp:
    """QEMU's machine protocol on a unix socket; one command at a time, from any thread"""

    def __init__(self, path, timeout=60):
        self.sock = connect_unix(path, timeout)
        self.file = self.sock.makefile("rw", encoding="utf-8", newline="\n")
        self.lock = threading.RLock()
        self.events = []
        self._read()
        self.execute("qmp_capabilities")

    def _read(self):
        line = self.file.readline()
        if not line:
            raise EOFError("QEMU closed the monitor")
        return json.loads(line)

    def execute(self, command, **arguments):
        with self.lock:
            self.file.write(json.dumps({"execute": command, "arguments": arguments}) + "\n")
            self.file.flush()
            while True:
                msg = self._read()
                if "return" in msg:
                    return msg["return"]
                if "error" in msg:
                    raise RuntimeError(f"{command}: {msg['error'].get('desc')}")
                self.events.append(msg)

    def screendump(self, path):
        self.execute("screendump", filename=path, format="ppm")

    def send_keys(self, *keys):
        self.execute("send-key", keys=[{"type": "qcode", "data": k} for k in keys])


class Serial:
    """the guest's serial console: everything it prints is kept, and kept in a log file"""

    def __init__(self, path, log_path, timeout=60):
        self.sock = connect_unix(path, timeout)
        self.buf = bytearray()
        self.cond = threading.Condition()
        self.log = open(log_path, "wb")
        self.alive = True
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self):
        while True:
            try:
                data = self.sock.recv(65536)
            except OSError:
                data = b""
            if not data:
                self.alive = False
                with self.cond:
                    self.cond.notify_all()
                return
            self.log.write(data)
            self.log.flush()
            with self.cond:
                self.buf += data
                self.cond.notify_all()

    def mark(self):
        with self.cond:
            return len(self.buf)

    def text(self, start=0):
        with self.cond:
            return strip_ansi(bytes(self.buf[start:]).decode("utf-8", "replace"))

    def write(self, text):
        self.sock.sendall(text.encode())

    def wait(self, pattern, timeout, start=0):
        rx = re.compile(pattern)
        deadline = time.monotonic() + timeout
        with self.cond:
            while True:
                m = rx.search(strip_ansi(bytes(self.buf[start:]).decode("utf-8", "replace")))
                if m:
                    return m
                left = deadline - time.monotonic()
                if left <= 0 or not self.alive:
                    raise TimeoutError(f"no {pattern!r} on the serial console in {timeout}s")
                self.cond.wait(min(left, 1.0))


class Guest:
    """commands in the guest's root shell on the serial console, with their output and exit status"""

    def __init__(self, serial):
        self.serial = serial
        self.n = 0

    UP = "@@VMTEST-UP@@"

    def wait_up(self, timeout):
        """the login on the console has started: its init string (ci/vm/overlay) is printed. Nothing is typed before that"""
        self.serial.wait(re.escape(self.UP), timeout)
        return time.monotonic()

    def wait_ready(self, timeout):
        """send a harmless command until the shell answers; the answer is computed, so the echo of the command does not count"""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            mark = self.serial.mark()
            self.serial.write("echo @@$((1000+7))@@\n")
            try:
                self.serial.wait(r"@@1007@@", 3, start=mark)
                return time.monotonic()
            except TimeoutError:
                pass
        raise TimeoutError(f"no shell on the serial console in {timeout}s")

    def setup(self):
        """no echo, no prompt, wide lines: the output of a command is then only its own"""
        self.serial.write("stty -echo cols 250; unset PROMPT_COMMAND; export PS1= PROMPT= RPROMPT= TERM=dumb LANG=C\n")
        time.sleep(1)
        self.run("true", 20)

    def run(self, command, timeout=60):
        self.n += 1
        tag = f"E{self.n}"
        mark = self.serial.mark()
        self.serial.write(f"{command}\necho @@END_{tag}_$?@@\n")
        m = self.serial.wait(rf"@@END_{tag}_(\d+)@@", timeout, start=mark)
        out = self.serial.text(mark)[:m.start()]
        return int(m.group(1)), out.strip("\n")

    def put(self, path, data):
        """a file into the guest, through the console, as base64 in lines that are short enough for the terminal"""
        b64 = base64.b64encode(data).decode()
        self.run(f": > {path}.b64")
        for i in range(0, len(b64), 600):
            self.run(f"printf '%s' '{b64[i:i + 600]}' >> {path}.b64")
        rc, out = self.run(f"base64 -d {path}.b64 > {path} && rm -f {path}.b64")
        if rc != 0:
            raise RuntimeError(f"could not write {path} in the guest: {out}")


class FramePoller(threading.Thread):
    """a screenshot every moment from the start: how the screen changes is how long the boot takes"""

    def __init__(self, qmp, outdir, t0, interval=1.5):
        super().__init__(daemon=True)
        self.qmp, self.outdir, self.t0, self.interval = qmp, outdir, t0, interval
        self.frames, self.stop_flag, self.saved = [], threading.Event(), None
        os.makedirs(outdir, exist_ok=True)

    def run(self):
        raw = os.path.join(self.outdir, ".frame.ppm")
        last_saved = -999.0
        while not self.stop_flag.is_set():
            t = time.monotonic() - self.t0
            try:
                self.qmp.screendump(raw)
                with open(raw, "rb") as fh:
                    ppm = fh.read()
                sig = frame_signature(ppm)
                self.frames.append((t, sig))
                if self.saved is None or frame_distance(sig, self.saved) > 0.015 or t - last_saved > 30:
                    with open(os.path.join(self.outdir, f"frame-{t:07.1f}.png"), "wb") as fh:
                        fh.write(ppm_to_png(ppm))
                    self.saved, last_saved = sig, t
            except (OSError, RuntimeError, ValueError, EOFError):
                pass
            self.stop_flag.wait(self.interval)
        if os.path.exists(raw):
            os.remove(raw)

    def stop(self):
        self.stop_flag.set()
        self.join(10)


# what the initrd asks on the console for each way of unlocking the disk (systemd-ask-password)
UNLOCK_PROMPTS = {"passphrase": r"(?i)passphrase for", "tpm-pin": r"(?i)(token pin|tpm2? pin|pin for)"}
# any of the prompts, for a check that does not know which one the disk will ask first
PROMPT_WORDS = "passphrase for|token pin|tpm2? pin|pin for"
ANY_PROMPT = f"(?i)({PROMPT_WORDS})"


def prompt_or_up():
    """a pattern for the first of: a prompt for a secret, or the login on the console (the machine started)"""
    return f"(?i)({PROMPT_WORDS}|{re.escape(Guest.UP)})"


def unlock(serial, kind, secret, timeout):
    """type the secret at the prompt that the way of unlocking asks, once, and return when it was typed.
    The prompt comes from the initrd of the installed system, long after the firmware and GRUB, so typing
    here is not the early typing that Guest.wait_up guards against. The TPM alone asks nothing: None"""
    if kind not in UNLOCK_PROMPTS:
        return None
    serial.wait(UNLOCK_PROMPTS[kind], timeout)
    time.sleep(1)
    serial.write(secret + "\n")
    return time.monotonic()


def start_swtpm(statedir):
    """a software TPM 2.0 whose state is a folder, so that a second machine on the same folder is the same TPM:
    what the installer sealed to it is still there when the installed system starts. swtpm ends when the machine
    that used it is gone, so each machine gets a new swtpm on the same folder. Returns (process, socket)"""
    os.makedirs(statedir, exist_ok=True)
    sock = os.path.join(statedir, "swtpm.sock")
    # a swtpm that was killed leaves its socket behind
    if os.path.exists(sock):
        os.remove(sock)
    proc = subprocess.Popen(["swtpm", "socket", "--tpm2", "--tpmstate", f"dir={statedir}",
                             "--ctrl", f"type=unixio,path={sock}", "--flags", "not-need-init,startup-clear"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.monotonic() + 10
    while not os.path.exists(sock):
        if time.monotonic() > deadline or proc.poll() is not None:
            raise RuntimeError("swtpm did not start")
        time.sleep(0.1)
    return proc, sock


class Vm:
    def __init__(self, disk, workdir, code, varsfile, memory=4096, cpus=2, tpm_socket=None, cdrom=None, no_reboot=True, iso_as="cdrom"):
        self.workdir = workdir
        self.cmd = qemu_command(disk, workdir, code, varsfile, memory, cpus, tpm_socket, cdrom, no_reboot, iso_as)
        self.proc, self.t0, self.qmp, self.serial = None, None, None, None

    def start(self):
        os.makedirs(self.workdir, exist_ok=True)
        self.t0 = time.monotonic()
        self.qemu_log = open(os.path.join(self.workdir, "qemu.log"), "wb")
        self.proc = subprocess.Popen(self.cmd, stdout=self.qemu_log, stderr=subprocess.STDOUT)
        self.serial = Serial(os.path.join(self.workdir, "serial.sock"), os.path.join(self.workdir, "serial.log"))
        self.qmp = Qmp(os.path.join(self.workdir, "qmp.sock"))

    def elapsed(self):
        return time.monotonic() - self.t0

    def stop(self):
        if self.proc and self.proc.poll() is None:
            try:
                self.qmp.execute("quit")
            except (OSError, RuntimeError, EOFError):
                pass
            try:
                self.proc.wait(15)
            except subprocess.TimeoutExpired:
                self.proc.kill()
