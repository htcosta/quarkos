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

type btMode int

const (
	btList btMode = iota
	btPairing
	btConfirmForget
)

type (
	btListMsg struct {
		devs []backend.Device
		st   backend.BtStatus
		err  error
	}
	btDoneMsg struct {
		text string
		err  error
	}
	btScanDoneMsg struct{ err error }
	btTickMsg     struct{ gen int }
	btPairMsg     struct {
		ev backend.PairEvent
	}
)

type btTab struct {
	devs     []backend.Device
	st       backend.BtStatus
	cur      listCursor
	mode     btMode
	scanning bool
	busy     string
	err      string
	gen      int
	focused  bool
	w, h     int

	// pairing dialog
	pair       *backend.PairSession
	pairDev    backend.Device
	pairText   string
	pairAsk    string // "", "confirm", "pin"
	pairEnded  bool
	pairOK     bool
	pairPaired bool
	input      textinput.Model
}

func newBluetooth() *btTab {
	in := textinput.New()
	in.Prompt = "> "
	return &btTab{input: in}
}

func (t *btTab) Title() string   { return "Bluetooth" }
func (t *btTab) Capturing() bool { return t.mode != btList }
func (t *btTab) Init() tea.Cmd   { return t.load() }

func (t *btTab) load() tea.Cmd {
	return func() tea.Msg {
		st := backend.BtStatusNow()
		if !st.Present || !st.Powered {
			return btListMsg{st: st}
		}
		devs, err := backend.ListDevices()
		return btListMsg{devs: devs, st: st, err: err}
	}
}

func (t *btTab) tick() tea.Cmd {
	gen := t.gen
	d := 5 * time.Second
	if t.scanning {
		d = 2 * time.Second
	}
	return tea.Tick(d, func(time.Time) tea.Msg { return btTickMsg{gen} })
}

func (t *btTab) selected() (backend.Device, bool) {
	if t.cur.pos < 0 || t.cur.pos >= len(t.devs) {
		return backend.Device{}, false
	}
	return t.devs[t.cur.pos], true
}

func waitPair(ps *backend.PairSession) tea.Cmd {
	return func() tea.Msg { return btPairMsg{<-ps.Events} }
}

func (t *btTab) Update(msg tea.Msg) (tab, tea.Cmd) {
	switch m := msg.(type) {
	case focusMsg:
		t.focused, t.gen = true, m.gen
		return t, tea.Batch(t.load(), t.tick())
	case blurMsg:
		t.focused = false
		return t, nil
	case btTickMsg:
		if t.focused && m.gen == t.gen {
			cmds := []tea.Cmd{t.tick()}
			if t.busy == "" {
				cmds = append(cmds, t.load())
			}
			return t, tea.Batch(cmds...)
		}
	case btListMsg:
		var keep string
		if d, ok := t.selected(); ok {
			keep = d.MAC
		}
		t.st = m.st
		if m.err != nil {
			t.err = m.err.Error()
		} else {
			t.err = ""
			t.devs = m.devs
		}
		for i, d := range t.devs {
			if d.MAC == keep {
				t.cur.pos = i
			}
		}
		return t, nil
	case btScanDoneMsg:
		t.scanning = false
		cmds := []tea.Cmd{t.load()}
		if m.err != nil {
			cmds = append(cmds, fail(m.err))
		} else {
			cmds = append(cmds, status("Scan finished"))
		}
		return t, tea.Batch(cmds...)
	case btDoneMsg:
		t.busy = ""
		cmds := []tea.Cmd{t.load()}
		if m.err != nil {
			cmds = append(cmds, fail(m.err))
		} else {
			cmds = append(cmds, status(m.text))
		}
		return t, tea.Batch(cmds...)
	case btPairMsg:
		return t.pairEvent(m.ev)
	case tea.KeyMsg:
		return t.key(m)
	}
	return t, nil
}

func (t *btTab) pairEvent(ev backend.PairEvent) (tab, tea.Cmd) {
	if t.pair == nil {
		return t, nil
	}
	switch ev.Kind {
	case "confirm", "pin":
		t.pairAsk, t.pairText = ev.Kind, ev.Text
		if ev.Kind == "pin" {
			t.input.SetValue("")
			t.input.EchoMode = textinput.EchoNormal
			t.input.Placeholder = "code"
			t.input.Focus()
		}
	case "display":
		t.pairAsk, t.pairText = "", ev.Text
	case "paired":
		t.pairAsk, t.pairText, t.pairPaired = "", "Paired, connecting...", true
	case "done":
		t.pairEnded, t.pairOK, t.pairAsk, t.pairText = true, true, "", "Paired and connected. It will reconnect by itself from now on."
		t.pair = nil
		return t, t.load()
	case "fail":
		t.pairEnded, t.pairOK, t.pairAsk = true, false, ""
		t.pairText = ev.Text
		if t.pairPaired {
			t.pairText = "Paired, but not connected: " + ev.Text
		}
		t.pair = nil
		return t, t.load()
	}
	return t, waitPair(t.pair)
}

func (t *btTab) key(m tea.KeyMsg) (tab, tea.Cmd) {
	k := m.String()
	switch t.mode {
	case btPairing:
		if t.pairEnded {
			if k == "enter" || k == "esc" {
				t.mode = btList
			}
			return t, nil
		}
		switch t.pairAsk {
		case "confirm":
			switch k {
			case "y":
				t.pair.Reply("yes")
				t.pairAsk, t.pairText = "", "Waiting for the device..."
			case "n", "esc":
				t.pair.Reply("no")
				t.pairAsk, t.pairText = "", "Refused"
			}
			return t, nil
		case "pin":
			switch k {
			case "enter":
				t.pair.Reply(t.input.Value())
				t.pairAsk, t.pairText = "", "Waiting for the device..."
			case "esc":
				t.pair.Close()
				t.pair, t.mode = nil, btList
			default:
				var c tea.Cmd
				t.input, c = t.input.Update(m)
				return t, c
			}
			return t, nil
		}
		if k == "esc" {
			t.pair.Close()
			t.pair, t.mode = nil, btList
		}
		return t, nil
	case btConfirmForget:
		if k == "y" {
			t.mode = btList
			d := t.pairDev
			return t, func() tea.Msg { return btDoneMsg{text: "Removed " + d.Name, err: backend.ForgetDevice(d.MAC)} }
		}
		t.mode = btList
		return t, nil
	}

	vis := t.h - 3
	switch {
	case isUp(k):
		t.cur.move(-1, len(t.devs), vis)
	case isDown(k):
		t.cur.move(1, len(t.devs), vis)
	case k == "s":
		if t.scanning || !t.st.Powered {
			return t, nil
		}
		t.scanning = true
		return t, tea.Batch(func() tea.Msg { return btScanDoneMsg{backend.ScanBluetooth(15)} }, status("Scanning for 15 seconds..."))
	case k == "p":
		on := !t.st.Powered
		return t, func() tea.Msg {
			err := backend.SetBtPower(on)
			return btDoneMsg{text: map[bool]string{true: "Bluetooth on", false: "Bluetooth off"}[on], err: err}
		}
	case k == "f":
		if d, ok := t.selected(); ok && d.Paired {
			t.pairDev, t.mode = d, btConfirmForget
		}
	case k == "enter":
		d, ok := t.selected()
		if !ok || t.busy != "" {
			return t, nil
		}
		switch {
		case d.Connected:
			t.busy = "Disconnecting " + d.Name + "..."
			return t, func() tea.Msg { return btDoneMsg{text: "Disconnected " + d.Name, err: backend.DisconnectDevice(d.MAC)} }
		case d.Paired:
			t.busy = "Connecting to " + d.Name + "..."
			return t, func() tea.Msg { return btDoneMsg{text: "Connected to " + d.Name, err: backend.ConnectDevice(d.MAC)} }
		}
		ps, err := backend.StartPair(d.MAC)
		if err != nil {
			return t, fail(err)
		}
		t.pair, t.pairDev, t.mode = ps, d, btPairing
		t.pairText, t.pairAsk, t.pairEnded, t.pairOK, t.pairPaired = "Pairing...", "", false, false, false
		return t, waitPair(ps)
	}
	return t, nil
}

func (t *btTab) Help() string {
	switch t.mode {
	case btPairing:
		switch {
		case t.pairEnded:
			return "enter close"
		case t.pairAsk == "confirm":
			return "y yes, the codes match  ·  n no"
		case t.pairAsk == "pin":
			return "enter send  ·  esc cancel"
		}
		return "esc cancel"
	case btConfirmForget:
		return "y remove  ·  any other key cancels"
	}
	return "↑↓ select  ·  enter connect / disconnect / pair  ·  s scan  ·  f forget  ·  p power on/off"
}

func (t *btTab) SelfPaneled() bool { return true }

func (t *btTab) dialog(title string, body []string, w, h int) string {
	bw := min(w, 66)
	return lipgloss.Place(w, h, lipgloss.Center, lipgloss.Center, panel(title, "", strings.Join(body, "\n"), bw, len(body)+2, true))
}

func (t *btTab) View(w, h int) string {
	t.w, t.h = w, h
	note := styMuted.Render("off")
	if t.st.Powered {
		note = styGood.Render("on")
	}
	if t.scanning {
		note += styWarn.Render("  scanning...")
	}
	if t.busy != "" {
		note = styWarn.Render(t.busy)
	}
	switch {
	case !t.st.Present:
		return panel("Bluetooth", "", styWarn.Render("No Bluetooth adapter found."), w, 4, true)
	case !t.st.Powered:
		return panel("Bluetooth", note, "Bluetooth is switched off. Press "+styBold.Render("p")+" to turn it on.", w, 4, true)
	}
	switch t.mode {
	case btPairing:
		body := []string{t.pairText}
		switch {
		case t.pairAsk == "pin":
			body = append(body, "", t.input.View())
		case t.pairAsk == "confirm":
			body = append(body, "", question(styBold.Render("y")+" yes   "+styBold.Render("n")+" no"))
		case t.pairEnded && t.pairOK:
			body[0] = styGood.Render(t.pairText)
		case t.pairEnded:
			body[0] = styBad.Render(t.pairText)
		}
		return t.dialog("Pairing with "+t.pairDev.Name, body, w, h)
	case btConfirmForget:
		return t.dialog("Remove "+t.pairDev.Name+"?", []string{"It is unpaired and has to be paired again to be used."}, w, h)
	}
	paired, near, connected := 0, 0, 0
	for _, d := range t.devs {
		if d.Paired {
			paired++
		} else {
			near++
		}
		if d.Connected {
			connected++
		}
	}
	adapter := panel("Adapter", note, styGood.Render(glyphOK)+" "+styBold.Render("Powered on")+"   "+kv("paired", fmt.Sprint(paired))+"   "+kv("connected", fmt.Sprint(connected))+"   "+
		kv("scan", map[bool]string{true: styWarn.Render("running"), false: styMuted.Render("press s")}[t.scanning]), w, 3, false)
	if t.err != "" {
		return adapter + "\n" + panel("Bluetooth", "", styBad.Render(glyphBad+" "+clip(t.err, w-6)), w, 4, true)
	}
	if len(t.devs) == 0 {
		return adapter + "\n" + panel("Devices", "", styMuted.Render("No devices yet. Put the device in pairing mode and press s to scan."), w, 4, true)
	}
	rest := h - 3
	pairedH := min(max(paired+2, 4), max(rest-5, 4))
	nearH := rest - pairedH
	var pOut, nOut []string
	var curInPaired bool
	inner := w - 4
	for i, d := range t.devs {
		dot := "  "
		state := styMuted.Render("new")
		switch {
		case d.Connected:
			dot, state = styGood.Render(glyphOK+" "), styGood.Render("connected")
		case d.Paired:
			state = styMuted.Render("paired")
		}
		sel := i == t.cur.pos
		name := pad(d.Name, max(12, inner-40))
		if sel {
			name = styBold.Render(name)
		}
		trust := ""
		if d.Paired && d.Trusted {
			trust = styGood.Render(" trusted")
		}
		line := marker(sel) + dot + name + "  " + pad(state, 10) + styMuted.Render(d.MAC) + trust
		if d.Paired {
			pOut = append(pOut, line)
			if sel {
				curInPaired = true
			}
		} else {
			nOut = append(nOut, line)
		}
	}
	if len(pOut) == 0 {
		pOut = []string{styMuted.Render("Nothing paired yet.")}
	}
	if len(nOut) == 0 {
		nOut = []string{styMuted.Render("Nothing else in range. Press s to scan.")}
	}
	clipRows := func(rows []string, n int) []string {
		if len(rows) > n-2 {
			rows = rows[:max(n-2, 1)]
		}
		return rows
	}
	return adapter + "\n" + panel("Paired devices", fmt.Sprint(paired), strings.Join(clipRows(pOut, pairedH), "\n"), w, pairedH, curInPaired) + "\n" +
		panel("Nearby", fmt.Sprint(near), strings.Join(clipRows(nOut, nearH), "\n"), w, nearH, !curInPaired)
}
