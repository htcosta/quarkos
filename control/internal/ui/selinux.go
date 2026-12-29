package ui

import (
	"fmt"
	"path/filepath"
	"strings"
	"time"

	tea "github.com/charmbracelet/bubbletea"
	"github.com/charmbracelet/lipgloss"

	"quarkos/control/internal/backend"
)

type (
	seLoadMsg struct {
		ds       []backend.Denial
		reviewed map[string]bool
		enforce  string
		err      error
		rng      int
	}
	seTickMsg struct{ gen int }
)

var seRanges = []struct{ label, since string }{{"24 hours", "-24h"}, {"7 days", "-7d"}, {"this boot", "boot"}}

type seTab struct {
	ds       []backend.Denial
	reviewed map[string]bool
	enforce  string // "1", "0" or ""
	err      string
	loaded   bool
	rng      int
	cur      listCursor
	gen      int
	focused  bool
}

func newSELinux() *seTab { return &seTab{reviewed: map[string]bool{}} }

func (t *seTab) Title() string     { return "SELinux" }
func (t *seTab) SelfPaneled() bool { return true }
func (t *seTab) Capturing() bool   { return false }
func (t *seTab) Init() tea.Cmd     { return t.load() }

// unseen counts the groups that are neither reviewed nor expected.
func (t *seTab) unseen() int {
	n := 0
	for _, d := range t.ds {
		if _, exp := d.Expected(); !exp && !t.reviewed[d.Key] {
			n++
		}
	}
	return n
}

func (t *seTab) Badge() (string, lipgloss.Style) {
	if !t.loaded {
		return "", styMuted
	}
	if t.enforce == "0" {
		return "permissive", styBad
	}
	if n := t.unseen(); n > 0 {
		return fmt.Sprint(n), styWarn
	}
	return "", styMuted
}

func (t *seTab) load() tea.Cmd {
	rng := t.rng
	return func() tea.Msg {
		ds, err := backend.ReadDenials(seRanges[rng].since)
		st := backend.LoadState()
		return seLoadMsg{ds, st.Reviewed, strings.TrimSpace(readSys("fs/selinux/enforce")), err, rng}
	}
}

func readSys(p string) string { return backend.ReadSys(p) }

func (t *seTab) tick() tea.Cmd {
	gen := t.gen
	return tea.Tick(20*time.Second, func(time.Time) tea.Msg { return seTickMsg{gen} })
}

func (t *seTab) Update(msg tea.Msg) (tab, tea.Cmd) {
	switch m := msg.(type) {
	case focusMsg:
		t.focused, t.gen = true, m.gen
		return t, tea.Batch(t.load(), t.tick())
	case blurMsg:
		t.focused = false
	case seTickMsg:
		if t.focused && m.gen == t.gen {
			return t, tea.Batch(t.load(), t.tick())
		}
	case seLoadMsg:
		if m.rng != t.rng {
			return t, nil // an answer to a range that was changed since
		}
		t.loaded, t.enforce = true, m.enforce
		if m.reviewed != nil {
			t.reviewed = m.reviewed
		}
		if m.err != nil {
			t.err = m.err.Error()
			return t, nil
		}
		t.err, t.ds = "", m.ds
		t.cur.clamp(len(t.ds), 8)
	case tea.KeyMsg:
		return t.key(m.String())
	}
	return t, nil
}

func (t *seTab) key(k string) (tab, tea.Cmd) {
	switch {
	case isUp(k):
		t.cur.move(-1, len(t.ds), 8)
	case isDown(k):
		t.cur.move(1, len(t.ds), 8)
	case k == "t":
		t.rng = (t.rng + 1) % len(seRanges)
		t.ds, t.loaded = nil, false
		return t, t.load()
	case k == "r":
		return t, t.load()
	case k == "i":
		if t.cur.pos >= len(t.ds) {
			return t, nil
		}
		d := t.ds[t.cur.pos]
		t.reviewed[d.Key] = !t.reviewed[d.Key]
		on := t.reviewed[d.Key]
		return t, func() tea.Msg {
			err := backend.UpdateState(func(s *backend.State) {
				if s.Reviewed == nil {
					s.Reviewed = map[string]bool{}
				}
				if on {
					s.Reviewed[d.Key] = true
				} else {
					delete(s.Reviewed, d.Key)
				}
			})
			if err != nil {
				return statusMsg{text: err.Error(), err: true}
			}
			return nil
		}
	}
	return t, nil
}

func (t *seTab) Help() string {
	return "↑↓ select  ·  i mark reviewed  ·  t time range  ·  r refresh"
}

func (t *seTab) modePanel(w int) string {
	var m string
	switch t.enforce {
	case "1":
		m = styGood.Render(glyphOK) + " " + styBold.Render("Enforcing")
	case "0":
		m = styBad.Render(glyphBad+" PERMISSIVE") + styMuted.Render(": denials are logged, nothing is blocked")
	default:
		m = styWarn.Render(glyphWarn + " SELinux is not active")
	}
	total, expected := 0, 0
	for _, d := range t.ds {
		total += d.Count
		if _, exp := d.Expected(); exp {
			expected += d.Count
		}
	}
	line := m + "     " + kv("range", styAccent.Render(seRanges[t.rng].label)+styMuted.Render(" (t)")) + "     " + kv("denials", fmt.Sprintf("%d in %d kinds", total, len(t.ds))+expectedText(expected)) + "     " + kv("not reviewed", fmt.Sprint(t.unseen()))
	return panel("SELinux", styMuted.Render("read only: the mode is never changed from here"), fit(line, w-4), w, 3, false)
}

func (t *seTab) listPanel(w, h int) string {
	var rows []string
	switch {
	case t.err != "":
		rows = []string{styWarn.Render("The journal could not be read: " + clip(t.err, w-40)), styMuted.Render("Your account needs to be in the wheel or adm group to read it.")}
	case !t.loaded:
		rows = []string{styMuted.Render("reading the journal...")}
	case len(t.ds) == 0:
		rows = []string{styGood.Render("✓ No denials in this range.")}
	default:
		rows = append(rows, styMuted.Render("   "+pad("n", 5)+pad("last seen", 13)+pad("program runs as", 20)+pad("tried to", 26)+pad("on", 20)+"status"))
		s, e := t.cur.window(len(t.ds), max(h-3, 1))
		for i := s; i < e; i++ {
			d := t.ds[i]
			sel := i == t.cur.pos
			src := pad(clip(d.Src, 19), 20)
			if sel {
				src = styBold.Render(src)
			}
			status := styWarn.Render("NEW")
			if _, exp := d.Expected(); exp {
				status = styGood.Render("EXPECTED")
			} else if t.reviewed[d.Key] {
				status = styMuted.Render("reviewed")
			}
			if !d.Enforce {
				status += styBad.Render(" permissive")
			}
			rows = append(rows, marker(sel)+pad(fmt.Sprint(d.Count), 5)+pad(d.Last.Format("Jan 02 15:04"), 13)+src+pad(clip(d.Perms+" "+d.Class, 25), 26)+pad(clip(d.Tgt, 19), 20)+status)
		}
	}
	for i := range rows {
		rows[i] = fit(rows[i], w-4)
	}
	return panel("Denials, grouped", styMuted.Render("same program, action and target = one row"), strings.Join(rows, "\n"), w, h, true)
}

func (t *seTab) detailPanel(w, h int) string {
	if t.cur.pos >= len(t.ds) {
		return panel("In plain words", "", styMuted.Render("select a denial"), w, h, false)
	}
	d := t.ds[t.cur.pos]
	var lines []string
	lines = append(lines, styBold.Render("What happened"))
	for _, l := range d.Explain() {
		lines = append(lines, wrap(l, w-5, "")...)
	}
	lines = append(lines, "", styBold.Render("What you can do"), styMuted.Render("Nothing here changes the policy. If a program you need keeps failing, the fix is a change to"), styMuted.Render("the image: note the line below and it can be looked at."))
	lines = append(lines, "", styMuted.Render("raw: ")+d.Raw)
	var out []string
	for _, l := range lines {
		for _, p := range strings.Split(l, "\n") {
			out = append(out, fit(p, w-4))
		}
	}
	_ = filepath.Base
	return panel("In plain words", "", strings.Join(out, "\n"), w, h, false)
}

func (t *seTab) View(w, h int) string {
	listH := min(max(len(t.ds)+4, 6), (h-3)/2)
	return t.modePanel(w) + "\n" + t.listPanel(w, listH) + "\n" + t.detailPanel(w, h-3-listH)
}
