package ui

import (
	"fmt"
	"strings"
	"time"

	"github.com/charmbracelet/bubbles/textinput"
	tea "github.com/charmbracelet/bubbletea"
	"github.com/charmbracelet/lipgloss"

	"quarkos/control/internal/backend"
)

type wifiMode int

const (
	wifiList wifiMode = iota
	wifiPassword
	wifiHiddenName
	wifiConfirmForget
)

type (
	wifiListMsg struct {
		nets   []backend.Network
		st     backend.WifiStatus
		active backend.ActiveWifi
		have   bool
		saved  []backend.SavedWifi
		err    error
	}
	wifiDoneMsg struct {
		text string
		err  error
	}
	wifiTickMsg struct{ gen int }
)

type wifiTab struct {
	nets    []backend.Network
	st      backend.WifiStatus
	cur     listCursor
	mode    wifiMode
	input   textinput.Model
	pending backend.Network
	hidden  bool
	busy    string
	scan    bool
	err     string
	gen     int
	focused bool
	w, h    int

	active  backend.ActiveWifi
	have    bool // active is valid: connected to a network
	saved   []backend.SavedWifi
	sigHist []float64
	focus   int // 0 the list of networks, 1 the saved networks
	savedAt listCursor
	vis     int // rows the list can show, set by View
}

func newWifi() *wifiTab {
	in := textinput.New()
	in.Prompt = "> "
	return &wifiTab{input: in}
}

func (t *wifiTab) Title() string     { return "Wi-Fi" }
func (t *wifiTab) Capturing() bool   { return t.mode != wifiList }
func (t *wifiTab) SelfPaneled() bool { return true }
func (t *wifiTab) Panels() int       { return 2 }
func (t *wifiTab) PanelIndex() int   { return t.focus }
func (t *wifiTab) Crumb() string {
	if t.focus == 1 {
		return "Saved networks"
	}
	return "Networks"
}
func (t *wifiTab) Init() tea.Cmd { return tea.Batch(t.load(false), t.load(true)) }

func (t *wifiTab) load(rescan bool) tea.Cmd {
	return func() tea.Msg {
		st := backend.WifiStatusNow()
		saved := backend.ListSavedWifi()
		if !st.Present || !st.Radio {
			return wifiListMsg{st: st, saved: saved}
		}
		nets, err := backend.ScanWifi(rescan)
		m := wifiListMsg{nets: nets, st: st, saved: saved, err: err}
		if st.State == "connected" {
			m.active, m.have = backend.ReadActiveWifi(st.Device)
		}
		return m
	}
}

func (t *wifiTab) tick() tea.Cmd {
	gen := t.gen
	return tea.Tick(20*time.Second, func(time.Time) tea.Msg { return wifiTickMsg{gen} })
}

func (t *wifiTab) selected() (backend.Network, bool) {
	if t.cur.pos < 0 || t.cur.pos >= len(t.nets) {
		return backend.Network{}, false
	}
	return t.nets[t.cur.pos], true
}

func (t *wifiTab) Update(msg tea.Msg) (tab, tea.Cmd) {
	switch m := msg.(type) {
	case focusMsg:
		t.focused, t.gen = true, m.gen
		return t, tea.Batch(t.load(false), t.tick())
	case blurMsg:
		t.focused = false
		return t, nil
	case wifiTickMsg:
		if t.focused && m.gen == t.gen {
			cmds := []tea.Cmd{t.tick()}
			if t.mode == wifiList && t.busy == "" {
				cmds = append(cmds, t.load(false))
			}
			return t, tea.Batch(cmds...)
		}
	case wifiListMsg:
		var keep string
		if n, ok := t.selected(); ok {
			keep = n.SSID
		}
		t.st, t.scan = m.st, false
		t.active, t.have, t.saved = m.active, m.have, m.saved
		if m.have {
			t.sigHist = push(t.sigHist, float64(m.active.Signal))
		} else {
			t.sigHist = nil
		}
		t.savedAt.clamp(len(t.saved), 10)
		if m.err != nil {
			t.err = m.err.Error()
		} else {
			t.err = ""
			t.nets = m.nets
		}
		for i, n := range t.nets {
			if n.SSID == keep {
				t.cur.pos = i
			}
		}
		return t, nil
	case wifiDoneMsg:
		t.busy = ""
		cmds := []tea.Cmd{t.load(false)}
		if m.err != nil {
			cmds = append(cmds, fail(m.err))
		} else {
			cmds = append(cmds, status(m.text))
		}
		return t, tea.Batch(cmds...)
	case tea.KeyMsg:
		return t.key(m)
	}
	return t, nil
}

func (t *wifiTab) connect(n backend.Network, password string, hidden bool) tea.Cmd {
	t.busy = "Connecting to " + n.SSID + "..."
	return func() tea.Msg {
		err := backend.ConnectWifi(n, password, hidden)
		return wifiDoneMsg{text: "Connected to " + n.SSID, err: err}
	}
}

func (t *wifiTab) key(m tea.KeyMsg) (tab, tea.Cmd) {
	k := m.String()
	switch t.mode {
	case wifiPassword, wifiHiddenName:
		switch k {
		case "esc":
			t.mode = wifiList
			return t, nil
		case "enter":
			v := t.input.Value()
			if t.mode == wifiHiddenName {
				if v == "" {
					return t, nil
				}
				t.pending = backend.Network{SSID: v, Security: "WPA2"}
				t.hidden = true
				t.input.SetValue("")
				t.input.EchoMode = textinput.EchoPassword
				t.input.Placeholder = "password (empty for an open network)"
				t.mode = wifiPassword
				return t, nil
			}
			t.mode = wifiList
			n := t.pending
			if v == "" && t.hidden {
				n.Security = ""
			}
			return t, t.connect(n, v, t.hidden)
		}
		var c tea.Cmd
		t.input, c = t.input.Update(m)
		return t, c
	case wifiConfirmForget:
		if k == "y" {
			t.mode = wifiList
			n := t.pending
			return t, func() tea.Msg { return wifiDoneMsg{text: "Forgot " + n.SSID, err: backend.ForgetWifi(n.SSID)} }
		}
		t.mode = wifiList
		return t, nil
	}

	vis := max(t.vis, 1)
	switch {
	case k == "tab" || k == "shift+tab":
		t.focus = 1 - t.focus
		return t, nil
	case t.focus == 1:
		return t.savedKey(k)
	case isUp(k):
		t.cur.move(-1, len(t.nets), vis)
	case isDown(k):
		t.cur.move(1, len(t.nets), vis)
	case k == "r":
		t.scan = true
		return t, t.load(true)
	case k == "p":
		on := !t.st.Radio
		return t, func() tea.Msg {
			err := backend.SetWifiRadio(on)
			if err == nil && on {
				time.Sleep(2 * time.Second)
			}
			return wifiDoneMsg{text: map[bool]string{true: "Wi-Fi on", false: "Wi-Fi off"}[on], err: err}
		}
	case k == "d":
		dev := t.st.Device
		return t, func() tea.Msg { return wifiDoneMsg{text: "Disconnected", err: backend.DisconnectWifi(dev)} }
	case k == "f":
		if n, ok := t.selected(); ok && n.Saved {
			t.pending, t.mode = n, wifiConfirmForget
		}
	case k == "h":
		t.hidden = false
		t.input.SetValue("")
		t.input.EchoMode = textinput.EchoNormal
		t.input.Placeholder = "network name"
		t.input.Focus()
		t.mode = wifiHiddenName
	case k == "enter":
		n, ok := t.selected()
		if !ok || t.busy != "" {
			return t, nil
		}
		switch {
		case n.InUse:
			return t, status("Already connected to " + n.SSID)
		case n.Enterprise():
			return t, fail(fmt.Errorf("%s uses 802.1X; create its profile with nmcli", n.SSID))
		case n.Saved || n.Open():
			return t, t.connect(n, "", false)
		}
		t.pending, t.hidden = n, false
		t.input.SetValue("")
		t.input.EchoMode = textinput.EchoPassword
		t.input.Placeholder = "password"
		t.input.Focus()
		t.mode = wifiPassword
	}
	return t, nil
}

// savedKey handles the keys of the list of saved networks.
func (t *wifiTab) savedKey(k string) (tab, tea.Cmd) {
	if len(t.saved) == 0 {
		return t, nil
	}
	w := t.saved[min(t.savedAt.pos, len(t.saved)-1)]
	switch {
	case isUp(k):
		t.savedAt.move(-1, len(t.saved), 10)
	case isDown(k):
		t.savedAt.move(1, len(t.saved), 10)
	case k == "a":
		on := !w.Auto
		return t, func() tea.Msg {
			return wifiDoneMsg{text: fmt.Sprintf("%s: auto-connect %s", w.Name, map[bool]string{true: "on", false: "off"}[on]), err: backend.SetWifiAuto(w.Name, on)}
		}
	case k == "+" || k == "=" || k == "-":
		p := w.Priority + 1
		if k == "-" {
			p = w.Priority - 1
		}
		return t, func() tea.Msg {
			return wifiDoneMsg{text: fmt.Sprintf("%s: priority %d (higher wins when several saved networks are in range)", w.Name, p), err: backend.SetWifiPriority(w.Name, p)}
		}
	case k == "f":
		t.pending, t.mode = backend.Network{SSID: w.Name, Saved: true}, wifiConfirmForget
	case k == "enter":
		if t.busy == "" {
			return t, t.connect(backend.Network{SSID: w.Name, Saved: true}, "", false)
		}
	}
	return t, nil
}

// Actions lists what can be done with the selected row: the same keys the page has, with their
// names.
func (t *wifiTab) Actions() *actionMenu {
	if t.focus == 1 {
		if len(t.saved) == 0 {
			return nil
		}
		w := t.saved[min(t.savedAt.pos, len(t.saved)-1)]
		auto := "Auto-connect: turn on"
		if w.Auto {
			auto = "Auto-connect: turn off"
		}
		return newActionMenu(w.Name, actionItem{"enter", "Connect", false}, actionItem{"a", auto, false}, actionItem{"+", "Priority up", false},
			actionItem{"-", "Priority down", false}, actionItem{"f", "Forget this network…", true})
	}
	var items []actionItem
	title := "Wi-Fi"
	if n, ok := t.selected(); ok {
		title = n.SSID
		if n.InUse {
			items = append(items, actionItem{"d", "Disconnect", false})
		} else {
			items = append(items, actionItem{"enter", "Connect", false})
		}
		if n.Saved {
			items = append(items, actionItem{"f", "Forget this network…", true})
		}
	}
	items = append(items, actionItem{"h", "Connect to a hidden network…", false}, actionItem{"r", "Scan again", false}, actionItem{"p", "Turn the radio on or off", false})
	return newActionMenu(title, items...)
}

func (t *wifiTab) Help() string {
	if t.mode == wifiList && t.focus == 1 {
		return "↑↓ select  ·  enter connect  ·  m more  ·  a auto-connect  ·  + - priority  ·  f forget  ·  tab networks"
	}
	switch t.mode {
	case wifiPassword, wifiHiddenName:
		return "enter confirm  ·  esc cancel"
	case wifiConfirmForget:
		return "y forget this network  ·  any other key cancels"
	}
	return "↑↓ select  ·  enter connect  ·  m more  ·  r rescan  ·  p radio on/off  ·  tab saved networks  ·  d disconnect  ·  f forget  ·  h hidden network"
}

func (t *wifiTab) View(w, h int) string {
	t.w, t.h = w, h
	title, note := "Wi-Fi", styMuted.Render("off")
	if t.st.Radio {
		note = styGood.Render("on") + styMuted.Render("  "+t.st.Device+"  "+t.st.State)
	}
	if t.scan {
		note += styMuted.Render("  scanning...")
	}
	if t.busy != "" {
		note = styWarn.Render(t.busy)
	}
	switch {
	case !t.st.Present:
		return panel(title, "", styWarn.Render("No Wi-Fi adapter found."), w, 4, true)
	case !t.st.Radio:
		return panel(title, note, "Wi-Fi is switched off. Press "+styBold.Render("p")+" to turn it on.", w, 4, true)
	}
	switch t.mode {
	case wifiPassword:
		return t.dialog("Password for "+t.pending.SSID, t.input.View(), w, h)
	case wifiHiddenName:
		return t.dialog("Connect to a hidden network", t.input.View(), w, h)
	case wifiConfirmForget:
		return t.dialog("Forget "+t.pending.SSID+"?", "Its saved password is deleted; connecting again asks for it.\n"+styMuted.Render("y forget   any other key cancels"), w, h)
	}
	activeH := 7
	if h < 20 {
		activeH = 0
	}
	listH := h - activeH
	t.vis = max(listH-4, 1)
	var out []string
	if activeH > 0 {
		out = append(out, t.activePanel(w, activeH))
	}
	switch {
	case w >= 90:
		lw := (w - 1) * 58 / 100
		out = append(out, joinH(1, t.netsPanel(lw, listH), t.savedPanel(w-lw-1, listH)))
	case t.focus == 1:
		out = append(out, t.savedPanel(w, listH))
	default:
		out = append(out, t.netsPanel(w, listH))
	}
	return strings.Join(out, "\n")
}

func (t *wifiTab) dialog(title, body string, w, h int) string {
	bw := min(w, 64)
	lines := strings.Split(body, "\n")
	return lipgloss.Place(w, h, lipgloss.Center, lipgloss.Center, panel(title, "", body, bw, len(lines)+2, true))
}

func (t *wifiTab) activePanel(w, h int) string {
	a := t.active
	if !t.have {
		return panel("Active connection", "", styMuted.Render(glyphNote+" not connected"), w, h, false)
	}
	sec := a.Security
	if sec == "" {
		sec = "open"
	}
	left := []string{
		styGood.Render(glyphOK) + " " + styBold.Render(a.SSID),
		kv("address ", a.IP+"  "+styMuted.Render("via")+" "+a.Gateway),
		kv("security", sec),
		kv("band    ", fmt.Sprintf("%s  channel %d", a.Band(), a.Channel)),
		kv("speed   ", fmt.Sprintf("%d Mb/s", a.RateMbit)),
	}
	right := []string{
		kv("signal  ", meterStyled(float64(a.Signal), 10, styGood)+fmt.Sprintf(" %d%%", a.Signal)),
		kv("history ", spark(t.sigHist, 100, 20, lipgloss.NewStyle().Foreground(lipgloss.Color("4")))),
		kv("DNS     ", a.DNS),
		kv("profile ", a.Connection),
		kv("adapter ", a.Device),
	}
	half := (w - 4) / 2
	for i := range left {
		left[i] = fit(left[i], half)
	}
	return panel("Active connection", "", joinH(2, strings.Join(left, "\n"), strings.Join(right, "\n")), w, h, false)
}

func (t *wifiTab) netsPanel(w, h int) string {
	title, note := "Available networks", fmt.Sprintf("%d found", len(t.nets))
	if t.err != "" {
		return panel(title, "", styBad.Render(clip(t.err, w-4)), w, h, t.focus == 0)
	}
	if len(t.nets) == 0 {
		return panel(title, "", styMuted.Render("No networks found. Press r to scan again."), w, h, t.focus == 0)
	}
	vis := max(h-2, 1)
	start, end := t.cur.window(len(t.nets), vis)
	var out []string
	inner := w - 4
	for i := start; i < end; i++ {
		n := t.nets[i]
		dot := "  "
		switch {
		case n.InUse:
			dot = styGood.Render(glyphOK + " ")
		case n.Saved:
			dot = styGood.Render("✓ ")
		}
		sec := n.Security
		if sec == "" {
			sec = styWarn.Render("open")
		}
		sel := i == t.cur.pos && t.focus == 0
		name := pad(n.SSID, max(10, inner-30))
		if sel {
			name = styBold.Render(name)
		}
		out = append(out, marker(sel)+dot+styAccent.Render(backend.Bars(n.Signal))+"  "+name+"  "+fit(styMuted.Render(sec), 14))
	}
	return panel(title, note, strings.Join(out, "\n"), w, h, t.focus == 0)
}

func (t *wifiTab) savedPanel(w, h int) string {
	var out []string
	now := time.Now()
	for i, s := range t.saved {
		sel := i == t.savedAt.pos && t.focus == 1
		auto := styGood.Render("✓")
		if !s.Auto {
			auto = styBad.Render("✗")
		}
		name := pad(s.Name, max(8, w-4-26))
		if sel {
			name = styBold.Render(name)
		}
		out = append(out, marker(sel)+name+" "+auto+" "+styMuted.Render(pad("prio "+fmt.Sprint(s.Priority), 8))+" "+styMuted.Render(backend.Ago(s.LastUsed, now)))
	}
	if len(out) == 0 {
		out = []string{styMuted.Render("No saved networks.")}
	}
	out = append(out, "", styMuted.Render("✓ connects by itself. Higher priority wins"), styMuted.Render("when two saved networks are in range."))
	return panel("Saved networks", fmt.Sprint(len(t.saved)), strings.Join(out, "\n"), w, h, t.focus == 1)
}
