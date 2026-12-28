package ui

import (
	"fmt"
	"sort"
	"strconv"
	"strings"
	"time"

	"github.com/charmbracelet/bubbles/textinput"
	tea "github.com/charmbracelet/bubbletea"
	"github.com/charmbracelet/lipgloss"

	"quarkos/control/internal/backend"
)

type (
	trLoadMsg struct {
		snap backend.SnapshotSource
		dns  []backend.DNSEvent
		at   time.Time
	}
	trCollectorMsg struct{ st backend.CollectorState }
	trTickMsg      struct{ gen int }
)

var trViews = []string{"Connections", "Applications", "Listening", "DNS"}
var trSorts = []string{"speed", "total", "program", "remote"}

type trTab struct {
	tracker   backend.Tracker
	flows     []backend.Flow
	socks     []backend.Sock
	source    backend.SnapshotSource
	haveData  bool
	dns       []backend.DNSEvent
	names     map[string]string // remote address -> a name a DNS answer gave for it
	downHist  []float64
	upHist    []float64
	view      int
	sort      int
	cur       listCursor
	filter    string
	typing    bool
	input     textinput.Model
	paused    bool
	collector backend.CollectorState
	flow      adminFlow
	gen       int
	focused   bool
	tickN     int
}

func newTraffic() *trTab {
	in := textinput.New()
	in.Prompt = "/ "
	return &trTab{input: in, names: map[string]string{}}
}

func (t *trTab) Title() string     { return "Traffic" }
func (t *trTab) SelfPaneled() bool { return true }
func (t *trTab) Capturing() bool   { return t.typing || t.flow.open }
func (t *trTab) Init() tea.Cmd     { return nil }

func (t *trTab) Badge() (string, lipgloss.Style) {
	if len(t.downHist) == 0 {
		return "", styMuted
	}
	return "↓" + shortRate(t.downHist[len(t.downHist)-1]), lipgloss.NewStyle().Foreground(lipgloss.Color("4"))
}

func shortRate(bps float64) string {
	switch {
	case bps >= 1e6:
		return fmt.Sprintf("%.1fM", bps/1e6)
	case bps >= 1e3:
		return fmt.Sprintf("%.0fK", bps/1e3)
	}
	return fmt.Sprintf("%.0fB", bps)
}

func (t *trTab) load() tea.Cmd {
	return func() tea.Msg {
		s := backend.ReadSnapshot()
		var d []backend.DNSEvent
		if s.Collector {
			d = backend.ReadDNSLog()
		}
		return trLoadMsg{s, d, time.Now()}
	}
}

func (t *trTab) loadCollector() tea.Cmd {
	return func() tea.Msg { return trCollectorMsg{backend.ReadCollector()} }
}

func (t *trTab) tick() tea.Cmd {
	gen := t.gen
	return tea.Tick(2*time.Second, func(time.Time) tea.Msg { return trTickMsg{gen} })
}

func (t *trTab) Update(msg tea.Msg) (tab, tea.Cmd) {
	switch m := msg.(type) {
	case focusMsg:
		t.focused, t.gen = true, m.gen
		return t, tea.Batch(t.load(), t.loadCollector(), t.tick())
	case blurMsg:
		t.focused = false
	case trTickMsg:
		if t.focused && m.gen == t.gen {
			t.tickN++
			cmds := []tea.Cmd{t.tick()}
			if !t.paused {
				cmds = append(cmds, t.load())
			}
			if t.tickN%5 == 0 {
				cmds = append(cmds, t.loadCollector())
			}
			return t, tea.Batch(cmds...)
		}
	case trCollectorMsg:
		t.collector = m.st
	case trLoadMsg:
		if t.paused {
			return t, nil
		}
		t.source, t.haveData = m.snap, true
		if m.snap.Err == nil {
			t.socks = m.snap.Socks
			t.flows = t.tracker.Update(m.snap.Socks, m.at)
			var down, up float64
			for _, f := range t.flows {
				down += f.Down
				up += f.Up
			}
			t.downHist, t.upHist = push(t.downHist, down), push(t.upHist, up)
		}
		t.dns = m.dns
		t.names = map[string]string{}
		for _, e := range t.dns {
			for _, a := range e.Answers {
				if (e.Type == "A" || e.Type == "AAAA") && t.names[a] == "" {
					t.names[a] = e.Name
				}
			}
		}
		t.cur.clamp(t.rowCount(), 10)
	case adminDoneMsg:
		if m.owner != "traffic" {
			return t, nil
		}
		t.flow.close()
		cmds := []tea.Cmd{t.loadCollector(), t.load()}
		if m.err != nil {
			cmds = append(cmds, fail(fmt.Errorf("it did not finish: %v", m.err)))
		}
		return t, tea.Batch(cmds...)
	case tea.KeyMsg:
		return t.key(m)
	}
	return t, nil
}

// shown are the connections that pass the filter, sorted.
func (t *trTab) shown() []backend.Flow {
	m := backend.ParseFilter(t.filter)
	var out []backend.Flow
	for _, f := range t.flows {
		if m.Match(f) {
			out = append(out, f)
		}
	}
	sort.SliceStable(out, func(i, j int) bool {
		a, b := out[i], out[j]
		switch trSorts[t.sort] {
		case "total":
			return a.Sent+a.Recv > b.Sent+b.Recv
		case "program":
			return strings.ToLower(a.Proc) < strings.ToLower(b.Proc)
		case "remote":
			return a.Remote < b.Remote
		}
		return a.Down+a.Up > b.Down+b.Up
	})
	return out
}

func (t *trTab) rowCount() int {
	switch t.view {
	case 1:
		return len(backend.ByApp(t.shown()))
	case 2:
		return len(backend.ListeningSocks(t.socks))
	case 3:
		return len(t.shownDNS())
	}
	return len(t.shown())
}

func (t *trTab) shownDNS() []backend.DNSEvent {
	f := strings.ToLower(t.filter)
	if f == "" {
		return t.dns
	}
	var out []backend.DNSEvent
	for _, e := range t.dns {
		if strings.Contains(strings.ToLower(e.Name+" "+e.Type+" "+e.Status+" "+strings.Join(e.Answers, " ")), f) {
			out = append(out, e)
		}
	}
	return out
}

func (t *trTab) key(m tea.KeyMsg) (tab, tea.Cmd) {
	k := m.String()
	if t.flow.open {
		return t, t.flow.key(k)
	}
	if t.typing {
		switch k {
		case "esc":
			t.typing, t.filter = false, ""
			t.input.SetValue("")
		case "enter":
			t.typing = false
		default:
			var c tea.Cmd
			t.input, c = t.input.Update(m)
			t.filter = strings.TrimSpace(t.input.Value())
			t.cur.pos, t.cur.top = 0, 0
			return t, c
		}
		return t, nil
	}
	n := t.rowCount()
	switch {
	case isUp(k):
		t.cur.move(-1, n, 10)
	case isDown(k):
		t.cur.move(1, n, 10)
	case k == "1" || k == "2" || k == "3" || k == "4":
		t.view = int(k[0] - '1')
		t.cur.pos, t.cur.top = 0, 0
	case k == "/":
		t.typing = true
		t.input.SetValue(t.filter)
		t.input.CursorEnd()
		t.input.Focus()
		return t, textinput.Blink
	case k == "c":
		t.filter = ""
		t.input.SetValue("")
	case k == "S":
		t.sort = (t.sort + 1) % len(trSorts)
	case k == " ":
		t.paused = !t.paused
	case k == "r":
		return t, t.load()
	case k == "s":
		verb := "start"
		if t.collector.Active {
			verb = "stop"
		}
		t.flow.ask("traffic", []backend.AdminStep{{Title: strings.ToUpper(verb[:1]) + verb[1:] + " the Traffic collector (it shows every program's connections and the DNS questions)", Body: "systemctl " + verb + " quarkos-traffic.service\n", Script: "systemctl " + verb + " quarkos-traffic.service\n"}})
	case k == "E":
		verb := "enable --now"
		if t.collector.Enabled {
			verb = "disable --now"
		}
		t.flow.ask("traffic", []backend.AdminStep{{Title: "Change whether the Traffic collector starts at every boot", Body: "systemctl " + verb + " quarkos-traffic.service\n", Script: "systemctl " + verb + " quarkos-traffic.service\n"}})
	}
	return t, nil
}

func (t *trTab) Help() string {
	switch {
	case t.flow.open:
		return "enter ask for the password  ·  esc cancel"
	case t.typing:
		return "enter keep the filter  ·  esc clear"
	}
	return "/ filter  ·  1-4 view  ·  m more  ·  S sort  ·  space pause  ·  s start or stop the collector  ·  E at boot  ·  ↑↓ select"
}

func (t *trTab) nowPanel(w int) string {
	var down, up float64
	if n := len(t.downHist); n > 0 {
		down, up = t.downHist[n-1], t.upHist[n-1]
	}
	gw := max(min(w/6, 24), 8)
	l1 := styAccent.Render("↓") + " " + styBold.Render(pad(humanRate(down), 11)) + spark(t.downHist, 0, gw, styAccent) + "   " +
		lipgloss.NewStyle().Foreground(lipgloss.Color("5")).Render("↑") + " " + styBold.Render(pad(humanRate(up), 11)) + spark(t.upHist, 0, gw, lipgloss.NewStyle().Foreground(lipgloss.Color("5")))
	src := styWarn.Render("your own programs only") + styMuted.Render("  (s starts the collector for all)")
	if t.source.Collector {
		src = styGood.Render("every program") + styMuted.Render(" (collector on)")
	}
	if t.paused {
		src += "  " + styWarn.Render(glyphWarn+" paused")
	}
	var tabs []string
	for i, v := range trViews {
		if i == t.view {
			tabs = append(tabs, lipgloss.NewStyle().Bold(true).Foreground(lipgloss.Color("0")).Background(accent).Render(fmt.Sprintf(" %d %s ", i+1, v)))
		} else {
			tabs = append(tabs, styMuted.Render(fmt.Sprintf(" %d %s ", i+1, v)))
		}
	}
	note := styMuted.Render("collector off")
	if t.collector.Active {
		note = styGood.Render(glyphOK + " collector on")
		if t.collector.Enabled {
			note += styMuted.Render(", at boot")
		}
	}
	return panel("Now", note, fit(l1, w-4)+"\n"+fit(strings.Join(tabs, "")+"   "+src, w-4), w, 4, false)
}

func (t *trTab) hostOf(f backend.Flow) string {
	if n := t.names[f.Remote]; n != "" {
		return n
	}
	return ""
}

func (t *trTab) connsPanel(w, h int) string {
	fl := t.shown()
	var rows []string
	inner := w - 4
	wide := inner >= 118
	hostW := max(14, inner-(3+4+14+6+22+7+11+11+10)-map[bool]int{true: 24, false: 0}[wide])
	hdr := "   " + pad("dir", 4) + pad("program", 14) + pad("proto", 6)
	if wide {
		hdr += pad("local", 24)
	}
	hdr += pad("remote", 22) + pad("host name", hostW) + pad("state", 7) + pad("↓ speed", 11) + pad("↑ speed", 11) + "total"
	rows = append(rows, styMuted.Render(fit(hdr, inner)))
	s, e := t.cur.window(len(fl), max(h-3, 1))
	for i := s; i < e; i++ {
		f := fl[i]
		sel := i == t.cur.pos
		prog := f.Proc
		if prog == "" {
			prog = "-"
		}
		prog = pad(prog, 14)
		if sel {
			prog = styBold.Render(prog)
		}
		dir := pad(f.Dir(), 4)
		if f.Inbound {
			dir = styWarn.Render(dir)
		}
		speed := func(v float64) string {
			if !f.HasBytes {
				return styMuted.Render(pad("-", 11))
			}
			return pad(humanRate(v), 11)
		}
		line := marker(sel) + dir + prog + pad(f.Proto, 6)
		if wide {
			line += pad(f.Local+":"+strconv.Itoa(f.LocalPort), 24)
		}
		line += pad(f.Remote+":"+strconv.Itoa(f.RemotePort), 22) + styMuted.Render(pad(t.hostOf(f), hostW)) + pad(strings.ToLower(f.State), 7) + speed(f.Down) + speed(f.Up)
		if f.HasBytes {
			line += humanBytes(f.Sent + f.Recv)
		}
		rows = append(rows, fit(line, inner))
	}
	switch {
	case t.source.Err != nil:
		rows = []string{styBad.Render("ss did not answer: " + clip(t.source.Err.Error(), w-30))}
	case !t.haveData:
		rows = []string{styMuted.Render("reading...")}
	case len(fl) == 0:
		rows = append(rows, "", styMuted.Render("No connection matches."))
	}
	title := fmt.Sprintf("Connections, by %s", trSorts[t.sort])
	note := fmt.Sprintf("%d of %d shown", len(fl), len(t.flows))
	return panel(title, note, strings.Join(rows, "\n"), w, h, true)
}

func (t *trTab) appsPanel(w, h int) string {
	apps := backend.ByApp(t.shown())
	rows := []string{styMuted.Render("   " + pad("program", 22) + pad("connections", 13) + pad("↓ speed", 12) + pad("↑ speed", 12) + pad("received", 12) + "sent")}
	s, e := t.cur.window(len(apps), max(h-3, 1))
	for i := s; i < e; i++ {
		a := apps[i]
		sel := i == t.cur.pos
		name := pad(a.Name, 22)
		if sel {
			name = styBold.Render(name)
		}
		rows = append(rows, fit(marker(sel)+name+pad(fmt.Sprint(a.Conns), 13)+pad(humanRate(a.Down), 12)+pad(humanRate(a.Up), 12)+pad(humanBytes(a.Recv), 12)+humanBytes(a.Sent), w-4))
	}
	return panel("Applications", fmt.Sprint(len(apps)), strings.Join(rows, "\n"), w, h, true)
}

func (t *trTab) listeningPanel(w, h int) string {
	ls := backend.ListeningSocks(t.socks)
	rows := []string{styMuted.Render("   " + pad("port", 12) + pad("program", 22) + pad("bound to", 24) + "reachable from the network")}
	s, e := t.cur.window(len(ls), max(h-3, 1))
	for i := s; i < e; i++ {
		l := ls[i]
		sel := i == t.cur.pos
		prog := l.Proc
		if prog == "" {
			prog = "-"
		}
		reach := styMuted.Render("only this computer")
		if l.Local != "127.0.0.1" && l.Local != "::1" && !strings.HasPrefix(l.Local, "127.") {
			reach = styWarn.Render("if the firewall allows it (see Firewall)")
		}
		name := pad(l.Proto+" "+strconv.Itoa(l.LocalPort), 12)
		if sel {
			name = styBold.Render(name)
		}
		rows = append(rows, fit(marker(sel)+name+pad(prog, 22)+pad(l.Local, 24)+reach, w-4))
	}
	return panel("Listening", fmt.Sprint(len(ls)), strings.Join(rows, "\n"), w, h, true)
}

func (t *trTab) dnsPanel(w, h int) string {
	if !t.source.Collector {
		return panel("DNS questions", "", strings.Join([]string{styMuted.Render("The DNS questions come from systemd-resolved and need the collector."),
			styMuted.Render("Press s to start it (the next screen names what it runs, and it asks for your password)."), "",
			styMuted.Render("It records which names were asked for and what came back, in memory, until restart. It does not read packets.")}, "\n"), w, h, true)
	}
	ev := t.shownDNS()
	rows := []string{styMuted.Render("   " + pad("time", 10) + pad("name", 36) + pad("type", 6) + pad("result", 10) + "answer")}
	s, e := t.cur.window(len(ev), max(h-3, 1))
	for i := s; i < e; i++ {
		x := ev[i]
		sel := i == t.cur.pos
		name := pad(x.Name, 36)
		if sel {
			name = styBold.Render(name)
		}
		res := styGood.Render(pad(x.Status, 10))
		if x.Status != "success" {
			res = styWarn.Render(pad(dash(x.Status), 10))
		}
		ans := strings.Join(x.Answers, ", ")
		rows = append(rows, fit(marker(sel)+pad(x.Time.Format("15:04:05"), 10)+name+pad(x.Type, 6)+res+ans, w-4))
	}
	return panel("DNS questions", fmt.Sprintf("%d, answered over TLS by the servers in Network", len(ev)), strings.Join(rows, "\n"), w, h, true)
}

func (t *trTab) View(w, h int) string {
	if t.flow.open {
		return t.flow.view(w, h)
	}
	top := t.nowPanel(w)
	rest := h - 4
	bar := ""
	if t.typing {
		bar = t.input.View()
	} else if t.filter != "" {
		bar = styMuted.Render("filter ") + styAccent.Render(t.filter) + styMuted.Render("   c clears")
	}
	if bar != "" {
		top += "\n" + fit(" "+bar, w)
		rest--
	}
	var main string
	switch t.view {
	case 1:
		main = t.appsPanel(w, rest)
	case 2:
		main = t.listeningPanel(w, rest)
	case 3:
		main = t.dnsPanel(w, rest)
	default:
		main = t.connsPanel(w, rest)
	}
	return top + "\n" + main
}
