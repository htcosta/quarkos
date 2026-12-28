package backend

import (
	"bufio"
	"context"
	"encoding/json"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"time"
)

// The Logs section: the journal (system services, the kernel, your session) reduced to the warnings
// and worse, and the same problem counted once however often it repeats.

// Problem is a group of messages that differ only in numbers (pids, times, addresses).
type Problem struct {
	Key      string      `json:"key"`
	Level    int         `json:"level"` // 0 fatal (emerg, alert, crit), 3 error, 4 warning
	Source   string      `json:"source"`
	Origin   string      `json:"origin"` // system, kernel, session
	Count    int         `json:"count"`
	First    time.Time   `json:"first"`
	Last     time.Time   `json:"last"`
	Message  string      `json:"message"` // the newest one
	Times    []time.Time `json:"times"`   // the newest ones, newest first
	Muted    bool        `json:"muted"`
	Explains string      `json:"explains"`
}

// FloodMin is how many times one message must repeat in the range before it is called a flood: it
// drowns out everything else in the journal and usually means something keeps failing in a loop
// (the Bluetooth dongle that logged 177 000 lines in a day).
const FloodMin = 100

// Flood is true for a message that repeated FloodMin times or more.
func (p Problem) Flood() bool { return p.Count >= FloodMin }

// PerMinute is how often the message came while it was coming (first to last), at least over one
// minute.
func (p Problem) PerMinute() float64 {
	m := p.Last.Sub(p.First).Minutes()
	if m < 1 {
		m = 1
	}
	return float64(p.Count) / m
}

func (p Problem) LevelName() string {
	switch {
	case p.Level <= 2:
		return "FATAL"
	case p.Level == 3:
		return "ERR"
	}
	return "WARN"
}

var (
	reNum = regexp.MustCompile(`0x[0-9a-fA-F]+|\d+`)
	// a kernel pointer printed without 0x ("urb 000000005be447c2"): 8 or more hex digits, with at
	// least one digit (checked in Normalize)
	reHex = regexp.MustCompile(`\b[0-9a-fA-F]{8,}\b`)
	reSp  = regexp.MustCompile(`\s+`)
)

// Normalize makes two messages that differ in numbers equal.
func Normalize(msg string) string {
	msg = reHex.ReplaceAllStringFunc(msg, func(h string) string {
		if strings.ContainsAny(h, "0123456789") {
			return "N"
		}
		return h
	})
	return strings.TrimSpace(reSp.ReplaceAllString(reNum.ReplaceAllString(msg, "N"), " "))
}

type journalProblem struct {
	Message    json.RawMessage `json:"MESSAGE"`
	Priority   string          `json:"PRIORITY"`
	Ident      string          `json:"SYSLOG_IDENTIFIER"`
	Comm       string          `json:"_COMM"`
	Unit       string          `json:"_SYSTEMD_UNIT"`
	UserUnit   string          `json:"_SYSTEMD_USER_UNIT"`
	Transport  string          `json:"_TRANSPORT"`
	Time       string          `json:"__REALTIME_TIMESTAMP"`
	UserSlice  string          `json:"_SYSTEMD_USER_SLICE"`
	SliceField string          `json:"_SYSTEMD_SLICE"`
}

// knownProblems are explanations for messages that laptops commonly log. A message that is not
// here is shown without one.
var knownProblems = []struct{ match, text string }{
	{"Microcode SW error", "The Wi-Fi card's firmware crashed and the driver restarted it. A one-off is harmless; if it repeats, the connection drops each time."},
	{"request timed out", "The network did not answer a DHCP request in time. It tries again by itself."},
	{"atomic commit failed", "A screen could not take the new picture right then (it was busy, for example while being switched on). It tries again."},
	{"failed to download metadata", "The firmware update list could not be fetched (no network at that moment). It is tried again later."},
	{"AF_ALG", "A program asked for the kernel's crypto sockets, which quarkos refuses on purpose (see SELinux)."},
	{"bootloader-update.service", "The boot loader was not updated and the computer starts as before. Usually the firmware lacks Microsoft's 2023 Secure Boot certificate: run fwupdmgr update, or see journalctl -b -u bootloader-update.service."},
	{"asound.state", "No sound levels are saved yet, which is normal on a new installation. They are written at shutdown."},
	{"org.freedesktop.portal.Documents", "quarkos turns off the Flatpak document portal on purpose."},
	{"unrecognized JEDEC id", "The kernel does not know the flash chip that holds the firmware, so it leaves it alone. Harmless."},
	{"SMBus is busy", "The firmware was using a small management bus of the mainboard at that moment. Harmless."},
	{"TDX not supported", "The processor has no Intel TDX, a server feature for protected virtual machines. Harmless."},
	{"kauditd_printk_skb", "Many security audit records came at once and the kernel printed only some of them. Harmless."},
	{"no PCM in topology for HDMI", "The sound chip has more HDMI outputs than its firmware serves. Harmless."},
	{"widget card binding deferred", "The parts of the sound card appeared one after the other and the driver waited for the rest. Harmless."},
	{"net/connman/iwd/0): error setting IPv4 forwarding", "NetworkManager tried to set up Wi-Fi Direct, which has no real network interface. Harmless."},
	{"Thermald can't run on this platform", "This ThinkPad manages its temperature itself, so the thermald service stays out. Harmless."},
	{"using dummy regulator", "The firmware does not describe a power supply of a chip, so the kernel assumes it is on. Harmless."},
	{"mapping multiple BARs", "The memory error driver (igen6) shares a part of the chipset with another driver. Harmless."},
	{"ENERGY_PERF_BIAS", "The firmware had the processor set to full performance and the kernel set it to balanced."},
	{"no address or irqs in _CRS", "The firmware describes a hardware timer incompletely; the kernel uses other timers. Harmless."},
}

// problemSet groups journal JSON lines one at a time, so a very large journal needs only as much
// memory as there are different messages.
type problemSet struct {
	by    map[string]*Problem
	muted map[string]bool
}

func newProblemSet(muted map[string]bool) *problemSet {
	return &problemSet{by: map[string]*Problem{}, muted: muted}
}

// add reads one journal line. A message is a problem when it is a warning or worse.
func (ps *problemSet) add(line []byte) {
	var e journalProblem
	if json.Unmarshal(line, &e) != nil {
		return
	}
	pr, err := strconv.Atoi(e.Priority)
	if err != nil || pr > 4 {
		return
	}
	msg := strings.TrimSpace(messageText(e.Message))
	if msg == "" {
		return
	}
	src := e.Ident
	if src == "" {
		src = e.Comm
	}
	origin := "system"
	switch {
	case e.Transport == "kernel":
		origin, src = "kernel", "kernel"
	case e.UserUnit != "" || strings.HasPrefix(e.UserSlice, "user-") || strings.HasPrefix(e.SliceField, "user-"):
		origin = "session"
	}
	if src == "" {
		src = "unknown"
	}
	level := pr
	if level < 3 {
		level = 0
	}
	key := src + "|" + Normalize(msg)
	var t time.Time
	if us, err := strconv.ParseInt(e.Time, 10, 64); err == nil {
		t = time.UnixMicro(us)
	}
	p, ok := ps.by[key]
	if !ok {
		p = &Problem{Key: key, Level: level, Source: src, Origin: origin, First: t, Last: t, Message: msg, Muted: ps.muted[key]}
		ps.by[key] = p
	}
	p.Count++
	if level < p.Level {
		p.Level = level
	}
	if t.Before(p.First) {
		p.First = t
	}
	if !t.Before(p.Last) {
		p.Last, p.Message = t, msg
	}
	// only the latest dozen times are kept (the journal gives them oldest first); a message seen 90
	// 000 times must not cost 90 000 entries
	p.Times = append(p.Times, t)
	if len(p.Times) > 24 {
		p.Times = append(p.Times[:0], p.Times[len(p.Times)-12:]...)
	}
}

func (ps *problemSet) result() []Problem {
	var out2 []Problem
	for _, p := range ps.by {
		sort.Slice(p.Times, func(i, j int) bool { return p.Times[i].After(p.Times[j]) })
		if len(p.Times) > 12 {
			p.Times = p.Times[:12]
		}
		for _, k := range knownProblems {
			if strings.Contains(p.Message, k.match) {
				p.Explains = k.text
			}
		}
		out2 = append(out2, *p)
	}
	sort.Slice(out2, func(i, j int) bool {
		a, b := out2[i], out2[j]
		if a.Level != b.Level {
			return a.Level < b.Level
		}
		if !a.Last.Equal(b.Last) {
			return a.Last.After(b.Last)
		}
		return a.Key < b.Key
	})
	return out2
}

// ParseProblems groups journal JSON lines (a whole answer in one string: what the tests and small
// answers use; ReadProblems streams). muted holds the keys the person chose to hide.
func ParseProblems(out string, muted map[string]bool) []Problem {
	ps := newProblemSet(muted)
	sc := bufio.NewScanner(strings.NewReader(out))
	sc.Buffer(make([]byte, 1<<20), 1<<20)
	for sc.Scan() {
		ps.add(sc.Bytes())
	}
	return ps.result()
}

// ReadProblems asks the journal for warnings and worse, line by line (see RunLines), asking only
// for the fields that are used.
func ReadProblems(since string, muted map[string]bool) ([]Problem, error) {
	args := []string{"-p", "warning", "-o", "json", "--no-pager", "-q",
		"--output-fields=MESSAGE,PRIORITY,SYSLOG_IDENTIFIER,_COMM,_SYSTEMD_UNIT,_SYSTEMD_USER_UNIT,_TRANSPORT,_SYSTEMD_USER_SLICE,_SYSTEMD_SLICE"}
	if since == "boot" {
		args = append(args, "-b")
	} else {
		args = append(args, "--since", since)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 60*time.Second)
	defer cancel()
	ps := newProblemSet(muted)
	if err := RunLines(ctx, "journalctl", args, ps.add); err != nil && len(ps.by) == 0 {
		return nil, err
	}
	return ps.result(), nil
}
