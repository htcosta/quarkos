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

type (
	fwLoadMsg struct {
		rules     []backend.Rule
		foreign   []string
		policy    string
		builtins  []backend.Builtin
		listeners []backend.Listener
	}
	fwTickMsg struct{ gen int }
)

// the add or change form
type fwForm struct {
	open   bool
	edit   bool
	id     string
	r      backend.Rule
	mode   int // 0 local network, 1 anywhere, 2 one address or network
	addr   string
	field  int // 0 name, 1 protocol, 2 port, 3 from, 4 address
	typing bool
	input  textinput.Model
	err    string
}

type fwTab struct {
	rules     []backend.Rule
	foreign   []string
	policy    string
	builtins  []backend.Builtin
	listeners []backend.Listener
	cur       listCursor
	form      fwForm
	flow      adminFlow
	gen       int
	focused   bool
}

func newFirewall() *fwTab {
	in := textinput.New()
	in.Prompt = "> "
	return &fwTab{form: fwForm{input: in}}
}

func (t *fwTab) Title() string     { return "Firewall" }
func (t *fwTab) SelfPaneled() bool { return true }
func (t *fwTab) Capturing() bool   { return t.form.open || t.flow.open }
func (t *fwTab) Init() tea.Cmd     { return t.load() }

func (t *fwTab) Badge() (string, lipgloss.Style) {
	if t.policy == "" {
		return "", styMuted
	}
	n := len(t.builtins) + len(t.rules)
	return fmt.Sprintf("%d rules", n), styMuted
}

func (t *fwTab) load() tea.Cmd {
	return func() tea.Msg {
		rs, foreign := backend.ListRules()
		pol, bi := backend.ReadBase()
		return fwLoadMsg{rs, foreign, pol, bi, backend.ReadListeners()}
	}
}

func (t *fwTab) tick() tea.Cmd {
	gen := t.gen
	return tea.Tick(8*time.Second, func(time.Time) tea.Msg { return fwTickMsg{gen} })
}

// rows of the list: our rules, other files, base rules
func (t *fwTab) total() int { return len(t.rules) + len(t.foreign) + len(t.builtins) }

func (t *fwTab) userRule() (backend.Rule, bool) {
	if t.cur.pos >= 0 && t.cur.pos < len(t.rules) {
		return t.rules[t.cur.pos], true
	}
	return backend.Rule{}, false
}

func (t *fwTab) Update(msg tea.Msg) (tab, tea.Cmd) {
	switch m := msg.(type) {
	case focusMsg:
		t.focused, t.gen = true, m.gen
		return t, tea.Batch(t.load(), t.tick())
	case blurMsg:
		t.focused = false
	case fwTickMsg:
		if t.focused && m.gen == t.gen {
			cmds := []tea.Cmd{t.tick()}
			if !t.form.open && !t.flow.open {
				cmds = append(cmds, t.load())
			}
			return t, tea.Batch(cmds...)
		}
	case fwLoadMsg:
		t.rules, t.foreign, t.policy, t.builtins, t.listeners = m.rules, m.foreign, m.policy, m.builtins, m.listeners
		t.cur.clamp(t.total(), 12)
	case adminDoneMsg:
		if m.owner != "firewall" {
			return t, nil
		}
		t.flow.close()
		if m.err != nil {
			return t, tea.Batch(t.load(), fail(fmt.Errorf("not applied: %v", m.err)))
		}
		t.form.open = false
		return t, tea.Batch(t.load(), status("Firewall updated: checked with nft, then loaded."))
	case tea.KeyMsg:
		return t.key(m)
	}
	return t, nil
}

func (t *fwTab) key(m tea.KeyMsg) (tab, tea.Cmd) {
	k := m.String()
	if t.flow.open {
		return t, t.flow.key(k)
	}
	if t.form.open {
		return t.formKey(m)
	}
	switch {
	case isUp(k):
		t.cur.move(-1, t.total(), 12)
	case isDown(k):
		t.cur.move(1, t.total(), 12)
	case k == "r":
		return t, t.load()
	case k == "a":
		t.openForm(backend.Rule{Proto: "tcp", From: "local"}, false, "")
	case k == "e" || k == "enter":
		if r, ok := t.userRule(); ok {
			t.openForm(r, true, r.ID)
		}
	case k == " ":
		if r, ok := t.userRule(); ok {
			r.Paused = !r.Paused
			t.flow.ask("firewall", []backend.AdminStep{backend.SaveRuleStep(r, true)})
		} else {
			return t, status("The base rules come with the image and cannot be paused here.")
		}
	case k == "d":
		if r, ok := t.userRule(); ok {
			t.flow.ask("firewall", []backend.AdminStep{backend.RemoveRuleStep(r)})
		} else {
			return t, status("Only the rules you added can be removed.")
		}
	}
	return t, nil
}

func (t *fwTab) openForm(r backend.Rule, edit bool, id string) {
	f := &t.form
	f.open, f.edit, f.id, f.r, f.field, f.typing, f.err = true, edit, id, r, 0, false, ""
	f.mode, f.addr = 0, ""
	switch r.From {
	case "any":
		f.mode = 1
	case "local", "":
		f.mode = 0
	default:
		f.mode, f.addr = 2, r.From
	}
	if r.Proto == "" {
		f.r.Proto = "tcp"
	}
}

func (f *fwForm) rule() backend.Rule {
	r := f.r
	switch f.mode {
	case 0:
		r.From = "local"
	case 1:
		r.From = "any"
	default:
		r.From = strings.TrimSpace(f.addr)
	}
	return r
}

func (f *fwForm) fields() int {
	if f.mode == 2 {
		return 5
	}
	return 4
}

func (t *fwTab) formKey(m tea.KeyMsg) (tab, tea.Cmd) {
	f := &t.form
	k := m.String()
	if f.typing {
		switch k {
		case "esc":
			f.typing = false
		case "enter":
			v := strings.TrimSpace(f.input.Value())
			switch f.field {
			case 0:
				f.r.Name = v
			case 2:
				f.r.Port = v
			case 4:
				f.addr = v
			}
			f.typing = false
		default:
			var c tea.Cmd
			f.input, c = f.input.Update(m)
			return t, c
		}
		return t, nil
	}
	switch {
	case k == "esc":
		f.open = false
	case isUp(k):
		f.field = max(f.field-1, 0)
	case isDown(k):
		f.field = min(f.field+1, f.fields()-1)
	case k == "A":
		r := f.rule()
		if err := r.Validate(); err != nil {
			f.err = err.Error()
			return t, nil
		}
		f.err = ""
		if f.edit {
			r.ID = f.id
		} else {
			r.ID = backend.NewRuleID(t.rules, r.Name)
		}
		t.flow.ask("firewall", []backend.AdminStep{backend.SaveRuleStep(r, f.edit)})
	case k == "enter" || k == " " || k == "left" || k == "right" || k == "h" || k == "l":
		d := 1
		if k == "left" || k == "h" {
			d = -1
		}
		switch f.field {
		case 0, 2, 4:
			if k == "enter" || k == " " {
				cur := map[int]string{0: f.r.Name, 2: f.r.Port, 4: f.addr}[f.field]
				ph := map[int]string{0: "name of the rule", 2: "22 or 8000-8100", 4: "192.168.5.0/24"}[f.field]
				f.input.SetValue(cur)
				f.input.Placeholder = ph
				f.input.CursorEnd()
				f.input.Focus()
				f.typing = true
			}
		case 1:
			f.r.Proto = cycleStr([]string{"tcp", "udp", "both"}, f.r.Proto, d)
		case 3:
			f.mode = ((f.mode+d)%3 + 3) % 3
		}
	}
	return t, nil
}

func (t *fwTab) Help() string {
	switch {
	case t.flow.open:
		return "enter ask for the password  ·  esc cancel"
	case t.form.typing:
		return "enter accept  ·  esc cancel"
	case t.form.open:
		return "↑↓ field  ·  enter or ←→ change  ·  A apply  ·  esc cancel"
	}
	return "↑↓ select  ·  a add rule  ·  e edit  ·  m more  ·  space pause or resume  ·  d remove  ·  r refresh"
}

func (t *fwTab) policyPanel(w int) string {
	pol := styGood.Render("blocked") + " unless a rule below allows it"
	if t.policy != "drop" {
		pol = styBad.Render("policy " + t.policy + ": not blocking")
	}
	open := 0
	for _, l := range t.listeners {
		covered := false
		for _, r := range t.rules {
			if r.Covers(l) {
				covered = true
			}
		}
		if covered {
			open++
		}
	}
	line := kv("incoming", pol) + "     " + kv("outgoing", "allowed, never filtered") + "     " + kv("reachable listeners", fmt.Sprint(open))
	return panel("Policy", styMuted.Render("table inet quarkos"), line, w, 3, false)
}

func (t *fwTab) rulesPanel(w, h int) string {
	var rows []string
	inner := w - 4
	nameW := max(16, inner-3-9-14-16)
	hdr := styMuted.Render("   " + pad("state", 9) + pad("name", nameW) + pad("port", 14) + "from")
	rows = append(rows, hdr)
	vis := max(h-2-1-2, 1)
	start, end := t.cur.window(t.total(), vis)
	for i := start; i < end; i++ {
		sel := i == t.cur.pos
		var state, name, port, from string
		switch {
		case i < len(t.rules):
			r := t.rules[i]
			state, name = styGood.Render("on"), r.Name
			if r.Paused {
				state = styWarn.Render("paused")
			}
			port, from = r.Describe()
		case i < len(t.rules)+len(t.foreign):
			f := t.foreign[i-len(t.rules)]
			state, name, port, from = "file", f+" (not made here)", "see file", "-"
		default:
			b := t.builtins[i-len(t.rules)-len(t.foreign)]
			state, name, port, from = "built in", b.Name, b.Port, b.From
		}
		line := marker(sel) + fit(state, 9) + fit(name, nameW-1) + " " + fit(port, 14) + from
		if i >= len(t.rules) && !sel {
			line = styMuted.Render(line)
		}
		rows = append(rows, line)
	}
	rows = append(rows, styRule.Render(strings.Repeat("─", inner)), "  "+fit(styBad.Render("deny"), 9)+fit("Everything else", nameW)+fit("any", 14)+"any")
	return panel("Rules for incoming traffic", fmt.Sprintf("%d yours, %d built in", len(t.rules), len(t.builtins)), strings.Join(rows, "\n"), w, h, true)
}

func (t *fwTab) sidePanels(w, h int) string {
	// as nftables sees it
	var nft []string
	if r, ok := t.userRule(); ok {
		for _, l := range r.Lines() {
			nft = append(nft, wrap(l, w-5, "  ")...)
		}
		nft = append(nft, "", styMuted.Render("file  "+backend.UserRulesDir+"/"+r.ID+".nft"))
		if r.Paused {
			nft = append([]string{styWarn.Render("paused: these lines are commented out")}, nft...)
		}
	} else if t.cur.pos >= len(t.rules)+len(t.foreign) && t.cur.pos < t.total() {
		nft = []string{t.builtins[t.cur.pos-len(t.rules)-len(t.foreign)].Raw, "", styMuted.Render("file  " + backend.NftBase)}
	} else {
		nft = []string{styMuted.Render("select a rule")}
	}
	nh := min(len(nft)+2, max(h/2, 5))
	for i := range nft {
		nft[i] = fit(nft[i], w-4)
	}
	top := panel("As nftables sees it", "", strings.Join(nft[:min(len(nft), nh-2)], "\n"), w, nh, false)
	// listening
	var ls []string
	ls = append(ls, styMuted.Render(pad("port", 10)+"status"))
	for _, l := range t.listeners {
		st := styMuted.Render("blocked from the network")
		for _, r := range t.rules {
			if r.Covers(l) {
				st = styGood.Render("open: " + r.Name)
			}
		}
		ls = append(ls, pad(fmt.Sprintf("%s %d", l.Proto, l.Port), 10)+st)
	}
	if len(t.listeners) == 0 {
		ls = append(ls, styMuted.Render("nothing is listening"))
	}
	lh := h - nh
	if lh < 4 {
		return top
	}
	if len(ls) > lh-2 {
		ls = ls[:lh-2]
	}
	return top + "\n" + panel("Listening", "programs waiting for connections", strings.Join(ls, "\n"), w, lh, false)
}

func (t *fwTab) formView(w, h int) string {
	f := &t.form
	r := f.rule()
	row := func(i int, label, val string) string {
		l := pad(label, 9)
		if f.field == i {
			return styAccent.Bold(true).Render("▌") + styBold.Render(l) + val
		}
		return " " + styMuted.Render(l) + val
	}
	val := func(i int, v, empty string) string {
		if f.typing && f.field == i {
			return f.input.View()
		}
		if v == "" {
			return styMuted.Render(empty)
		}
		return v
	}
	title := "Add a firewall rule"
	if f.edit {
		title = "Change the rule"
	}
	lines := []string{
		row(0, "name", val(0, f.r.Name, "press enter, a few words you will recognise")),
		row(1, "protocol", radio(f.r.Proto == "tcp", "tcp")+"  "+radio(f.r.Proto == "udp", "udp")+"  "+radio(f.r.Proto == "both", "both")),
		row(2, "port", val(2, f.r.Port, "press enter: 22 or a range like 8000-8100")),
		row(3, "from", radio(f.mode == 0, "local network")+"  "+radio(f.mode == 1, "anywhere")+"  "+radio(f.mode == 2, "one address or network")),
	}
	if f.mode == 2 {
		lines = append(lines, row(4, "address", val(4, f.addr, "press enter: 192.168.5.7 or 192.168.5.0/24")))
	}
	lines = append(lines, "", styMuted.Render("as nftables:"))
	if err := r.Validate(); err != nil {
		lines = append(lines, styMuted.Render(err.Error()))
	} else {
		for _, l := range r.Lines() {
			for _, wl := range wrap(l, min(w, 96)-8, "  ") {
				lines = append(lines, "  "+wl)
			}
		}
	}
	if f.mode == 1 {
		lines = append(lines, "", styWarn.Render(glyphWarn)+" anywhere means anyone on the network the machine is on, a café included.")
	}
	if f.err != "" {
		lines = append(lines, "", styBad.Render(f.err))
	}
	lines = append(lines, "", styMuted.Render("A applies: you will be shown what is written, then asked for your password."))
	bw := min(w, 96)
	for i := range lines {
		lines[i] = fit(lines[i], bw-4)
	}
	return lipgloss.Place(w, h, lipgloss.Center, lipgloss.Center, panel(title, "", strings.Join(lines, "\n"), bw, min(len(lines)+2, h), true))
}

func (t *fwTab) View(w, h int) string {
	if t.flow.open {
		return t.flow.view(w, h)
	}
	if t.form.open {
		return t.formView(w, h)
	}
	if t.policy == "" {
		return panel("Firewall", "", styWarn.Render("No firewall file found at "+backend.NftBase+"."), w, 4, true)
	}
	out := t.policyPanel(w)
	bh := h - 3
	if w >= 110 {
		lw := (w - 1) * 60 / 100
		out += "\n" + joinH(1, t.rulesPanel(lw, bh), t.sidePanels(w-lw-1, bh))
	} else {
		out += "\n" + t.rulesPanel(w, bh)
	}
	return out
}

// UsesLeft: this page keeps the Left key for its own values, so Esc takes the focus to the list of
// sections.
func (t *fwTab) UsesLeft() bool { return true }
