package ui

import (
	"fmt"
	"os/exec"
	"strings"
	"time"

	tea "github.com/charmbracelet/bubbletea"
	"github.com/charmbracelet/lipgloss"

	"quarkos/control/internal/backend"
)

type (
	vpnLoadMsg struct {
		clients []backend.VPNClient
		err     error
	}
	vpnTickMsg struct{ gen int }
	// vpnLoginMsg: the login command of a client came back to the interface
	vpnLoginMsg struct {
		name string
		err  error
	}
)

// vpnTab is the VPN section: the VPN clients that quarkos recipes installed (NetBird, Twingate,
// Tailscale), what each one is doing, and the keys to turn it on or off, log in and update. Every
// change goes through quarkos recipes as the administrator, in the popup the other sections use.
type vpnTab struct {
	clients []backend.VPNClient
	have    bool // the first answer has come
	err     string
	cur     listCursor
	focus   int // 0 the list, 1 the details (only a window narrower than vpnWide has both apart)
	flow    adminFlow
	after   string // what the status line says when the administrator command is done

	gen     int
	focused bool
	w       int
}

// glyphLockOpen marks a client that takes every name lookup: the encrypted DNS is not used then
// (the same open lock as in the bar, from the Nerd Font of the terminal)
const glyphLockOpen = "\U000F0340"

// vpnLock is that mark, after a space, or nothing.
func vpnLock(c backend.VPNClient) string {
	if c.Lookups != backend.LookupsAll {
		return ""
	}
	return " " + styWarn.Render(glyphLockOpen)
}

// vpnLookups says which names a connected client is asked for, wrapped under its label to width w.
func vpnLookups(c backend.VPNClient, w int) []string {
	var text string
	st := lipgloss.NewStyle()
	switch c.Lookups {
	case backend.LookupsAll:
		text, st = "every name, not your encrypted DNS", styWarn
	case backend.LookupsOwn:
		text = "only " + c.Label() + "'s own names"
	default:
		return nil
	}
	const label = "lookups "
	indent := len(label) + 1
	var out []string
	for i, line := range strings.Split(lipgloss.NewStyle().Width(max(w-indent, 12)).Render(text), "\n") {
		line = st.Render(strings.TrimRight(line, " "))
		if i == 0 {
			out = append(out, kv(label, line))
			continue
		}
		out = append(out, strings.Repeat(" ", indent)+line)
	}
	return out
}

// vpnWide is the width from which the list and the details are side by side.
const vpnWide = 90

func newVPN() *vpnTab { return &vpnTab{} }

func (t *vpnTab) Title() string     { return "VPN" }
func (t *vpnTab) Capturing() bool   { return t.flow.open }
func (t *vpnTab) SelfPaneled() bool { return true }

// Panels is 2 only when the window is too narrow for the list and the details together.
func (t *vpnTab) Panels() int {
	if t.w > 0 && t.w < vpnWide {
		return 2
	}
	return 1
}
func (t *vpnTab) PanelIndex() int { return t.focus }
func (t *vpnTab) Init() tea.Cmd   { return t.load() }

func (t *vpnTab) load() tea.Cmd {
	return func() tea.Msg {
		cs, err := backend.VPNClients()
		return vpnLoadMsg{cs, err}
	}
}

func (t *vpnTab) tick() tea.Cmd {
	gen := t.gen
	return tea.Tick(5*time.Second, func(time.Time) tea.Msg { return vpnTickMsg{gen} })
}

func (t *vpnTab) selected() (backend.VPNClient, bool) {
	if t.cur.pos < 0 || t.cur.pos >= len(t.clients) {
		return backend.VPNClient{}, false
	}
	return t.clients[t.cur.pos], true
}

func (t *vpnTab) Update(msg tea.Msg) (tab, tea.Cmd) {
	switch m := msg.(type) {
	case focusMsg:
		t.focused, t.gen = true, m.gen
		return t, tea.Batch(t.load(), t.tick())
	case blurMsg:
		t.focused = false
	case vpnTickMsg:
		if t.focused && m.gen == t.gen {
			cmds := []tea.Cmd{t.tick()}
			if !t.flow.open {
				cmds = append(cmds, t.load())
			}
			return t, tea.Batch(cmds...)
		}
	case vpnLoadMsg:
		var keep string
		if c, ok := t.selected(); ok {
			keep = c.Name
		}
		t.have = true
		if m.err != nil {
			t.err = m.err.Error()
			return t, nil
		}
		t.err, t.clients = "", m.clients
		for i, c := range t.clients {
			if c.Name == keep {
				t.cur.pos = i
			}
		}
		t.cur.clamp(len(t.clients), len(t.clients))
	case adminDoneMsg:
		if m.owner != "vpn" {
			return t, nil
		}
		t.flow.close()
		if m.err != nil {
			return t, tea.Batch(t.load(), fail(fmt.Errorf("%s did not work: %v", t.after, m.err)))
		}
		return t, tea.Batch(t.load(), status(t.after+": done"))
	case vpnLoginMsg:
		cmds := []tea.Cmd{t.load()}
		if m.err != nil {
			cmds = append(cmds, fail(fmt.Errorf("log in to %s did not finish: %v", m.name, m.err)))
		}
		return t, tea.Batch(cmds...)
	case tea.KeyMsg:
		return t.key(m.String())
	}
	return t, nil
}

// ask opens the popup that names the command and asks for the administrator.
func (t *vpnTab) ask(c backend.VPNClient, what string, step backend.AdminStep) (tab, tea.Cmd) {
	t.after = c.Label() + " " + what
	t.flow.ask("vpn", []backend.AdminStep{step})
	return t, nil
}

func (t *vpnTab) key(k string) (tab, tea.Cmd) {
	if t.flow.open {
		return t, t.flow.key(k)
	}
	switch {
	case k == "tab" || k == "shift+tab":
		if t.Panels() > 1 {
			t.focus = 1 - t.focus
		}
		return t, nil
	case isUp(k):
		t.cur.move(-1, len(t.clients), len(t.clients))
		return t, nil
	case isDown(k):
		t.cur.move(1, len(t.clients), len(t.clients))
		return t, nil
	case k == "r":
		return t, t.load()
	}
	c, ok := t.selected()
	if !ok {
		return t, nil
	}
	switch k {
	case "enter":
		switch c.State {
		case "connected":
			return t.ask(c, "turn off", backend.VPNConnectStep(c, false))
		case "disconnected", "attention":
			if !c.Up {
				return t, fail(fmt.Errorf("%s has no command to turn it on", c.Label()))
			}
			return t.ask(c, "turn on", backend.VPNConnectStep(c, true))
		case "connecting":
			return t, status(c.Label() + " is still connecting")
		}
		return t, fail(fmt.Errorf("%s: %s", c.Label(), c.StateWords()))
	case "l":
		if c.Login == "" {
			return t, status(c.Label() + " has no login command")
		}
		return t, vpnLogin(c)
	case "u":
		return t.ask(c, "update", backend.VPNUpdateStep(c))
	case "a":
		what := "automatic updates on"
		if c.Auto {
			what = "automatic updates off"
		}
		return t.ask(c, what, backend.VPNAutoStep(c, !c.Auto))
	}
	return t, nil
}

// vpnLogin runs the client's login command in the terminal (it prints a link or asks questions),
// with the interface suspended, and waits for Enter.
func vpnLogin(c backend.VPNClient) tea.Cmd {
	cmd := exec.Command("sh", "-c", c.Login+`; echo; printf 'Press Enter to go back to quarkos-control... '; read _`)
	return tea.ExecProcess(cmd, func(err error) tea.Msg { return vpnLoginMsg{c.Label(), err} })
}

// Actions lists what can be done with the selected client: the same keys the page has.
func (t *vpnTab) Actions() *actionMenu {
	c, ok := t.selected()
	if !ok {
		return nil
	}
	main := actionItem{"enter", "Turn on", false}
	if c.State == "connected" {
		main.label = "Turn off"
	}
	auto := "Update by itself: turn on"
	if c.Auto {
		auto = "Update by itself: turn off"
	}
	return newActionMenu(c.Label(), main, actionItem{"l", "Log in", false}, actionItem{"u", "Update", false},
		actionItem{"a", auto, false}, actionItem{"r", "Refresh", false})
}

func (t *vpnTab) Help() string {
	if t.flow.open {
		return "enter ask for the password  ·  esc cancel"
	}
	h := "↑↓ select  ·  enter connect or disconnect  ·  l log in  ·  u update  ·  a auto-update  ·  m more"
	if t.Panels() > 1 {
		h += "  ·  tab details"
	}
	return h
}

// Badge is how many clients are connected, for the go-to list.
func (t *vpnTab) Badge() (string, lipgloss.Style) {
	if len(t.clients) == 0 {
		return "", styMuted
	}
	up, bad := 0, false
	for _, c := range t.clients {
		if c.State == "connected" {
			up++
		}
		bad = bad || c.State == "attention" || c.State == "stopped"
	}
	st := styMuted
	switch {
	case bad:
		st = styWarn
	case up == len(t.clients):
		st = styGood
	}
	return fmt.Sprintf("%d of %d", up, len(t.clients)), st
}

// vpnDot is the glyph of a state, in its colour.
func vpnDot(state string) string {
	g := map[string]string{"connected": glyphOK, "attention": glyphWarn, "stopped": glyphBad, "connecting": glyphWarn}[state]
	if g == "" {
		g = glyphNote
	}
	return vpnStyle(state).Render(g)
}

func vpnStyle(state string) lipgloss.Style {
	switch state {
	case "connected":
		return styGood
	case "attention", "connecting":
		return styWarn
	case "stopped":
		return styBad
	}
	return styMuted
}

// vpnShortWords is the state in the fewest words, for the dashboard tile.
func vpnShortWords(c backend.VPNClient) string {
	switch c.State {
	case "disconnected":
		return "off"
	case "stopped":
		return "not running"
	}
	return c.StateWords()
}

func (t *vpnTab) View(w, h int) string {
	t.w = w
	if t.flow.open {
		return t.flow.view(w, h)
	}
	switch {
	case !t.have:
		return panel("VPN", "", styMuted.Render("reading..."), w, 4, true)
	case t.err != "":
		return panel("VPN", "", styBad.Render(glyphBad+" "+clip(t.err, w-6)), w, 4, true)
	case len(t.clients) == 0:
		return t.empty(w)
	}
	ph := min(h, max(12, len(t.clients)+7))
	switch {
	case w >= vpnWide:
		lw := (w - 1) * 51 / 100
		return joinH(1, t.listPanel(lw, ph), t.detailPanel(w-lw-1, ph, false))
	case t.focus == 1:
		return t.detailPanel(w, ph, true)
	}
	return t.listPanel(w, ph)
}

func (t *vpnTab) empty(w int) string {
	body := []string{"No VPN client is installed. Install one with:", ""}
	for _, n := range []string{"NetBird", "Twingate", "Tailscale"} {
		body = append(body, "  "+pad(n, 10)+styBold.Render("quarkos recipes install "+strings.ToLower(n)))
	}
	return panel("VPN", "", strings.Join(body, "\n"), w, len(body)+2, true)
}

func (t *vpnTab) listPanel(w, h int) string {
	nameW := 10
	verW := 0
	for _, c := range t.clients {
		nameW = max(nameW, lipgloss.Width(c.Label()))
		verW = max(verW, lipgloss.Width(c.Version))
	}
	inner := w - 4
	// the state column is as wide as the longest state; the version goes when there is no room
	stateW := min(19, max(inner-2-2-nameW-1, 6))
	showVer := inner-2-2-nameW-1-19-1 >= verW
	if showVer {
		stateW = 19
	}
	var out []string
	for i, c := range t.clients {
		sel := i == t.cur.pos
		name := pad(c.Label(), nameW)
		if sel {
			name = styBold.Render(name)
		}
		lock := vpnLock(c)
		words := c.StateWords()
		room := stateW - lipgloss.Width(lock)
		if lipgloss.Width(words) > room {
			words = clip(words, room)
		}
		state := vpnStyle(c.State).Render(words) + lock + strings.Repeat(" ", max(room-lipgloss.Width(words), 0))
		row := marker(sel) + vpnDot(c.State) + " " + name + " " + state
		if showVer {
			row += " " + styMuted.Render(c.Version)
		}
		out = append(out, row)
	}
	out = append(out, "", styMuted.Render(clip("✓ connected  · off  ! needs a login  ✗ not running", inner)),
		styWarn.Render(glyphLockOpen)+" "+styMuted.Render(clip("takes every name", inner-2)))
	return panel("Clients", fmt.Sprintf("%d installed", len(t.clients)), strings.Join(out, "\n"), w, h, t.focus == 0)
}

func (t *vpnTab) detailPanel(w, h int, focused bool) string {
	c, ok := t.selected()
	if !ok {
		return panel("Details", "", "", w, h, focused)
	}
	version := c.Version
	if c.Update != "" {
		version += "  " + styWarn.Render("update available: "+c.Update)
	}
	auto := "updates off"
	if c.Auto {
		auto = "updates on"
	}
	checked := c.Checked
	if checked == "" {
		checked = "-"
	}
	login := styMuted.Render("none")
	if c.Login != "" {
		login = styBold.Render(c.Login) + styMuted.Render("   (press l)")
	}
	body := []string{
		vpnDot(c.State) + " " + styBold.Render(c.Label()) + "  " + vpnStyle(c.State).Render(c.StateWords()),
		kv("service ", c.Detail),
		kv("version ", version),
	}
	body = append(body, vpnLookups(c, w-4)...)
	if c.UpdateError != "" {
		body = append(body, kv("updates ", styWarn.Render("the last check failed: "+c.UpdateError)))
	}
	body = append(body,
		kv("checked ", checked),
		kv("auto    ", auto),
		kv("log in  ", login),
		kv("turn off", styBold.Render("quarkos recipes disconnect "+c.Name)),
	)
	for i := range body {
		body[i] = trunc(body[i], w-4)
	}
	return panel(c.Label(), "", strings.Join(body, "\n"), w, h, focused)
}
