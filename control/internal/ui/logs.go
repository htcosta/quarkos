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
	logLoadMsg struct {
		ps    []backend.Problem
		err   error
		rng   int
		muted []string
	}
	logTickMsg struct{ gen int }
)

var (
	logRanges = []struct{ label, since string }{{"24 hours", "-24h"}, {"7 days", "-7d"}, {"this boot", "boot"}}
	logLevels = []struct {
		label string
		max   int
	}{{"warnings and worse", 4}, {"errors and worse", 3}, {"fatal only", 2}}
	logOrigins = []string{"all", "system", "kernel", "session"}
)

type logTab struct {
	all      []backend.Problem
	muted    map[string]bool
	showMute bool
	rng      int
	lvl      int
	origin   int
	filter   string
	typing   bool
	input    textinput.Model
	cur      listCursor
	err      string
	loaded   bool
	gen      int
	focused  bool
}

func newLogs() *logTab {
	in := textinput.New()
	in.Prompt = "/ "
	return &logTab{muted: map[string]bool{}, input: in}
}

func (t *logTab) Title() string     { return "Logs" }
func (t *logTab) SelfPaneled() bool { return true }
func (t *logTab) Capturing() bool   { return t.typing }
func (t *logTab) Init() tea.Cmd     { return t.load() }

// view is what the list shows: the problems that pass the severity, origin, text filter and mute
// settings.
func (t *logTab) view() []backend.Problem {
	var out []backend.Problem
	f := strings.ToLower(t.filter)
	for _, p := range t.all {
		switch {
		case p.Level > logLevels[t.lvl].max:
		case t.origin > 0 && p.Origin != logOrigins[t.origin]:
		case p.Muted && !t.showMute:
		case f != "" && !strings.Contains(strings.ToLower(p.Source+" "+p.Message), f):
		default:
			out = append(out, p)
		}
	}
	return out
}

// counts gives the number of different problems per level (a message that repeats 90 000 times is
// one), the floods among them, and the muted ones.
func (t *logTab) counts() (fatal, errs, warn, muted, floods int) {
	for _, p := range t.all {
		if p.Muted {
			muted++
			continue
		}
		if p.Flood() {
			floods++
		}
		switch p.LevelName() {
		case "FATAL":
			fatal++
		case "ERR":
			errs++
		default:
			warn++
		}
	}
	return
}

func (t *logTab) Badge() (string, lipgloss.Style) {
	if !t.loaded {
		return "", styMuted
	}
	f, e, w, _, fl := t.counts()
	switch {
	case f > 0:
		return fmt.Sprintf("%d fatal", f), styBad
	case fl > 0:
		return fmt.Sprintf("%d flood", fl), styBad
	case e > 0:
		return fmt.Sprintf("%d err", e), styBad
	case w > 0:
		return fmt.Sprintf("%d warn", w), styWarn
	}
	return "", styMuted
}

func (t *logTab) load() tea.Cmd {
	rng := t.rng
	return func() tea.Msg {
		st := backend.LoadState()
		m := map[string]bool{}
		for _, k := range st.Muted {
			m[k] = true
		}
		ps, err := backend.ReadProblems(logRanges[rng].since, m)
		return logLoadMsg{ps, err, rng, st.Muted}
	}
}

func (t *logTab) tick() tea.Cmd {
	gen := t.gen
	return tea.Tick(30*time.Second, func(time.Time) tea.Msg { return logTickMsg{gen} })
}

func (t *logTab) Update(msg tea.Msg) (tab, tea.Cmd) {
	switch m := msg.(type) {
	case focusMsg:
		t.focused, t.gen = true, m.gen
		return t, tea.Batch(t.load(), t.tick())
	case blurMsg:
		t.focused = false
	case logTickMsg:
		if t.focused && m.gen == t.gen {
			return t, tea.Batch(t.load(), t.tick())
		}
	case logLoadMsg:
		if m.rng != t.rng {
			return t, nil
		}
		t.loaded = true
		if m.err != nil {
			t.err = m.err.Error()
			return t, nil
		}
		t.err, t.all = "", m.ps
		t.muted = map[string]bool{}
		for _, k := range m.muted {
			t.muted[k] = true
		}
		t.cur.clamp(len(t.view()), 8)
	case tea.KeyMsg:
		return t.key(m)
	}
	return t, nil
}

func (t *logTab) key(m tea.KeyMsg) (tab, tea.Cmd) {
	k := m.String()
	if t.typing {
		switch k {
		case "esc":
			t.typing, t.filter = false, ""
			t.input.SetValue("")
		case "enter":
			t.typing = false
			t.filter = strings.TrimSpace(t.input.Value())
		default:
			var c tea.Cmd
			t.input, c = t.input.Update(m)
			t.filter = strings.TrimSpace(t.input.Value())
			t.cur.pos, t.cur.top = 0, 0
			return t, c
		}
		return t, nil
	}
	v := t.view()
	switch {
	case isUp(k):
		t.cur.move(-1, len(v), 8)
	case isDown(k):
		t.cur.move(1, len(v), 8)
	case k == "t":
		t.rng = (t.rng + 1) % len(logRanges)
		t.all, t.loaded = nil, false
		return t, t.load()
	case k == "v":
		t.lvl = (t.lvl + 1) % len(logLevels)
		t.cur.pos, t.cur.top = 0, 0
	case k == "w":
		t.origin = (t.origin + 1) % len(logOrigins)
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
	case k == "M":
		t.showMute = !t.showMute
	case k == "r":
		return t, t.load()
	case k == "x":
		if t.cur.pos >= len(v) {
			return t, nil
		}
		key := v[t.cur.pos].Key
		mute := !t.muted[key]
		for i := range t.all {
			if t.all[i].Key == key {
				t.all[i].Muted = mute
			}
		}
		if mute {
			t.muted[key] = true
		} else {
			delete(t.muted, key)
		}
		return t, func() tea.Msg {
			err := backend.UpdateState(func(s *backend.State) {
				var keep []string
				for _, x := range s.Muted {
					if x != key {
						keep = append(keep, x)
					}
				}
				if mute {
					keep = append(keep, key)
				}
				s.Muted = keep
			})
			if err != nil {
				return statusMsg{text: err.Error(), err: true}
			}
			return nil
		}
	}
	return t, nil
}

func (t *logTab) Help() string {
	if t.typing {
		return "enter keep the filter  ·  esc clear"
	}
	return "↑↓ select  ·  / filter  ·  t time range  ·  v severity  ·  w where from  ·  x mute or unmute  ·  M show muted"
}

func (t *logTab) summaryPanel(w int) string {
	f, e, wn, mu, fl := t.counts()
	line := kv("range", styAccent.Render(logRanges[t.rng].label)) + "   " + styBad.Render(fmt.Sprintf("FATAL %d", f)) + "  " + styBad.Render(fmt.Sprintf("ERR %d", e)) + "  " + styWarn.Render(fmt.Sprintf("WARN %d", wn)) +
		"   " + kv("showing", logLevels[t.lvl].label+", "+logOrigins[t.origin])
	if fl > 0 {
		line += "   " + styBad.Render(fmt.Sprintf(glyphBad+" FLOOD %d", fl))
	}
	if mu > 0 {
		line += "   " + styMuted.Render(fmt.Sprintf("%d muted", mu))
	}
	if t.typing {
		line = t.input.View()
	} else if t.filter != "" {
		line += "   " + kv("filter", styAccent.Render(t.filter))
	}
	return panel("Problems found", styMuted.Render("journal: services, kernel, your session"), fit(line, w-4), w, 3, false)
}

func (t *logTab) listPanel(w, h int) string {
	v := t.view()
	var rows []string
	switch {
	case t.err != "":
		rows = []string{styWarn.Render("The journal could not be read: " + clip(t.err, w-40)), styMuted.Render("Your account needs to be in the wheel or adm group to read it.")}
	case !t.loaded:
		rows = []string{styMuted.Render("reading the journal...")}
	case len(v) == 0:
		rows = []string{styGood.Render("✓ Nothing to show with these settings.")}
	default:
		rows = append(rows, styMuted.Render("   "+pad("level", 7)+pad("n", 6)+pad("from", 17)+pad("last", 13)+"message"))
		s, e := t.cur.window(len(v), max(h-3, 1))
		for i := s; i < e; i++ {
			p := v[i]
			lv := styWarn.Render(pad(p.LevelName(), 7))
			if p.Level <= 3 {
				lv = styBad.Render(pad(p.LevelName(), 7))
			}
			sel := i == t.cur.pos
			src := pad(p.Source, 17)
			msg := p.Message
			if p.Muted {
				msg = styMuted.Render("(muted) " + msg)
			}
			if sel {
				src = styBold.Render(src)
			}
			n := pad(fmt.Sprint(p.Count), 6)
			if p.Flood() {
				n = styBad.Render(n)
			}
			rows = append(rows, fit(marker(sel)+lv+n+src+pad(p.Last.Format("Jan 02 15:04"), 13)+msg, w-4))
		}
	}
	return panel("Grouped", styMuted.Render("same program and message = one row, n = how often"), strings.Join(rows, "\n"), w, h, true)
}

func (t *logTab) detailPanel(w, h int) string {
	v := t.view()
	if t.cur.pos >= len(v) {
		return panel("Selected", "", styMuted.Render("select a problem"), w, h, false)
	}
	p := v[t.cur.pos]
	var lines []string
	lines = append(lines, wrap(p.Message, w-5, "  ")...)
	lines = append(lines, "")
	var ts []string
	for _, x := range p.Times {
		ts = append(ts, x.Format("15:04:05"))
	}
	lines = append(lines, kv("from  ", p.Source+" ("+p.Origin+")")+"   "+kv("seen", fmt.Sprintf("%d times, first %s", p.Count, p.First.Format("Jan 02 15:04"))))
	lines = append(lines, kv("latest", strings.Join(ts, "  ")))
	if p.Flood() {
		lines = append(lines, "", styBad.Render(glyphBad+" A flood: ")+fmt.Sprintf("about %.0f a minute, %s times in all. Something keeps failing in a loop; it hides the other problems in the list, so look at this one first.", p.PerMinute(), thousands(p.Count)))
	}
	if p.Explains != "" {
		lines = append(lines, "", styBold.Render("What it means"))
		lines = append(lines, wrap(p.Explains, w-5, "")...)
	} else {
		lines = append(lines, "", styMuted.Render("No explanation is known for this message; it is shown as the system wrote it."))
	}
	for i := range lines {
		lines[i] = fit(lines[i], w-4)
	}
	return panel("Selected", styMuted.Render("x mutes this pattern"), strings.Join(lines, "\n"), w, h, false)
}

func (t *logTab) View(w, h int) string {
	listH := min(max(len(t.view())+4, 6), (h-3)*55/100)
	return t.summaryPanel(w) + "\n" + t.listPanel(w, listH) + "\n" + t.detailPanel(w, h-3-listH)
}
