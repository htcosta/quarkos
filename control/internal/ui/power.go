package ui

import (
	"fmt"
	"strings"
	"time"

	tea "github.com/charmbracelet/bubbletea"
	"github.com/charmbracelet/lipgloss"

	"quarkos/control/internal/backend"
)

type (
	powerLoadMsg struct {
		ps   []backend.Profile
		bat  backend.Battery
		idle backend.IdleConfig
		lid  backend.LidConfig
		err  error
	}
	powerDoneMsg struct {
		text string
		err  error
	}
	powerTickMsg struct{ gen int }
)

var profileInfo = map[string]string{
	"power-saver": "quiet and cool, the longest battery life",
	"balanced":    "the everyday default",
	"performance": "full speed, hotter and louder",
}

// The panels of the section, in the order tab visits them.
const (
	pnProfile = iota
	pnBattery
	pnSettings
)

// one row of the settings table
type setRow struct {
	label string
	admin bool // needs the administrator (a system file), the others are the user's own
	kind  string
	both  bool // one value for both power sources
}

var setRows = []setRow{
	{label: "Dim the screen after", kind: "dim"},
	{label: "Lock the screen after", kind: "lock"},
	{label: "Turn the display off after", kind: "display"},
	{label: "Suspend after", kind: "suspend"},
	{label: "Close the lid", admin: true, kind: "lid"},
	{label: "Close the lid with a monitor connected", admin: true, kind: "docked", both: true},
	{label: "Press the power button", admin: true, kind: "powerkey", both: true},
}

var (
	idleOptsDim     = []int{15, 30, 60, 120, 300, 0}
	idleOptsLock    = []int{60, 120, 300, 600, 900, 1800, 0}
	idleOptsDisplay = []int{60, 120, 300, 600, 900, 1800, 0}
	idleOptsSuspend = []int{300, 600, 900, 1200, 1800, 3600, 0}
	limitOpts       = []int{100, 90, 80, 70, 60}
)

type powerTab struct {
	ps  []backend.Profile
	bat backend.Battery
	err string

	idle     backend.IdleConfig
	lid      backend.LidConfig // what the screen shows, including changes not yet applied
	savedLid backend.LidConfig // what the system has
	limit    int               // the charge stop level the screen shows (100: none)
	savedLim int

	focus  int
	prof   listCursor
	row    int
	col    int // 0 on battery, 1 plugged in
	placed bool
	flow   adminFlow

	gen     int
	focused bool
}

func newPower() *powerTab { return &powerTab{} }

func (t *powerTab) Title() string     { return "Power" }
func (t *powerTab) Capturing() bool   { return t.flow.open }
func (t *powerTab) SelfPaneled() bool { return true }
func (t *powerTab) Panels() int       { return 3 }
func (t *powerTab) PanelIndex() int   { return t.focus }

// Crumb names the panel that has the focus.
func (t *powerTab) Crumb() string {
	return [...]string{"Power profile", "Battery", "When to turn things off"}[min(max(t.focus, 0), 2)]
}
func (t *powerTab) Init() tea.Cmd { return t.load() }

func (t *powerTab) load() tea.Cmd {
	return func() tea.Msg {
		ps, err := backend.ListProfiles()
		return powerLoadMsg{ps, backend.ReadBattery(), backend.LoadIdle(), backend.LoadLid(), err}
	}
}

func (t *powerTab) tick() tea.Cmd {
	gen := t.gen
	return tea.Tick(5*time.Second, func(time.Time) tea.Msg { return powerTickMsg{gen} })
}

func (t *powerTab) pending() int {
	n := 0
	if t.lid != t.savedLid {
		n++
	}
	if t.limit != t.savedLim {
		n++
	}
	return n
}

// columns shown: both power sources, or only mains when there is no battery
func (t *powerTab) cols() []int {
	if t.bat.Present {
		return []int{0, 1}
	}
	return []int{1}
}

func (t *powerTab) Update(msg tea.Msg) (tab, tea.Cmd) {
	switch m := msg.(type) {
	case focusMsg:
		t.focused, t.gen = true, m.gen
		return t, tea.Batch(t.load(), t.tick())
	case blurMsg:
		t.focused = false
	case powerTickMsg:
		if t.focused && m.gen == t.gen {
			return t, tea.Batch(t.load(), t.tick())
		}
	case powerLoadMsg:
		t.bat, t.idle = m.bat, m.idle
		if t.pending() == 0 { // do not overwrite a choice that has not been applied yet
			t.lid, t.savedLid = m.lid, m.lid
			t.limit, t.savedLim = 100, 100
			if m.bat.StopLimit > 0 {
				t.limit, t.savedLim = m.bat.StopLimit, m.bat.StopLimit
			}
		}
		if m.err != nil {
			t.err = m.err.Error()
			return t, nil
		}
		t.err, t.ps = "", m.ps
		if !t.placed {
			for i, p := range t.ps {
				if p.Active {
					t.prof.pos, t.placed = i, true
				}
			}
		}
		if !t.bat.Present && t.col == 0 {
			t.col = 1
		}
	case powerDoneMsg:
		cmds := []tea.Cmd{t.load()}
		if m.err != nil {
			cmds = append(cmds, fail(m.err))
		} else {
			cmds = append(cmds, status(m.text))
		}
		return t, tea.Batch(cmds...)
	case adminDoneMsg:
		if m.owner != "power" {
			return t, nil
		}
		t.flow.close()
		if m.err != nil {
			t.savedLid, t.savedLim = backend.LoadLid(), t.bat.StopLimit // show what the system really has
			return t, tea.Batch(t.load(), fail(fmt.Errorf("not applied: %v", m.err)))
		}
		t.savedLid, t.savedLim = t.lid, t.limit
		return t, tea.Batch(t.load(), status("Applied. The lid, the power button and the battery limit follow the new settings."))
	case tea.KeyMsg:
		return t.key(m.String())
	}
	return t, nil
}

func (t *powerTab) key(k string) (tab, tea.Cmd) {
	if t.flow.open {
		return t, t.flow.key(k)
	}
	switch k {
	case "tab":
		t.focus = (t.focus + 1) % 3
		return t, nil
	case "shift+tab":
		t.focus = (t.focus + 2) % 3
		return t, nil
	case "A":
		return t.askApply()
	}
	switch t.focus {
	case pnProfile:
		switch {
		case isUp(k):
			t.prof.move(-1, len(t.ps), 10)
		case isDown(k):
			t.prof.move(1, len(t.ps), 10)
		case k == "enter" || k == " ":
			if t.prof.pos < len(t.ps) {
				p := t.ps[t.prof.pos]
				return t, func() tea.Msg {
					return powerDoneMsg{text: "Power profile: " + p.Label + " (kept across restarts)", err: backend.SetProfile(p.Name)}
				}
			}
		}
	case pnBattery:
		if t.bat.StopLimit < 0 {
			return t, nil
		}
		switch k {
		case "left", "h": // a lower limit
			t.limit = stepOpt(limitOpts, t.limit, 1) // the list runs from 100 down
		case "right", "l": // a higher one
			t.limit = stepOpt(limitOpts, t.limit, -1)
		}
	case pnSettings:
		return t.settingsKey(k)
	}
	return t, nil
}

// stepOpt moves to the next (+1) or previous (-1) value of opts, staying at the ends. A value that
// is not in the list (a hand-edited file) is treated as the nearest earlier one.
func stepOpt(opts []int, cur, d int) int {
	i := -1
	for n, o := range opts {
		if o == cur {
			i = n
		}
	}
	if i < 0 {
		return opts[0]
	}
	i += d
	if i < 0 || i >= len(opts) {
		return cur
	}
	return opts[i]
}

// cycleOpt moves through opts and wraps around: never is the last value, so one more press from
// never goes back to the shortest.
func cycleOpt(opts []int, cur, d int) int {
	i := -1
	for n, o := range opts {
		if o == cur {
			i = n
		}
	}
	if i < 0 {
		return opts[0]
	}
	return opts[((i+d)%len(opts)+len(opts))%len(opts)]
}

func cycleStr(opts []string, cur string, d int) string {
	i := 0
	for n, o := range opts {
		if o == cur {
			i = n
		}
	}
	return opts[((i+d)%len(opts)+len(opts))%len(opts)]
}

func (t *powerTab) settingsKey(k string) (tab, tea.Cmd) {
	cols := t.cols()
	switch {
	case isUp(k):
		t.row = max(t.row-1, 0)
	case isDown(k):
		t.row = min(t.row+1, len(setRows)-1)
	case k == "left" || k == "h":
		if len(cols) == 2 {
			t.col = 0
		}
	case k == "right" || k == "l":
		t.col = 1
	case k == "enter" || k == " " || k == "+" || k == "-":
		d := 1
		if k == "-" {
			d = -1
		}
		return t.change(d)
	}
	return t, nil
}

func (t *powerTab) change(d int) (tab, tea.Cmd) {
	r := setRows[t.row]
	ac := t.col == 1
	switch r.kind {
	case "dim":
		p := &t.idle.DimBattery
		if ac {
			p = &t.idle.DimAC
		}
		*p = cycleOpt(idleOptsDim, *p, d)
	case "lock":
		p := &t.idle.LockBattery
		if ac {
			p = &t.idle.LockAC
		}
		*p = cycleOpt(idleOptsLock, *p, d)
	case "display":
		p := &t.idle.DisplayBattery
		if ac {
			p = &t.idle.DisplayAC
		}
		*p = cycleOpt(idleOptsDisplay, *p, d)
	case "suspend":
		p := &t.idle.SuspendBattery
		if ac {
			p = &t.idle.SuspendAC
		}
		*p = cycleOpt(idleOptsSuspend, *p, d)
	case "lid":
		p := &t.lid.Lid
		if ac {
			p = &t.lid.LidAC
		}
		*p = cycleStr(backend.LidChoices, *p, d)
		return t, nil
	case "docked":
		t.lid.Docked = cycleStr(backend.LidChoices, t.lid.Docked, d)
		return t, nil
	case "powerkey":
		t.lid.PowerKey = cycleStr(backend.LidChoices, t.lid.PowerKey, d)
		return t, nil
	}
	cfg := t.idle
	return t, func() tea.Msg {
		if err := backend.SaveIdle(cfg); err != nil {
			return statusMsg{text: err.Error(), err: true}
		}
		return statusMsg{text: "Saved. The idle handler picks it up within a few seconds."}
	}
}

func (t *powerTab) askApply() (tab, tea.Cmd) {
	var steps []backend.AdminStep
	if t.lid != t.savedLid {
		steps = append(steps, backend.WriteFileStep("Lid and power button", backend.LidFile, t.lid.Render(), backend.ReloadLogind))
	}
	if t.limit != t.savedLim && t.bat.Dir != "" {
		steps = append(steps, backend.ChargeLimitStep(t.bat.Dir, t.limit))
	}
	if len(steps) == 0 {
		return t, status("Nothing to apply: the settings that need the administrator are as the system has them.")
	}
	t.flow.ask("power", steps)
	return t, nil
}

func (t *powerTab) Help() string {
	if t.flow.open {
		return "enter ask for the password  ·  esc cancel"
	}
	apply := ""
	if n := t.pending(); n > 0 {
		apply = fmt.Sprintf("  ·  A apply %d change", n)
		if n > 1 {
			apply += "s"
		}
	}
	switch t.focus {
	case pnProfile:
		return "↑↓ select  ·  enter use this profile" + apply + "  ·  tab next panel"
	case pnBattery:
		return "←→ charge limit" + apply + "  ·  tab next panel"
	}
	return "↑↓ select  ·  ←→ source  ·  enter change" + apply + "  ·  tab next panel"
}

func fmtIdle(sec int) string {
	switch {
	case sec == 0:
		return "never"
	case sec < 60:
		return fmt.Sprintf("%d s", sec)
	case sec%3600 == 0:
		return fmt.Sprintf("%d h", sec/3600)
	}
	return fmt.Sprintf("%d min", sec/60)
}

func (t *powerTab) profilePanel(w, h int) string {
	var out []string
	if t.err != "" {
		out = []string{styBad.Render(glyphBad + " " + clip(t.err, w-6)), styMuted.Render("power-profiles-daemon has to be running.")}
	}
	for i, p := range t.ps {
		dot := "  "
		if p.Active {
			dot = styGood.Render(glyphOK + " ")
		}
		label := pad(p.Label, 12)
		if i == t.prof.pos && t.focus == pnProfile {
			label = styBold.Render(label)
		}
		out = append(out, marker(i == t.prof.pos && t.focus == pnProfile)+dot+label+styMuted.Render(profileInfo[p.Name]))
	}
	return panel("Power profile", "", strings.Join(out, "\n"), w, h, t.focus == pnProfile)
}

func (t *powerTab) batteryPanel(w, h int) string {
	b := t.bat
	if !b.Present {
		return panel("Battery", "", styMuted.Render("This computer has no battery."), w, h, t.focus == pnBattery)
	}
	st := strings.ToLower(b.Status)
	state := styWarn.Render(st)
	if b.AC && b.Status != "Charging" {
		state = styGood.Render(st)
	}
	l1 := styBold.Render(fmt.Sprintf("%d%%", b.Percent)) + " " + state
	if r := b.Remaining(); r > 0 {
		l1 += "   " + fmt.Sprintf("%d h %02d min", int(r.Hours()), int(r.Minutes())%60)
	}
	l2 := meterStyled(float64(b.Percent), min(w-24, 24), batteryStyle(b))
	if b.PowerW > 0 {
		l2 += fmt.Sprintf("  %.1f W", b.PowerW)
	}
	l3 := ""
	if hl := b.Health(); hl > 0 {
		l3 = kv("health", fmt.Sprintf("%d%%", hl))
	}
	if b.Cycles >= 0 {
		l3 += "   " + kv("cycles", fmt.Sprint(b.Cycles))
	}
	if b.FullWh > 0 && b.DesignWh > 0 {
		l3 += "   " + kv("full", fmt.Sprintf("%.1f of %.1f Wh", b.FullWh, b.DesignWh))
	}
	var l4 string
	if b.StopLimit < 0 {
		l4 = kv("charge limit", styMuted.Render("not supported by this machine"))
	} else {
		v := "no limit"
		if t.limit < 100 {
			v = fmt.Sprintf("stops at %d%%", t.limit)
		}
		if t.focus == pnBattery {
			v = styAccent.Render("◂ ") + styBold.Render(v) + styAccent.Render(" ▸")
		}
		l4 = kv("charge limit", v)
		if t.limit != t.savedLim {
			l4 += styWarn.Render("  * not applied")
		}
	}
	return panel("Battery", "", strings.Join([]string{l1, l2, strings.TrimSpace(l3), l4}, "\n"), w, h, t.focus == pnBattery)
}

func (t *powerTab) cell(r setRow, col int) (string, bool) {
	ac := col == 1
	idle := func(b, a int) string {
		if ac {
			return fmtIdle(a)
		}
		return fmtIdle(b)
	}
	switch r.kind {
	case "dim":
		return idle(t.idle.DimBattery, t.idle.DimAC), false
	case "lock":
		return idle(t.idle.LockBattery, t.idle.LockAC), false
	case "display":
		return idle(t.idle.DisplayBattery, t.idle.DisplayAC), false
	case "suspend":
		return idle(t.idle.SuspendBattery, t.idle.SuspendAC), false
	case "lid":
		if ac {
			return t.lid.LidAC, t.lid.LidAC != t.savedLid.LidAC
		}
		return t.lid.Lid, t.lid.Lid != t.savedLid.Lid
	case "docked":
		return t.lid.Docked, t.lid.Docked != t.savedLid.Docked
	}
	return t.lid.PowerKey, t.lid.PowerKey != t.savedLid.PowerKey
}

func (t *powerTab) settingsPanel(w, h int) string {
	cols := t.cols()
	cw := 16
	lw := 40
	head := styMuted.Render(pad("", 3) + pad("what", lw))
	for _, c := range cols {
		head += styMuted.Render(pad([]string{"on battery", "plugged in"}[c], cw))
	}
	head += styMuted.Render("applies through")
	out := []string{head}
	for i, r := range setRows {
		sel := i == t.row && t.focus == pnSettings
		line := "   "
		if sel {
			line = styAccent.Bold(true).Render("▌") + "  "
		}
		label := pad(r.label, lw)
		if sel {
			label = styBold.Render(label)
		}
		line += label
		for _, c := range cols {
			v, pend := t.cell(r, c)
			txt := v
			if pend {
				txt += "*"
			}
			if sel && c == t.col || sel && r.both {
				txt = styAccent.Render("◂ ") + styBold.Render(txt) + styAccent.Render(" ▸")
				line += fit(txt, cw)
				continue
			}
			if pend {
				txt = styWarn.Render(txt)
			}
			line += fit(txt, cw)
		}
		via := "idle handler"
		if r.admin {
			via = "logind, " + lipgloss.NewStyle().Foreground(lipgloss.Color("3")).Bold(true).Render("needs the password")
		}
		out = append(out, line+styMuted.Render(via))
	}
	out = append(out, "",
		styMuted.Render("The lock and display timeouts are your own (a file in your home folder): they take effect at once."),
		styMuted.Render("The lid, the power button and the charge limit are system settings: press A, a popup names the files first."))
	if !t.bat.Present {
		out = append(out, styMuted.Render("No battery: only the plugged-in column applies."))
	}
	note := ""
	if n := t.pending(); n > 0 {
		note = styWarn.Render(fmt.Sprintf("%d not applied", n))
	}
	return panel("When to turn things off", note, strings.Join(out, "\n"), w, h, t.focus == pnSettings)
}

func (t *powerTab) View(w, h int) string {
	if t.flow.open {
		return t.flow.view(w, h)
	}
	top := 8
	if h < 24 {
		top = 6
	}
	pw := (w - 1) / 2
	row1 := joinH(1, t.profilePanel(pw, top), t.batteryPanel(w-pw-1, top))
	return row1 + "\n" + t.settingsPanel(w, max(h-top, 5))
}

// UsesLeft: this page keeps the Left key for its own values, so Esc takes the focus to the list of
// sections.
func (t *powerTab) UsesLeft() bool { return true }
