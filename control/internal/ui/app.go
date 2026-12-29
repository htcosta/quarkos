package ui

import (
	"strings"
	"time"

	"github.com/charmbracelet/bubbles/textinput"
	tea "github.com/charmbracelet/bubbletea"
	"github.com/charmbracelet/lipgloss"

	"quarkos/control/internal/backend"
)

// section is one screen of quarkos-control: a name (the command-line word and what ":" matches),
// the group it sits in on the left, and the tab that draws it.
type section struct {
	name    string
	group   string
	aliases []string
	t       tab
}

// groups in the order the palette shows them.
var groupOrder = []string{"", "connect", "devices", "security", "system"}

type clearStatusMsg struct{ id int }

// App is the whole of quarkos-control. There is no list of sections on the screen: the dashboard is
// the home level, a tile opens its section (Enter), the palette (:) goes to any section, [ and ]
// step through them, and Esc from a page comes back to the dashboard.
type App struct {
	secs      []section
	active    int
	w, h      int
	focusGen  int
	statusTxt string
	statusErr bool
	statusID  int
	host      backend.Host
	pal       *palette
	help      bool        // the ? overlay: all the keys of the page
	menu      *actionMenu // the list of actions of the selected row, open over the page
}

const (
	minW, minH = 40, 12
)

// New builds quarkos-control with the section of the given name selected (empty or unknown: the
// dashboard).
func New(start string) *App {
	a := &App{host: backend.ReadHost()}
	a.secs = []section{
		{"dashboard", "", []string{"home", "overview"}, newDashboard()},
		{"wifi", "connect", []string{"wi-fi", "wlan"}, newWifi()},
		{"bluetooth", "connect", []string{"bt"}, newBluetooth()},
		{"network", "connect", []string{"dns", "ntp", "time", "host", "hostname", "ip", "ethernet"}, newNetwork()},
		{"vpn", "connect", []string{"netbird", "tailscale", "twingate", "tunnel"}, newVPN()},
		{"firewall", "connect", []string{"fw", "nftables", "ports"}, newFirewall()},
		{"traffic", "connect", []string{"connections", "net", "dnsq", "ss"}, newTraffic()},
		{"sound", "devices", []string{"audio", "volume"}, newSound()},
		{"displays", "devices", []string{"screens", "monitor", "display"}, newScreens()},
		{"power", "devices", []string{"battery", "lid"}, newPower()},
		{"security", "security", []string{"audit", "grype", "secrets", "scan", "leaks"}, newSecurity()},
		{"selinux", "security", []string{"avc", "denials", "se"}, newSELinux()},
		{"logs", "security", []string{"log", "journal", "errors", "dmesg"}, newLogs()},
		{"hardware", "system", []string{"firmware", "usb", "fwupd", "devices"}, newHardware()},
		{"updates", "system", []string{"update", "upgrade", "mise", "bootc"}, newUpdates()},
		{"backup", "system", []string{"restic", "s3", "snapshots"}, newBackup()},
		{"trash", "system", []string{"rm", "bin", "deleted", "recycle"}, newTrash()},
	}
	if d, ok := a.secs[0].t.(*dashboard); ok {
		if hw, ok := a.secs[a.find("hardware")].t.(*hwTab); ok {
			d.hardware = hw.Summary
		}
	}
	if i := a.find(start); i >= 0 {
		a.active = i
	}
	return a
}

// find returns the index of the section called name (or one of its aliases), -1 when there is none.
func (a *App) find(name string) int {
	name = strings.ToLower(strings.TrimSpace(name))
	if name == "" {
		return -1
	}
	for i, s := range a.secs {
		if s.name == name {
			return i
		}
		for _, al := range s.aliases {
			if al == name {
				return i
			}
		}
	}
	return -1
}

// Has tells whether name is a section or one of its aliases.
func (a *App) Has(name string) bool { return a.find(name) >= 0 }

func (a *App) Init() tea.Cmd {
	cmds := []tea.Cmd{}
	for _, s := range a.secs {
		cmds = append(cmds, s.t.Init())
	}
	a.focusGen++
	cmds = append(cmds, func() tea.Msg { return focusMsg{gen: a.focusGen} })
	return tea.Batch(cmds...)
}

func (a *App) cur() tab { return a.secs[a.active].t }

func (a *App) switchTo(i int) tea.Cmd {
	n := len(a.secs)
	i = (i%n + n) % n
	if i == a.active {
		return nil
	}
	var cmds []tea.Cmd
	var c tea.Cmd
	a.secs[a.active].t, c = a.secs[a.active].t.Update(blurMsg{})
	cmds = append(cmds, c)
	a.active = i
	a.focusGen++
	a.secs[a.active].t, c = a.secs[a.active].t.Update(focusMsg{gen: a.focusGen})
	cmds = append(cmds, c)
	return tea.Batch(cmds...)
}

func (a *App) forward(msg tea.Msg) tea.Cmd {
	var c tea.Cmd
	a.secs[a.active].t, c = a.secs[a.active].t.Update(msg)
	return c
}

func (a *App) Update(msg tea.Msg) (tea.Model, tea.Cmd) {
	switch m := msg.(type) {
	case tea.WindowSizeMsg:
		a.w, a.h = m.Width, m.Height
		return a, nil
	case statusMsg:
		a.statusTxt, a.statusErr = m.text, m.err
		a.statusID++
		id := a.statusID
		return a, tea.Tick(7*time.Second, func(time.Time) tea.Msg { return clearStatusMsg{id} })
	case clearStatusMsg:
		if m.id == a.statusID {
			a.statusTxt = ""
		}
		return a, nil
	case gotoMsg:
		if i := a.find(m.name); i >= 0 {
			return a, a.switchTo(i)
		}
		return a, nil
	case tea.MouseMsg:
		return a, a.mouse(m)
	case tea.KeyMsg:
		return a, a.key(m)
	}
	if f, ok := msg.(focusMsg); ok { // the start-up focus is for the section that starts selected only
		return a, a.forward(f)
	}
	// everything else (results of commands, ticks) goes to every section; each ignores what is not its
	// own
	var cmds []tea.Cmd
	for i := range a.secs {
		var c tea.Cmd
		a.secs[i].t, c = a.secs[i].t.Update(msg)
		cmds = append(cmds, c)
	}
	return a, tea.Batch(cmds...)
}

// key is the keyboard of the whole program. One meaning per key, on every page:
//
//	Esc          one level up: closes what is open, then goes from a page to the dashboard
//	Tab, S-Tab   next and previous panel of the page, never another section
//	← →          the panel to the left or right, where the page does not need them itself
//	[ ]          previous and next section
//	!            the next section that has something to look at
//	:            go to a section by name   ?  the keys of this page   q  quit
func (a *App) key(m tea.KeyMsg) tea.Cmd {
	k := m.String()
	if k == "ctrl+c" {
		return tea.Quit
	}
	if a.help {
		a.help = false // any key closes the list of keys
		return nil
	}
	if a.pal != nil {
		return a.palKey(m)
	}
	if a.menu != nil { // the list of actions has every key until it closes
		done, run := a.menu.handle(k)
		if done {
			a.menu = nil
			if run != "" {
				return a.forward(press(run))
			}
		}
		return nil
	}
	t := a.cur()
	if !t.Capturing() {
		if ac, ok := t.(actioner); ok && k == actionKey(t) {
			if a.menu = ac.Actions(); a.menu == nil {
				return status("Nothing to choose from here")
			}
			return nil
		}
		switch k {
		case "q":
			return tea.Quit
		case ":":
			a.pal = newPalette(a.secs)
			return textinput.Blink
		case "?":
			a.help = true
			return nil
		case "]":
			return a.switchTo(a.active + 1)
		case "[":
			return a.switchTo(a.active - 1)
		case "!":
			return a.nextAlert()
		case "esc":
			if a.active != 0 {
				return a.home()
			}
			return nil
		}
		if a.active != 0 {
			n := panelsOf(t)
			switch k {
			case "tab", "shift+tab":
				if n > 1 {
					return a.forward(m)
				}
				return nil
			case "left", "right":
				if n > 1 && !usesLeft(t) {
					idx := panelIndex(t)
					if k == "left" {
						if idx == 0 {
							return nil
						}
						return a.forward(tea.KeyMsg{Type: tea.KeyShiftTab})
					}
					if idx == n-1 {
						return nil
					}
					return a.forward(tea.KeyMsg{Type: tea.KeyTab})
				}
			}
		}
	}
	return a.forward(m)
}

// home goes back to the dashboard, with the tile of the section that was left selected.
func (a *App) home() tea.Cmd {
	from := a.secs[a.active].name
	c := a.switchTo(0)
	if d, ok := a.secs[0].t.(*dashboard); ok {
		d.selectSection(from)
	}
	return c
}

// attention are the sections whose state says that something needs looking at, and that the top
// line and "!" point to.
var attention = map[string]bool{"security": true, "selinux": true, "logs": true, "backup": true, "updates": true, "hardware": true, "firewall": true}

// alert is the word for a section that needs looking at ("Logs 2 fatal"), in the colour of its
// badge; ok is false when everything is fine.
func (a *App) alert(i int) (string, lipgloss.Style, bool) {
	s := a.secs[i]
	if !attention[s.name] {
		return "", styMuted, false
	}
	b, ok := s.t.(badger)
	if !ok {
		return "", styMuted, false
	}
	text, st := b.Badge()
	if text == "" {
		return "", styMuted, false
	}
	if fg := st.GetForeground(); fg != styBad.GetForeground() && fg != styWarn.GetForeground() {
		return "", styMuted, false
	}
	return s.t.Title() + " " + text, st, true
}

// nextAlert goes to the next section after the current one that has something to look at, round the
// list; a status line says so when there is none.
func (a *App) nextAlert() tea.Cmd {
	for n := 1; n < len(a.secs); n++ {
		i := (a.active + n) % len(a.secs)
		if _, _, ok := a.alert(i); ok {
			return a.switchTo(i)
		}
	}
	return status("Nothing needs looking at")
}

// panelsOf is the number of panels a page moves between with Tab (1 when it has no such thing).
func panelsOf(t tab) int {
	if p, ok := t.(interface{ Panels() int }); ok {
		return p.Panels()
	}
	return 1
}

// panelIndex is the panel that has the focus, -1 when the page does not say.
func panelIndex(t tab) int {
	if p, ok := t.(interface{ PanelIndex() int }); ok {
		return p.PanelIndex()
	}
	return -1
}

// mouse: the wheel scrolls the page's list.
func (a *App) mouse(m tea.MouseMsg) tea.Cmd {
	if a.pal != nil || a.help || a.menu != nil {
		return nil
	}
	switch {
	case m.Button == tea.MouseButtonWheelUp:
		return a.forward(tea.KeyMsg{Type: tea.KeyUp})
	case m.Button == tea.MouseButtonWheelDown:
		return a.forward(tea.KeyMsg{Type: tea.KeyDown})
	}
	return nil
}

// selfPaneled sections draw their own panels; the others get one panel with their name as the
// title.
type selfPaneled interface{ SelfPaneled() bool }

// badger sections show one word of state: in the palette and, for the ones that need looking at, on
// the top line.
type badger interface {
	Badge() (string, lipgloss.Style)
}

func (a *App) View() string {
	if a.w == 0 {
		return ""
	}
	if a.w < minW || a.h < minH {
		return "quarkos-control needs a window of at least 40 x 12"
	}
	bodyH := a.h - 2
	body := a.bodyPanel(a.w, bodyH)
	if a.help {
		body = a.helpOverlay(body, a.w, bodyH)
	}
	if a.menu != nil {
		box, bw, bh := a.menu.view(a.w)
		body = placeBox(body, box, bw, bh, a.w, bodyH)
	}
	if a.pal != nil {
		body = a.pal.overlay(body, a.w, bodyH)
	}
	return a.topLine() + "\n" + body + "\n" + a.footer()
}

// topLine is the one line above the page, laid out as the title of a quarkos command. Left: the
// name of the program in the accent, then where you are (on the dashboard the machine, the person
// and the uptime; on a page the way here). Right: on a page what needs looking at in the other
// sections, and that the numbers are live.
func (a *App) topLine() string {
	name := styAccent.Bold(true).Render("quarkos-control") + "  "
	right := styMuted.Render("live")
	var left string
	if a.active == 0 {
		h := a.host
		left = styBold.Render("Dashboard") + "  " + styMuted.Render(strings.Join([]string{h.Name, h.User, "up " + humanUptime(h.Uptime)}, "  "))
	} else {
		t := a.cur()
		left = styMuted.Render("Dashboard › ") + styBold.Render(t.Title())
		if c, ok := t.(interface{ Crumb() string }); ok {
			if s := c.Crumb(); s != "" {
				left += styMuted.Render(" › " + s)
			}
		}
		var al []string
		for i := range a.secs {
			if i == a.active {
				continue // the page you are on does not repeat its own count
			}
			if txt, st, ok := a.alert(i); ok {
				al = append(al, st.Render(txt))
			}
		}
		if len(al) > 0 {
			right = styWarn.Render(glyphWarn) + " " + strings.Join(al, "  ") + "   " + right
		}
	}
	// a narrow window keeps the place; the state gives way
	right = trunc(right, max(a.w-lipgloss.Width(name+left)-2, 4))
	left = trunc(name+left, a.w-lipgloss.Width(right)-2)
	return left + strings.Repeat(" ", max(1, a.w-lipgloss.Width(left)-lipgloss.Width(right))) + right
}

// usesLeft is true for a section that needs the Left key itself (a value that goes down, a column
// to the left): ← and → do not move between its panels.
func usesLeft(t tab) bool {
	l, ok := t.(interface{ UsesLeft() bool })
	return ok && l.UsesLeft()
}

func (a *App) bodyPanel(w, h int) string {
	t := a.cur()
	if sp, ok := t.(selfPaneled); ok && sp.SelfPaneled() {
		ls := strings.Split(t.View(w, h), "\n")
		for len(ls) < h {
			ls = append(ls, "")
		}
		for i := range ls {
			ls[i] = fit(ls[i], w)
		}
		return strings.Join(ls[:h], "\n")
	}
	return panel(t.Title(), "", t.View(w-4, h-2), w, h, true)
}

// footer has two zones. Left: the keys of this page, most used first; when the window is too narrow
// the last ones go and "? more" takes their place, so the line is never cut in the middle of a
// word. Right, the same on every page: how to leave, the key list, go to, quit.
func (a *App) footer() string {
	if a.statusTxt != "" {
		if a.statusErr {
			return trunc(styBad.Render(glyphBad)+" "+a.statusTxt, a.w)
		}
		return trunc(styGood.Render(glyphOK)+" "+a.statusTxt, a.w)
	}
	t := a.cur()
	if a.menu != nil {
		return trunc(hint{"↑↓", "select"}.render()+styMuted.Render("  ·  ")+hint{"enter", "run"}.render()+styMuted.Render("  ·  ")+hint{"esc", "close"}.render(), a.w)
	}
	hints := parseHints(t.Help())
	join := func(hs []hint) string {
		var out []string
		for _, h := range hs {
			out = append(out, h.render())
		}
		return strings.Join(out, styMuted.Render("  ·  "))
	}
	if t.Capturing() { // a dialog or a text box has every key; its own line says how to leave it
		return trunc(join(hints), a.w)
	}
	zone := []hint{{":", "go to"}, {"?", "keys"}, {"q", "quit"}}
	if a.active != 0 {
		zone = append([]hint{{"esc", "dashboard"}}, zone...)
	}
	right := join(zone)
	left := join(hints)
	if lipgloss.Width(left)+3+lipgloss.Width(right) > a.w {
		n := len(hints)
		for n > 0 {
			n--
			cut := append(append([]hint{}, hints[:n]...), hint{"?", "more"})
			left = join(cut)
			if lipgloss.Width(left)+3+lipgloss.Width(right) <= a.w {
				break
			}
		}
		if n == 0 && lipgloss.Width(left)+3+lipgloss.Width(right) > a.w {
			return trunc(right, a.w)
		}
	}
	return left + strings.Repeat(" ", max(1, a.w-lipgloss.Width(left)-lipgloss.Width(right))) + right
}

// helpOverlay is the "?" list: the keys of this page, and the ones that mean the same everywhere.
func (a *App) helpOverlay(body string, w, h int) string {
	t := a.cur()
	var page, every []string
	for _, x := range parseHints(t.Help()) {
		page = append(page, styBold.Render(pad(x.key, 7))+styMuted.Render(x.text))
	}
	for _, e := range [][2]string{{"← →", "panel left or right"}, {"tab", "next panel"}, {"esc", "up one level, then the dashboard"}, {"m", "actions of the selected row"}, {"[  ]", "previous or next section"}, {":", "go to a section by name"}, {"!", "next section to look at"}, {"?", "this list"}, {"q", "quit"}} {
		every = append(every, styBold.Render(pad(e[0], 7))+styMuted.Render(e[1]))
	}
	cols := joinH(4, styAccent.Bold(true).Render("This page")+"\n"+strings.Join(page, "\n"), styAccent.Bold(true).Render("Everywhere")+"\n"+strings.Join(every, "\n"))
	rows := strings.Split(cols, "\n")
	rows = append(rows, "", styMuted.Render("Any key closes this list."))
	bw := min(w-4, 96)
	bh := min(len(rows)+2, h)
	return placeBox(body, panel("Keys: "+t.Title(), "", strings.Join(rows, "\n"), bw, bh, true), bw, bh, w, h)
}

// placeBox draws box over the body, a third of the way down and centred.
func placeBox(body, box string, bw, bh, w, h int) string {
	lines := strings.Split(body, "\n")
	bl := strings.Split(box, "\n")
	x := (w - bw) / 2
	y := max(0, (h-bh)/3)
	for i, l := range bl {
		if y+i >= len(lines) {
			break
		}
		base := lines[y+i]
		lines[y+i] = ansiCut(base, 0, x) + l + ansiCut(base, x+bw, w)
	}
	return strings.Join(lines, "\n")
}

// palette is the ":" box: type a few letters of a section, enter goes there. Every section is in it
// with its word of state, so what the list of sections used to show (2 fatal, 6 denials) is still
// readable in one place.
type palette struct {
	in   textinput.Model
	secs []section
	sel  int
}

func newPalette(secs []section) *palette {
	in := textinput.New()
	in.Prompt = ": "
	in.Focus()
	return &palette{in: in, secs: secs}
}

// matches lists the indexes of the sections that match what was typed, in section order.
func (p *palette) matches() []int {
	q := strings.ToLower(strings.TrimSpace(p.in.Value()))
	var out []int
	for i, s := range p.secs {
		hit := q == "" || strings.Contains(s.name, q) || strings.Contains(strings.ToLower(s.t.Title()), q)
		for _, al := range s.aliases {
			if strings.Contains(al, q) {
				hit = true
			}
		}
		if hit {
			out = append(out, i)
		}
	}
	return out
}

func (a *App) palKey(m tea.KeyMsg) tea.Cmd {
	p := a.pal
	ms := p.matches()
	switch m.String() {
	case "esc":
		a.pal = nil
		return nil
	case "enter":
		a.pal = nil
		if len(ms) > 0 {
			return a.switchTo(ms[min(p.sel, len(ms)-1)])
		}
		return nil
	case "up", "shift+tab":
		if p.sel > 0 {
			p.sel--
		}
		return nil
	case "down", "tab":
		if p.sel < len(ms)-1 {
			p.sel++
		}
		return nil
	}
	var c tea.Cmd
	p.in, c = p.in.Update(m)
	p.sel = 0
	return c
}

// overlay draws the palette in the middle of the body: the sections in their groups, each with its
// word of state, and the group names only while nothing is typed.
func (p *palette) overlay(body string, w, h int) string {
	ms := p.matches()
	bw := min(56, w-4)
	inner := bw - 4
	typed := strings.TrimSpace(p.in.Value()) != ""
	var list []string
	selRow := 0
	lastGroup := ""
	for n, i := range ms {
		s := p.secs[i]
		if !typed && s.group != lastGroup && s.group != "" {
			list = append(list, styMuted.Render(strings.ToUpper(s.group)))
		}
		lastGroup = s.group
		badge, bst := "", styMuted
		if b, ok := s.t.(badger); ok {
			badge, bst = b.Badge()
		}
		indent := ""
		if !typed && s.group != "" {
			indent = "  "
		}
		name := indent + s.t.Title()
		badge = trunc(badge, max(0, inner-lipgloss.Width(name)-4))
		gap := max(1, inner-1-lipgloss.Width(name)-lipgloss.Width(badge))
		if n == p.sel {
			selRow = len(list)
			list = append(list, styAccent.Bold(true).Render("▌")+styBold.Render(name)+strings.Repeat(" ", gap)+bst.Render(badge))
		} else {
			list = append(list, " "+name+strings.Repeat(" ", gap)+bst.Render(badge))
		}
	}
	rows := []string{p.in.View(), ""}
	if len(ms) == 0 {
		rows = append(rows, styMuted.Render("No section matches. Try wifi, sound, power."))
	}
	vis := max(h-8, 3)
	start := 0
	if len(list) > vis {
		start = min(max(selRow-vis/2, 0), len(list)-vis)
		list = list[start : start+vis]
	}
	rows = append(rows, list...)
	rows = append(rows, "", styMuted.Render(itoaN(len(ms))+" of "+itoaN(len(p.secs))+"   ↑↓ choose   enter go   esc close"))
	bh := min(len(rows)+2, h)
	return placeBox(body, panel("go to", "", strings.Join(rows, "\n"), bw, bh, true), bw, bh, w, h)
}
