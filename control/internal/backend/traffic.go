package backend

import (
	"context"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"time"
)

// The Traffic section. Without the collector it reads `ss` as the person at the keyboard: their own
// programs' connections, with names and byte counters. With the collector (quarkos-traffic.service,
// which the person starts) a root service writes the same snapshot for every program and a log of
// the DNS questions systemd-resolved was asked, and this section reads those files. Nothing is
// captured from the wire.

// TrafficDir is overridable for tests.
var TrafficDir = "/run/quarkos-traffic"

// Sock is one line of `ss -H -tunapi -a`.
type Sock struct {
	Proto      string `json:"proto"` // tcp, udp
	State      string `json:"state"`
	Local      string `json:"local"`
	LocalPort  int    `json:"local_port"`
	Remote     string `json:"remote"`
	RemotePort int    `json:"remote_port"`
	Proc       string `json:"proc"`
	PID        int    `json:"pid"`
	Sent, Recv uint64 // bytes so far (TCP only)
	HasBytes   bool
	Listen     bool
	Inbound    bool // somebody connected to a port this computer listens on
}

var (
	reUsers = regexp.MustCompile(`users:\(\("([^"]*)",pid=(\d+)`)
	reSent  = regexp.MustCompile(`bytes_sent:(\d+)`)
	reRecv  = regexp.MustCompile(`bytes_received:(\d+)`)
)

func splitAddrPort(s string) (string, int) {
	i := strings.LastIndex(s, ":")
	if i < 0 {
		return s, 0
	}
	host := strings.Trim(s[:i], "[]")
	if j := strings.Index(host, "%"); j >= 0 {
		host = host[:j]
	}
	p, _ := strconv.Atoi(s[i+1:])
	return host, p
}

// ParseSS reads the output of `ss -H -tunapi -a`: a line per socket, and for TCP a second, indented
// line of details.
func ParseSS(out string) []Sock {
	var socks []Sock
	listening := map[string]bool{}
	for _, line := range strings.Split(out, "\n") {
		if strings.TrimSpace(line) == "" {
			continue
		}
		if line[0] == ' ' || line[0] == '\t' { // details of the socket above
			if len(socks) == 0 {
				continue
			}
			s := &socks[len(socks)-1]
			if m := reSent.FindStringSubmatch(line); m != nil {
				s.Sent, _ = strconv.ParseUint(m[1], 10, 64)
				s.HasBytes = true
			}
			if m := reRecv.FindStringSubmatch(line); m != nil {
				s.Recv, _ = strconv.ParseUint(m[1], 10, 64)
				s.HasBytes = true
			}
			continue
		}
		f := strings.Fields(line)
		if len(f) < 6 {
			continue
		}
		s := Sock{Proto: f[0], State: f[1]}
		s.Local, s.LocalPort = splitAddrPort(f[4])
		s.Remote, s.RemotePort = splitAddrPort(f[5])
		if m := reUsers.FindStringSubmatch(line); m != nil {
			s.Proc = m[1]
			s.PID, _ = strconv.Atoi(m[2])
		}
		s.Listen = s.State == "LISTEN" || (s.Proto == "udp" && s.State == "UNCONN")
		if s.Listen {
			listening[s.Proto+strconv.Itoa(s.LocalPort)] = true
		}
		socks = append(socks, s)
	}
	for i := range socks {
		s := &socks[i]
		s.Inbound = !s.Listen && listening[s.Proto+strconv.Itoa(s.LocalPort)] && s.RemotePort != 0
	}
	return socks
}

// Flow is a connection with its speed.
type Flow struct {
	Sock
	Down, Up float64 // bytes per second since the last sample
}

func (s Sock) key() string {
	return s.Proto + "|" + s.Local + ":" + strconv.Itoa(s.LocalPort) + "|" + s.Remote + ":" + strconv.Itoa(s.RemotePort) + "|" + strconv.Itoa(s.PID)
}

// Tracker turns two snapshots into speeds.
type Tracker struct {
	prev map[string]Sock
	at   time.Time
}

// Update returns the connections (not the listening sockets) with their speeds since the last call.
func (t *Tracker) Update(socks []Sock, now time.Time) []Flow {
	dt := now.Sub(t.at).Seconds()
	cur := map[string]Sock{}
	var out []Flow
	for _, s := range socks {
		if s.Listen || s.RemotePort == 0 {
			continue
		}
		cur[s.key()] = s
		f := Flow{Sock: s}
		if p, ok := t.prev[s.key()]; ok && dt > 0 && s.HasBytes && p.HasBytes && s.Recv >= p.Recv && s.Sent >= p.Sent {
			f.Down, f.Up = float64(s.Recv-p.Recv)/dt, float64(s.Sent-p.Sent)/dt
		}
		out = append(out, f)
	}
	t.prev, t.at = cur, now
	return out
}

// App is one program's connections added up.
type App struct {
	Name     string
	Conns    int
	Down, Up float64
	Sent     uint64
	Recv     uint64
}

func ByApp(fs []Flow) []App {
	m := map[string]*App{}
	for _, f := range fs {
		n := f.Proc
		if n == "" {
			n = "(not shown)"
		}
		a := m[n]
		if a == nil {
			a = &App{Name: n}
			m[n] = a
		}
		a.Conns++
		a.Down += f.Down
		a.Up += f.Up
		a.Sent += f.Sent
		a.Recv += f.Recv
	}
	var out []App
	for _, a := range m {
		out = append(out, *a)
	}
	sort.Slice(out, func(i, j int) bool {
		if ri, rj := out[i].Down+out[i].Up, out[j].Down+out[j].Up; ri != rj {
			return ri > rj
		}
		return out[i].Name < out[j].Name
	})
	return out
}

// Listeners are the sockets waiting for connections, with the program.
func ListeningSocks(socks []Sock) []Sock {
	var out []Sock
	seen := map[string]bool{}
	for _, s := range socks {
		if !s.Listen {
			continue
		}
		k := s.Proto + strconv.Itoa(s.LocalPort) + s.Proc
		if seen[k] {
			continue
		}
		seen[k] = true
		out = append(out, s)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].LocalPort < out[j].LocalPort })
	return out
}

// ---- the filter: "app:brave|mise !port:53 rate>100K" ----

// Matcher decides whether a flow is shown.
type Matcher struct{ terms []term }

type term struct {
	neg     bool
	field   string // "", app, host, port, proto, dir, state, rate, total
	any     []string
	cmp     string // > or <
	num     float64
	numeric bool
}

func parseSize(s string) (float64, bool) {
	mul := 1.0
	s = strings.TrimSpace(strings.ToUpper(s))
	for suf, m := range map[string]float64{"K": 1e3, "M": 1e6, "G": 1e9} {
		if strings.HasSuffix(s, suf) {
			mul, s = m, strings.TrimSuffix(s, suf)
		}
	}
	v, err := strconv.ParseFloat(s, 64)
	return v * mul, err == nil
}

// ParseFilter understands words (match any column), a|b (either), !x (not), field:value and
// field>value for rate and total.
func ParseFilter(q string) Matcher {
	var m Matcher
	for _, w := range strings.Fields(q) {
		t := term{}
		if strings.HasPrefix(w, "!") {
			t.neg, w = true, w[1:]
		}
		if i := strings.IndexAny(w, "<>"); i > 0 {
			if v, ok := parseSize(w[i+1:]); ok {
				t.field, t.cmp, t.num, t.numeric = strings.ToLower(w[:i]), w[i:i+1], v, true
				m.terms = append(m.terms, t)
				continue
			}
		}
		if f, v, ok := strings.Cut(w, ":"); ok && f != "" {
			switch strings.ToLower(f) {
			case "app", "host", "port", "proto", "dir", "state", "ip":
				t.field, w = strings.ToLower(f), v
			}
		}
		for _, a := range strings.Split(strings.ToLower(w), "|") {
			if a != "" {
				t.any = append(t.any, a)
			}
		}
		if len(t.any) > 0 {
			m.terms = append(m.terms, t)
		}
	}
	return m
}

func (f Flow) Dir() string {
	if f.Inbound {
		return "in"
	}
	return "out"
}

func (t term) holds(f Flow) bool {
	if t.numeric {
		v := f.Down + f.Up
		if t.field == "total" {
			v = float64(f.Sent + f.Recv)
		}
		if t.cmp == ">" {
			return v > t.num
		}
		return v < t.num
	}
	hay := map[string]string{
		"app":   strings.ToLower(f.Proc),
		"host":  strings.ToLower(f.Remote),
		"ip":    strings.ToLower(f.Remote),
		"port":  strconv.Itoa(f.RemotePort) + " " + strconv.Itoa(f.LocalPort),
		"proto": f.Proto,
		"dir":   f.Dir(),
		"state": strings.ToLower(f.State),
	}
	var text string
	if t.field == "" {
		text = strings.Join([]string{hay["app"], hay["host"], hay["port"], hay["proto"], hay["dir"], hay["state"]}, " ")
	} else {
		text = hay[t.field]
	}
	for _, a := range t.any {
		if t.field == "port" {
			for _, p := range strings.Fields(text) {
				if p == a {
					return true
				}
			}
			continue
		}
		if strings.Contains(text, a) {
			return true
		}
	}
	return false
}

func (m Matcher) Match(f Flow) bool {
	for _, t := range m.terms {
		if t.holds(f) == t.neg {
			return false
		}
	}
	return true
}

// ---- reading the snapshot ----

// SnapshotSource says where the numbers came from.
type SnapshotSource struct {
	Socks     []Sock
	Collector bool // read from the collector's file: every program is there
	Err       error
}

func ReadSnapshot() SnapshotSource {
	p := filepath.Join(TrafficDir, "ss.txt")
	if st, err := os.Stat(p); err == nil && time.Since(st.ModTime()) < 10*time.Second {
		if b, err := os.ReadFile(p); err == nil {
			return SnapshotSource{Socks: ParseSS(string(b)), Collector: true}
		}
	}
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	out, err := exec.CommandContext(ctx, "ss", "-H", "-tunapi", "-a").Output()
	if err != nil && len(out) == 0 {
		return SnapshotSource{Err: err}
	}
	return SnapshotSource{Socks: ParseSS(string(out))}
}

// ---- DNS ----

// DNSEvent is one question systemd-resolved was asked and how it was answered.
type DNSEvent struct {
	Time    time.Time `json:"time"`
	Name    string    `json:"name"`
	Type    string    `json:"type"`
	Status  string    `json:"status"`
	Answers []string  `json:"answers"`
}

// ParseDNSLog reads the collector's log: `<unix time>\t<line of resolvectl monitor>`, newest first
// on return.
func ParseDNSLog(s string) []DNSEvent {
	var done []DNSEvent
	var pending []DNSEvent
	flush := func() {
		done = append(done, pending...)
		pending = nil
	}
	for _, l := range strings.Split(s, "\n") {
		ts, line, ok := strings.Cut(l, "\t")
		if !ok {
			continue
		}
		var t time.Time
		if f, err := strconv.ParseFloat(ts, 64); err == nil {
			t = time.Unix(int64(f), 0)
		}
		line = strings.TrimSpace(line)
		switch {
		case strings.HasPrefix(line, "→ Q:"):
			f := strings.Fields(strings.TrimPrefix(line, "→ Q:"))
			if len(f) >= 3 {
				// a new question after a finished one starts a new block
				if len(pending) > 0 && pending[0].Status != "" {
					flush()
				}
				pending = append(pending, DNSEvent{Time: t, Name: f[0], Type: f[2]})
			}
		case strings.HasPrefix(line, "← S:"):
			st := strings.TrimSpace(strings.TrimPrefix(line, "← S:"))
			for i := range pending {
				pending[i].Status = st
			}
		case strings.HasPrefix(line, "← A:"):
			f := strings.Fields(strings.TrimPrefix(line, "← A:"))
			if len(f) >= 4 {
				for i := range pending {
					if pending[i].Name == f[0] && (pending[i].Type == f[2] || f[2] == "CNAME") {
						pending[i].Answers = append(pending[i].Answers, strings.Join(f[3:], " "))
					}
				}
			}
		}
	}
	flush()
	for i, j := 0, len(done)-1; i < j; i, j = i+1, j-1 {
		done[i], done[j] = done[j], done[i]
	}
	return done
}

func ReadDNSLog() []DNSEvent {
	b, err := os.ReadFile(filepath.Join(TrafficDir, "dns.log"))
	if err != nil {
		return nil
	}
	return ParseDNSLog(string(b))
}

// CollectorState is what systemd says about quarkos-traffic.service.
type CollectorState struct{ Active, Enabled bool }

func ReadCollector() CollectorState {
	a, _ := run("systemctl", "is-active", "quarkos-traffic.service")
	e, _ := run("systemctl", "is-enabled", "quarkos-traffic.service")
	return CollectorState{strings.TrimSpace(a) == "active", strings.TrimSpace(e) == "enabled"}
}
