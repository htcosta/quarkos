package ui

import (
	"fmt"
	"os"
	"strings"
	"time"

	"github.com/charmbracelet/bubbles/textinput"
	tea "github.com/charmbracelet/bubbletea"
	"github.com/charmbracelet/lipgloss"

	"quarkos/control/internal/backend"
)

// The panels of the section, in the order tab visits them.
const (
	npConns = iota
	npEdit
	npDNS
	npTime
	npHost
	npCount
)

const netConfirmSeconds = 15

type (
	netLoadMsg struct {
		conns []backend.Conn
		dns   backend.DNS
		conf  string // chrony.conf as it is now
		clock backend.Clock
		host  string
	}
	netCfgMsg struct {
		name string
		cfg  backend.IPConfig
		err  error
	}
	netAppliedMsg struct {
		name string
		prev backend.IPConfig
		err  error
	}
	netRevertedMsg struct{ err error }
	netTickMsg     struct{ id, gen int }
	netCountMsg    struct{ id int }
)

type netTab struct {
	conns []backend.Conn
	cur   listCursor

	cfg, saved backend.IPConfig // the form, and what the connection has
	cfgFor     string           // the connection the form belongs to
	field      int              // 0 method, 1 address, 2 gateway, 3 IPv6

	dns, savedDNS backend.DNS
	dnsRow        int

	conf         string // chrony.conf now
	servers      []string
	nts          bool
	savedServers []string
	savedNTS     bool
	zone, saved0 string // wanted and current time zone
	clock        backend.Clock
	timeRow      int

	host, savedHost string

	focus   int
	input   textinput.Model
	editing string // "addr", "gw", "servers", "zone", "host", or ""
	flow    adminFlow

	// safe apply of a connection
	keeping bool
	left    int
	timerID int
	prev    backend.IPConfig
	appName string

	gen     int
	focused bool
	err     string
}

func newNetwork() *netTab {
	in := textinput.New()
	in.Prompt = "> "
	return &netTab{input: in}
}

func (t *netTab) Title() string     { return "Network" }
func (t *netTab) SelfPaneled() bool { return true }
func (t *netTab) Panels() int       { return npCount }
func (t *netTab) PanelIndex() int   { return t.focus }

// Crumb names the panel that has the focus.
func (t *netTab) Crumb() string {
	return [...]string{"Connections", "Edit", "DNS", "Time", "Host name"}[min(max(t.focus, 0), npCount-1)]
}
func (t *netTab) Capturing() bool { return t.editing != "" || t.flow.open || t.keeping }
func (t *netTab) Init() tea.Cmd   { return t.load() }

func (t *netTab) Badge() (string, lipgloss.Style) {
	switch t.dns.Mode {
	case "strict":
		return "DoT", styGood
	case "opportunistic":
		return "DoT?", styWarn
	case "off":
		return "plain", styBad
	}
	return "", styMuted
}

func (t *netTab) load() tea.Cmd {
	return func() tea.Msg {
		cs, _ := backend.ListConns()
		conf, _ := os.ReadFile(backend.ChronyConf)
		return netLoadMsg{conns: cs, dns: backend.ReadDNS(), conf: string(conf), clock: backend.ReadClock(), host: backend.ReadHostname()}
	}
}

func (t *netTab) loadCfg(name string) tea.Cmd {
	return func() tea.Msg {
		c, err := backend.ReadIPConfig(name)
		return netCfgMsg{name, c, err}
	}
}

func (t *netTab) tick() tea.Cmd {
	id, gen := t.timerID, t.gen
	return tea.Tick(6*time.Second, func(time.Time) tea.Msg { return netTickMsg{id, gen} })
}

func (t *netTab) countdown() tea.Cmd {
	id := t.timerID
	return tea.Tick(time.Second, func(time.Time) tea.Msg { return netCountMsg{id} })
}

func (t *netTab) selected() (backend.Conn, bool) {
	if t.cur.pos < 0 || t.cur.pos >= len(t.conns) {
		return backend.Conn{}, false
	}
	return t.conns[t.cur.pos], true
}

func (t *netTab) dirtyCfg() bool { return t.cfg != t.saved }

func (t *netTab) adminDirty() bool {
	return t.dns.Mode != t.savedDNS.Mode || t.dns.Preset != t.savedDNS.Preset || t.zone != t.saved0 || t.host != t.savedHost || t.nts != t.savedNTS || strings.Join(t.servers, " ") != strings.Join(t.savedServers, " ")
}

func (t *netTab) Update(msg tea.Msg) (tab, tea.Cmd) {
	switch m := msg.(type) {
	case focusMsg:
		t.focused, t.gen = true, m.gen
		return t, tea.Batch(t.load(), t.tick())
	case blurMsg:
		t.focused = false
	case netTickMsg:
		if t.focused && m.gen == t.gen {
			cmds := []tea.Cmd{t.tick()}
			if !t.keeping && t.editing == "" && !t.flow.open {
				cmds = append(cmds, t.load())
			}
			return t, tea.Batch(cmds...)
		}
	case netLoadMsg:
		old, hadSel := t.selected()
		t.conns = m.conns
		for i, c := range t.conns {
			if hadSel && c.Name == old.Name {
				t.cur.pos = i
			}
		}
		t.cur.clamp(len(t.conns), 8)
		t.clock = m.clock
		if !t.adminDirty() {
			t.dns, t.savedDNS = m.dns, m.dns
			t.conf = m.conf
			ts := backend.ParseTimeServers(m.conf)
			if len(ts.Servers) == 0 {
				ts = backend.DefaultTimeServers
			}
			t.servers, t.savedServers, t.nts, t.savedNTS = ts.Servers, ts.Servers, ts.NTS, ts.NTS
			t.zone, t.saved0 = m.clock.Zone, m.clock.Zone
			t.host, t.savedHost = m.host, m.host
		}
		if c, ok := t.selected(); ok && c.Name != t.cfgFor && !t.dirtyCfg() {
			return t, t.loadCfg(c.Name)
		}
	case netCfgMsg:
		if m.err != nil {
			t.err = m.err.Error()
			return t, nil
		}
		t.err = ""
		t.cfgFor, t.cfg, t.saved = m.name, m.cfg, m.cfg
	case netAppliedMsg:
		if m.err != nil {
			t.keeping = false
			// the connection did not come up with the new settings: put the old ones back at once
			return t, tea.Batch(fail(m.err), func() tea.Msg { return netRevertedMsg{backend.ApplyIPConfig(m.name, m.prev, t.activeConn(m.name))} })
		}
		t.keeping, t.left, t.prev, t.appName = true, netConfirmSeconds, m.prev, m.name
		t.timerID++
		return t, t.countdown()
	case netCountMsg:
		if !t.keeping || m.id != t.timerID {
			return t, nil
		}
		t.left--
		if t.left <= 0 {
			return t, t.revert("Network setting reverted")
		}
		return t, t.countdown()
	case netRevertedMsg:
		t.keeping = false
		t.cfgFor = ""
		if m.err != nil {
			return t, tea.Batch(fail(m.err), t.load())
		}
		return t, tea.Batch(status("Reverted to the previous network settings"), t.load())
	case adminDoneMsg:
		if m.owner != "network" {
			return t, nil
		}
		t.flow.close()
		if m.err != nil {
			return t, tea.Batch(t.load(), fail(fmt.Errorf("not applied: %v", m.err)))
		}
		t.savedDNS, t.savedServers, t.savedNTS, t.saved0, t.savedHost = t.dns, t.servers, t.nts, t.zone, t.host
		return t, tea.Batch(t.load(), status("Applied."))
	case tea.KeyMsg:
		return t.key(m)
	}
	return t, nil
}

func (t *netTab) activeConn(name string) bool {
	for _, c := range t.conns {
		if c.Name == name {
			return c.Active
		}
	}
	return false
}

func (t *netTab) revert(text string) tea.Cmd {
	t.keeping = false
	name, prev := t.appName, t.prev
	up := t.activeConn(name)
	return func() tea.Msg {
		if err := backend.ApplyIPConfig(name, prev, up); err != nil {
			return netRevertedMsg{err}
		}
		return netRevertedMsg{nil}
	}
}

func (t *netTab) beginEdit(target, value, prompt string) {
	t.editing = target
	t.input.SetValue(value)
	t.input.Placeholder = prompt
	t.input.CursorEnd()
	t.input.Focus()
}

func (t *netTab) key(m tea.KeyMsg) (tab, tea.Cmd) {
	k := m.String()
	if t.flow.open {
		return t, t.flow.key(k)
	}
	if t.keeping {
		switch k {
		case "y":
			t.keeping = false
			t.saved = t.cfg
			t.timerID++
			return t, tea.Batch(status("Kept"), t.load())
		case "n":
			return t, t.revert("Network setting reverted")
		}
		return t, nil
	}
	if t.editing != "" {
		switch k {
		case "esc":
			t.editing = ""
		case "enter":
			return t.finishEdit()
		default:
			var c tea.Cmd
			t.input, c = t.input.Update(m)
			return t, c
		}
		return t, nil
	}
	switch k {
	case "tab":
		t.focus = (t.focus + 1) % npCount
		return t, nil
	case "shift+tab":
		t.focus = (t.focus + npCount - 1) % npCount
		return t, nil
	case "A":
		return t.apply()
	case "r":
		return t, t.load()
	}
	switch t.focus {
	case npConns:
		switch {
		case isUp(k):
			t.cur.move(-1, len(t.conns), 8)
		case isDown(k):
			t.cur.move(1, len(t.conns), 8)
		case k == "enter":
			t.focus = npEdit
		}
		if c, ok := t.selected(); ok && c.Name != t.cfgFor && !t.dirtyCfg() {
			return t, t.loadCfg(c.Name)
		}
	case npEdit:
		return t.editKey(k)
	case npDNS:
		return t.dnsKey(k)
	case npTime:
		return t.timeKey(k)
	case npHost:
		if k == "enter" || k == "e" {
			t.beginEdit("host", t.host, "host name")
		}
	}
	return t, nil
}

func (t *netTab) editKey(k string) (tab, tea.Cmd) {
	switch {
	case isUp(k):
		t.field = max(t.field-1, 0)
	case isDown(k):
		t.field = min(t.field+1, 3)
	case k == "u": // undo
		t.cfg = t.saved
	case k == "enter" || k == " " || k == "left" || k == "right" || k == "h" || k == "l":
		switch t.field {
		case 0:
			t.cfg.Auto = !t.cfg.Auto
			if !t.cfg.Auto && t.cfg.Address == "" {
				t.cfg.Address = ""
			}
		case 1:
			if !t.cfg.Auto && (k == "enter" || k == " ") {
				t.beginEdit("addr", t.cfg.Address, "192.168.5.50/24")
			}
		case 2:
			if !t.cfg.Auto && (k == "enter" || k == " ") {
				t.beginEdit("gw", t.cfg.Gateway, "192.168.5.1")
			}
		case 3:
			t.cfg.IPv6Off = !t.cfg.IPv6Off
		}
	}
	return t, nil
}

func cycleDNSPreset(cur string, d int) string {
	keys := []string{"", "cloudflare", "quad9"}
	i := 0
	for n, k := range keys {
		if k == cur {
			i = n
		}
	}
	return keys[((i+d)%len(keys)+len(keys))%len(keys)]
}

func (t *netTab) dnsKey(k string) (tab, tea.Cmd) {
	d := 0
	switch {
	case isUp(k):
		t.dnsRow = 0
	case isDown(k):
		t.dnsRow = 1
	case k == "right" || k == "l" || k == "enter" || k == " ":
		d = 1
	case k == "left" || k == "h":
		d = -1
	}
	if d == 0 {
		return t, nil
	}
	if t.dnsRow == 0 {
		modes := []string{"strict", "opportunistic", "off"}
		i := 0
		for n, m := range modes {
			if m == t.dns.Mode {
				i = n
			}
		}
		t.dns.Mode = modes[((i+d)%3+3)%3]
	} else {
		t.dns.Preset = cycleDNSPreset(t.dns.Preset, d)
	}
	return t, nil
}

func (t *netTab) timeKey(k string) (tab, tea.Cmd) {
	switch {
	case isUp(k):
		t.timeRow = max(t.timeRow-1, 0)
	case isDown(k):
		t.timeRow = min(t.timeRow+1, 2)
	case k == "enter" || k == " " || k == "left" || k == "right" || k == "h" || k == "l":
		switch t.timeRow {
		case 0:
			if k == "enter" {
				t.beginEdit("servers", strings.Join(t.servers, " "), "ntp.example.org other.example.org")
			}
		case 1:
			t.nts = !t.nts
		case 2:
			if k == "enter" {
				t.beginEdit("zone", t.zone, "Europe/Amsterdam")
			}
		}
	case k == "d" && t.timeRow == 0:
		t.servers, t.nts = append([]string(nil), backend.DefaultTimeServers.Servers...), true
	}
	return t, nil
}

func (t *netTab) finishEdit() (tab, tea.Cmd) {
	v := strings.TrimSpace(t.input.Value())
	target := t.editing
	switch target {
	case "addr":
		t.cfg.Address = v
	case "gw":
		t.cfg.Gateway = v
	case "host":
		if !backend.ValidHostname(v) {
			return t, fail(fmt.Errorf("a host name is letters, digits and \"-\", at most 63, not starting or ending with \"-\""))
		}
		t.host = v
	case "zone":
		if !backend.ValidZone(v) {
			return t, fail(fmt.Errorf("%q is not a time zone; it looks like Europe/Amsterdam", v))
		}
		t.zone = v
	case "servers":
		f := strings.FieldsFunc(v, func(r rune) bool { return r == ' ' || r == ',' })
		if len(f) == 0 {
			return t, fail(fmt.Errorf("give at least one time server"))
		}
		for _, s := range f {
			if !backend.ValidServer(s) {
				return t, fail(fmt.Errorf("%q is not a host name or an address", s))
			}
		}
		t.servers = f
	}
	t.editing = ""
	return t, nil
}

// apply: in the connection form it changes the connection (and asks to keep it); elsewhere it
// gathers every system change that is staged.
func (t *netTab) apply() (tab, tea.Cmd) {
	if t.focus == npEdit {
		c, ok := t.selected()
		if !ok || !t.dirtyCfg() {
			return t, status("Nothing to apply: the connection is as the form says.")
		}
		if err := t.cfg.Validate(); err != nil {
			return t, fail(err)
		}
		name, cfg, prev, up := c.Name, t.cfg, t.saved, c.Active
		return t, func() tea.Msg {
			err := backend.ApplyIPConfig(name, cfg, up)
			if err == nil && !up {
				return netRevertedMsg{nil} // nothing was brought up, so there is nothing to keep or revert
			}
			return netAppliedMsg{name, prev, err}
		}
	}
	var steps []backend.AdminStep
	steps = append(steps, backend.DNSSteps(t.savedDNS, t.dns)...)
	if t.nts != t.savedNTS || strings.Join(t.servers, " ") != strings.Join(t.savedServers, " ") || t.zone != t.saved0 {
		steps = append(steps, backend.TimeSteps(t.conf, t.servers, t.nts, t.saved0, t.zone)...)
	}
	if t.host != t.savedHost {
		steps = append(steps, backend.HostnameStep(t.host))
	}
	if len(steps) == 0 {
		return t, status("Nothing to apply: the system settings are as the screen shows.")
	}
	t.flow.ask("network", steps)
	return t, nil
}

func (t *netTab) Help() string {
	switch {
	case t.flow.open:
		return "enter ask for the password  ·  esc cancel"
	case t.keeping:
		return "y keep  ·  n go back now"
	case t.editing != "":
		return "enter accept  ·  esc cancel"
	}
	apply := ""
	if t.adminDirty() && t.focus >= npDNS {
		apply = "  ·  A apply"
	}
	switch t.focus {
	case npConns:
		return "↑↓ select  ·  enter edit  ·  r refresh  ·  tab next panel"
	case npEdit:
		return "↑↓ field  ·  enter change  ·  A apply  ·  u undo  ·  tab next panel"
	case npTime:
		return "↑↓ row  ·  enter change  ·  d default servers" + apply + "  ·  tab next panel"
	}
	return "↑↓ row  ·  ←→ change  ·  enter edit" + apply + "  ·  tab next panel"
}

func radio(on bool, label string) string {
	if on {
		return styAccent.Render("(●) ") + styBold.Render(label)
	}
	return styMuted.Render("( ) " + label)
}

func (t *netTab) fieldLine(i int, label, value string, w int) string {
	sel := t.focus == npEdit && t.field == i
	l := pad(label, 9)
	if sel {
		l = styAccent.Bold(true).Render("▌") + styBold.Render(l)
	} else {
		l = " " + styMuted.Render(l)
	}
	return l + value
}

func (t *netTab) connsPanel(w, h int) string {
	var rows []string
	start, end := t.cur.window(len(t.conns), max(h-2, 1))
	for i := start; i < end; i++ {
		c := t.conns[i]
		dot := styMuted.Render(glyphNote + " ")
		if c.Active {
			dot = styGood.Render(glyphOK + " ")
		}
		name := pad(c.Name, max(10, w-4-26))
		sel := i == t.cur.pos && t.focus == npConns
		if sel {
			name = styBold.Render(name)
		}
		dev := c.Device
		if dev == "" {
			dev = "-"
		}
		rows = append(rows, marker(sel)+dot+name+" "+styMuted.Render(pad(c.Kind(), 6))+" "+styMuted.Render(dev))
	}
	if len(rows) == 0 {
		rows = []string{styMuted.Render("NetworkManager has no cable or Wi-Fi connection.")}
	}
	return panel("Connections", fmt.Sprint(len(t.conns)), strings.Join(rows, "\n"), w, h, t.focus == npConns)
}

func (t *netTab) editPanel(w, h int) string {
	c, ok := t.selected()
	if !ok {
		return panel("Edit connection", "", styMuted.Render("Select a connection."), w, h, t.focus == npEdit)
	}
	pend := func(b bool) string {
		if b {
			return styWarn.Render(" *")
		}
		return ""
	}
	addr, gw := t.cfg.Address, t.cfg.Gateway
	if t.cfg.Auto {
		addr, gw = styMuted.Render("from the network (DHCP)"), styMuted.Render("from the network (DHCP)")
	} else {
		if addr == "" {
			addr = styMuted.Render("press enter, like 192.168.5.50/24")
		}
		if gw == "" {
			gw = styMuted.Render("press enter, like 192.168.5.1 (may stay empty)")
		}
	}
	if t.editing == "addr" || t.editing == "gw" {
		if t.editing == "addr" {
			addr = t.input.View()
		} else {
			gw = t.input.View()
		}
	}
	lines := []string{
		t.fieldLine(0, "IPv4", radio(t.cfg.Auto, "Automatic")+"   "+radio(!t.cfg.Auto, "Manual")+pend(t.cfg.Auto != t.saved.Auto), w),
		t.fieldLine(1, "address", addr+pend(!t.cfg.Auto && t.cfg.Address != t.saved.Address), w),
		t.fieldLine(2, "gateway", gw+pend(!t.cfg.Auto && t.cfg.Gateway != t.saved.Gateway), w),
		t.fieldLine(3, "IPv6", radio(!t.cfg.IPv6Off, "Automatic")+"   "+radio(t.cfg.IPv6Off, "Off")+pend(t.cfg.IPv6Off != t.saved.IPv6Off), w),
		"",
	}
	if !c.Active {
		lines = append(lines, styMuted.Render("This connection is not in use: A saves it, it applies when you use it."))
	} else {
		lines = append(lines, styWarn.Render(glyphWarn)+" A fixed address can cut you off. After A you have "+fmt.Sprint(netConfirmSeconds)+" s to", "  press y, or it goes back to the old settings.")
	}
	if t.err != "" {
		lines = append(lines, styBad.Render(clip(t.err, w-4)))
	}
	return panel("Edit: "+c.Name, "", strings.Join(lines, "\n"), w, h, t.focus == npEdit)
}

func (t *netTab) rowMark(focus, row, cur int) string {
	if t.focus == focus && row == cur {
		return styAccent.Bold(true).Render("▌")
	}
	return " "
}

func (t *netTab) dnsPanel(w, h int) string {
	modeNote := map[string]string{"strict": "every lookup is encrypted, no fallback", "opportunistic": "encrypted when possible, plain when not", "off": "the network's own DNS, plain"}[t.dns.Mode]
	preset := "custom servers"
	for _, p := range backend.DNSPresets {
		if p.Key == t.dns.Preset {
			preset = p.Label
		}
	}
	pm := func(b bool) string {
		if b {
			return styWarn.Render(" *")
		}
		return ""
	}
	mode := radio(t.dns.Mode == "strict", "strict") + " " + radio(t.dns.Mode == "opportunistic", "opportunistic") + " " + radio(t.dns.Mode == "off", "off")
	lines := []string{
		t.rowMark(npDNS, 0, t.dnsRow) + styMuted.Render("mode   ") + mode + pm(t.dns.Mode != t.savedDNS.Mode),
		"        " + styMuted.Render(modeNote),
		t.rowMark(npDNS, 1, t.dnsRow) + styMuted.Render("servers") + " " + preset + pm(t.dns.Preset != t.savedDNS.Preset),
	}
	for _, s := range t.dns.Servers {
		if t.dns.Preset == t.savedDNS.Preset {
			lines = append(lines, "        "+styMuted.Render(s))
		}
	}
	return panel("DNS", styMuted.Render("quarkos system dns"), strings.Join(lines, "\n"), w, h, t.focus == npDNS)
}

func (t *netTab) timePanel(w, h int) string {
	pm := func(b bool) string {
		if b {
			return styWarn.Render(" *")
		}
		return ""
	}
	sync := styWarn.Render(glyphWarn + " not synchronised")
	if t.clock.Synced {
		sync = styGood.Render(glyphOK) + " synchronised"
	}
	servers := strings.Join(t.servers, ", ")
	if t.editing == "servers" {
		servers = t.input.View()
	}
	zone := t.zone
	if t.editing == "zone" {
		zone = t.input.View()
	}
	nts := radio(t.nts, "NTS (authenticated)") + "  " + radio(!t.nts, "plain NTP")
	lines := []string{
		sync + "   " + kv("clock", time.Now().Format("15:04:05 MST")),
		t.rowMark(npTime, 0, t.timeRow) + styMuted.Render("servers ") + fit(servers, w-16) + pm(strings.Join(t.servers, " ") != strings.Join(t.savedServers, " ")),
		t.rowMark(npTime, 1, t.timeRow) + styMuted.Render("security ") + nts + pm(t.nts != t.savedNTS),
		t.rowMark(npTime, 2, t.timeRow) + styMuted.Render("zone    ") + zone + pm(t.zone != t.saved0),
	}
	return panel("Time", styMuted.Render("chrony"), strings.Join(lines, "\n"), w, h, t.focus == npTime)
}

func (t *netTab) hostPanel(w, h int) string {
	name := t.host
	if t.editing == "host" {
		name = t.input.View()
	}
	pm := ""
	if t.host != t.savedHost {
		pm = styWarn.Render(" *")
	}
	lines := []string{t.rowMark(npHost, 0, 0) + styMuted.Render("name ") + name + pm, "", styMuted.Render("letters, digits, \"-\"")}
	return panel("Host", "", strings.Join(lines, "\n"), w, h, t.focus == npHost)
}

func (t *netTab) View(w, h int) string {
	if t.flow.open {
		return t.flow.view(w, h)
	}
	if t.keeping {
		body := []string{
			fmt.Sprintf("%s now has the new settings.", t.appName), "If you can still reach what you need, keep them.",
			styWarn.Render(strings.Repeat("█", t.left)) + styMuted.Render(strings.Repeat("░", max(netConfirmSeconds-t.left, 0))) + fmt.Sprintf("  reverting in %d s", t.left), "",
			question(styBold.Render("y") + " keep   " + styBold.Render("n") + " go back now   (no answer goes back)"),
		}
		return lipgloss.Place(w, h, lipgloss.Center, lipgloss.Center, panel("Keep the new network settings?", "", strings.Join(body, "\n"), min(w, 80), len(body)+2, true))
	}
	topH := min(max(h*45/100, 9), 11)
	lw := (w - 1) * 40 / 100
	top := joinH(1, t.connsPanel(lw, topH), t.editPanel(w-lw-1, topH))
	botH := h - topH
	if botH < 5 {
		return top
	}
	var bot string
	if w >= 110 {
		dw := (w - 2) * 36 / 100
		tw := (w - 2) * 40 / 100
		bot = joinH(1, t.dnsPanel(dw, botH), t.timePanel(tw, botH), t.hostPanel(w-2-dw-tw, botH))
	} else { // narrow: the panel in focus of the three
		switch t.focus {
		case npTime:
			bot = t.timePanel(w, botH)
		case npHost:
			bot = t.hostPanel(w, botH)
		default:
			bot = t.dnsPanel(w, botH)
		}
	}
	return top + "\n" + bot
}

// UsesLeft: this page keeps the Left key for its own values, so Esc takes the focus to the list of
// sections.
func (t *netTab) UsesLeft() bool { return true }
