package backend

import (
	"bufio"
	"os"
	"os/user"
	"path/filepath"
	"strconv"
	"strings"
	"syscall"
	"time"
)

// ProcRoot and SysRoot are overridable for tests.
var (
	ProcRoot = "/proc"
	SysRoot  = "/sys"
)

// Host is what the header shows: who and what this machine is.
type Host struct {
	Name    string        `json:"name"`
	User    string        `json:"user"`
	OS      string        `json:"os"`
	Kernel  string        `json:"kernel"`
	Session string        `json:"session"`
	Uptime  time.Duration `json:"uptime"`
}

func ReadHost() Host {
	h := Host{Session: os.Getenv("XDG_CURRENT_DESKTOP"), OS: "quarkos"}
	h.Name = readTrim(filepath.Join(ProcRoot, "sys/kernel/hostname"))
	h.Kernel = readTrim(filepath.Join(ProcRoot, "sys/kernel/osrelease"))
	if u, err := user.Current(); err == nil {
		h.User = u.Username
	}
	if h.Session == "" {
		h.Session = "-"
	}
	if b, err := os.ReadFile("/etc/os-release"); err == nil {
		for _, l := range strings.Split(string(b), "\n") {
			if v, ok := strings.CutPrefix(l, "PRETTY_NAME="); ok {
				h.OS = strings.Trim(v, `"`)
			}
		}
	}
	h.Uptime = ParseUptime(readTrim(filepath.Join(ProcRoot, "uptime")))
	return h
}

// ParseUptime reads /proc/uptime ("12345.67 54321.00").
func ParseUptime(s string) time.Duration {
	f := strings.Fields(s)
	if len(f) == 0 {
		return 0
	}
	sec, _ := strconv.ParseFloat(f[0], 64)
	return time.Duration(sec * float64(time.Second))
}

// CPUTimes are the jiffy counters of the first line of /proc/stat.
type CPUTimes struct{ User, System, Idle, IOWait, Other uint64 }

func (c CPUTimes) total() uint64 { return c.User + c.System + c.Idle + c.IOWait + c.Other }

// ParseCPUTimes parses the "cpu " line of /proc/stat.
func ParseCPUTimes(stat string) (CPUTimes, bool) {
	for _, l := range strings.Split(stat, "\n") {
		if !strings.HasPrefix(l, "cpu ") {
			continue
		}
		f := strings.Fields(l)[1:]
		n := make([]uint64, 8)
		for i := 0; i < len(f) && i < 8; i++ {
			n[i], _ = strconv.ParseUint(f[i], 10, 64)
		}
		// user nice system idle iowait irq softirq steal
		return CPUTimes{User: n[0] + n[1], System: n[2] + n[5] + n[6], Idle: n[3], IOWait: n[4], Other: n[7]}, true
	}
	return CPUTimes{}, false
}

func ReadCPUTimes() (CPUTimes, bool) {
	b, err := os.ReadFile(filepath.Join(ProcRoot, "stat"))
	if err != nil {
		return CPUTimes{}, false
	}
	return ParseCPUTimes(string(b))
}

// CPUUsage is the share of time (percent) between two samples.
type CPUUsage struct{ Busy, User, System, IOWait float64 }

func CPUBetween(a, b CPUTimes) CPUUsage {
	d := float64(b.total() - a.total())
	if d <= 0 || b.total() < a.total() {
		return CPUUsage{}
	}
	pct := func(x, y uint64) float64 { return 100 * float64(x-y) / d }
	return CPUUsage{
		Busy:   100 - pct(b.Idle+b.IOWait, a.Idle+a.IOWait),
		User:   pct(b.User, a.User),
		System: pct(b.System, a.System),
		IOWait: pct(b.IOWait, a.IOWait),
	}
}

// Threads is the number of logical CPUs.
func Threads() int {
	b, err := os.ReadFile(filepath.Join(ProcRoot, "cpuinfo"))
	if err != nil {
		return 0
	}
	n := 0
	for _, l := range strings.Split(string(b), "\n") {
		if strings.HasPrefix(l, "processor") {
			n++
		}
	}
	return n
}

// Mem is /proc/meminfo in bytes.
type Mem struct{ Total, Available, Cached, SwapTotal, SwapFree uint64 }

func (m Mem) Used() uint64 {
	if m.Available > m.Total {
		return 0
	}
	return m.Total - m.Available
}

func ParseMeminfo(s string) Mem {
	var m Mem
	sc := bufio.NewScanner(strings.NewReader(s))
	for sc.Scan() {
		f := strings.Fields(sc.Text())
		if len(f) < 2 {
			continue
		}
		v, _ := strconv.ParseUint(f[1], 10, 64)
		v *= 1024
		switch f[0] {
		case "MemTotal:":
			m.Total = v
		case "MemAvailable:":
			m.Available = v
		case "Cached:":
			m.Cached = v
		case "SwapTotal:":
			m.SwapTotal = v
		case "SwapFree:":
			m.SwapFree = v
		}
	}
	return m
}

func ReadMem() Mem {
	b, _ := os.ReadFile(filepath.Join(ProcRoot, "meminfo"))
	return ParseMeminfo(string(b))
}

// ParseLoad reads /proc/loadavg.
func ParseLoad(s string) [3]float64 {
	var l [3]float64
	f := strings.Fields(s)
	for i := 0; i < 3 && i < len(f); i++ {
		l[i], _ = strconv.ParseFloat(f[i], 64)
	}
	return l
}

func ReadLoad() [3]float64 { return ParseLoad(readTrim(filepath.Join(ProcRoot, "loadavg"))) }

// ReadTemp is the hottest processor temperature in degrees Celsius, 0 when none is found.
func ReadTemp() float64 {
	best := 0.0
	dirs, _ := filepath.Glob(filepath.Join(SysRoot, "class/hwmon/hwmon*"))
	for _, d := range dirs {
		switch readTrim(filepath.Join(d, "name")) {
		case "coretemp", "k10temp", "zenpower", "cpu_thermal":
		default:
			continue
		}
		ins, _ := filepath.Glob(filepath.Join(d, "temp*_input"))
		for _, in := range ins {
			if v, err := strconv.ParseFloat(readTrim(in), 64); err == nil && v/1000 > best {
				best = v / 1000
			}
		}
	}
	return best
}

// Disk is the usage of one mounted file system.
type Disk struct {
	Mount string `json:"mount"`
	Total uint64 `json:"total"`
	Used  uint64 `json:"used"`
}

// ReadDisks reports the file systems that matter on this layout. The root is a read-only image, so
// the volume with everything on it is /var (reported as "system"), and /boot and the EFI partition
// when they are separate. A mount point that is only a folder of another file system is left out.
func ReadDisks() []Disk {
	var out []Disk
	seen := map[[2]int32]bool{}
	for _, m := range []struct{ path, name string }{{"/var", "system"}, {"/boot", "/boot"}, {"/boot/efi", "/boot/efi"}} {
		var st syscall.Statfs_t
		if err := syscall.Statfs(m.path, &st); err != nil {
			continue
		}
		fsid := [2]int32{st.Fsid.X__val[0], st.Fsid.X__val[1]}
		if seen[fsid] {
			continue
		}
		seen[fsid] = true
		total := st.Blocks * uint64(st.Bsize)
		free := st.Bavail * uint64(st.Bsize)
		if total == 0 {
			continue
		}
		out = append(out, Disk{Mount: m.name, Total: total, Used: total - free})
	}
	return out
}

// ParseNetDev sums received and sent bytes of /proc/net/dev over the real interfaces (not loopback,
// containers, bridges or veths).
func ParseNetDev(s string) (rx, tx uint64) {
	for _, l := range strings.Split(s, "\n") {
		name, rest, ok := strings.Cut(l, ":")
		if !ok {
			continue
		}
		name = strings.TrimSpace(name)
		if name == "lo" || strings.HasPrefix(name, "veth") || strings.HasPrefix(name, "podman") || strings.HasPrefix(name, "br-") ||
			strings.HasPrefix(name, "docker") || strings.HasPrefix(name, "virbr") {
			continue
		}
		f := strings.Fields(rest)
		if len(f) < 9 {
			continue
		}
		r, _ := strconv.ParseUint(f[0], 10, 64)
		t, _ := strconv.ParseUint(f[8], 10, 64)
		rx += r
		tx += t
	}
	return
}

func ReadNetBytes() (rx, tx uint64) {
	b, _ := os.ReadFile(filepath.Join(ProcRoot, "net/dev"))
	return ParseNetDev(string(b))
}

// ReadSys reads a file under /sys, trimmed ("" when it is not there).
func ReadSys(rel string) string { return readTrim(filepath.Join(SysRoot, rel)) }
