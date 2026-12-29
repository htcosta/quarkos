package ui

import (
	"fmt"
	"strings"
	"time"

	tea "github.com/charmbracelet/bubbletea"

	"quarkos/control/internal/backend"
)

type (
	soundLoadMsg struct {
		a        backend.Audio
		headsets []backend.Headset
		err      error
	}
	soundDoneMsg struct {
		text string
		err  error
	}
	soundTickMsg struct{ gen int }
)

// soundRow is one selectable device, or a heading.
type soundRow struct {
	heading string
	node    backend.AudioNode
	sink    bool
}

type soundTab struct {
	a        backend.Audio
	headsets []backend.Headset
	rows     []soundRow
	cur      int
	err      string
	gen      int
	focused  bool
}

func newSound() *soundTab { return &soundTab{} }

func (t *soundTab) Title() string   { return "Sound" }
func (t *soundTab) Capturing() bool { return false }
func (t *soundTab) Init() tea.Cmd   { return t.load() }

func (t *soundTab) load() tea.Cmd {
	return func() tea.Msg {
		a, err := backend.ReadAudio()
		// without pw-dump the page still works, only the call mode switch is missing
		h, _ := backend.ReadHeadsets()
		return soundLoadMsg{a, h, err}
	}
}

func (t *soundTab) tick() tea.Cmd {
	gen := t.gen
	return tea.Tick(2*time.Second, func(time.Time) tea.Msg { return soundTickMsg{gen} })
}

func (t *soundTab) build() {
	var keep int
	if t.cur < len(t.rows) && t.rows[t.cur].heading == "" {
		keep = t.rows[t.cur].node.ID
	}
	t.rows = []soundRow{{heading: "Output"}}
	for _, n := range t.a.Sinks {
		t.rows = append(t.rows, soundRow{node: n, sink: true})
	}
	t.rows = append(t.rows, soundRow{heading: "Input"})
	for _, n := range t.a.Sources {
		t.rows = append(t.rows, soundRow{node: n})
	}
	found := false
	for i, r := range t.rows {
		if r.heading == "" && r.node.ID == keep {
			t.cur, found = i, true
		}
	}
	if !found {
		t.cur = t.firstNode()
	}
}

func (t *soundTab) firstNode() int {
	for i, r := range t.rows {
		if r.heading == "" {
			return i
		}
	}
	return 0
}

func (t *soundTab) step(d int) {
	for i := t.cur + d; i >= 0 && i < len(t.rows); i += d {
		if t.rows[i].heading == "" {
			t.cur = i
			return
		}
	}
}

func (t *soundTab) Update(msg tea.Msg) (tab, tea.Cmd) {
	switch m := msg.(type) {
	case focusMsg:
		t.focused, t.gen = true, m.gen
		return t, tea.Batch(t.load(), t.tick())
	case blurMsg:
		t.focused = false
	case soundTickMsg:
		if t.focused && m.gen == t.gen {
			return t, tea.Batch(t.load(), t.tick())
		}
	case soundLoadMsg:
		if m.err != nil {
			t.err = m.err.Error()
			return t, nil
		}
		t.err, t.a, t.headsets = "", m.a, m.headsets
		t.build()
	case soundDoneMsg:
		cmds := []tea.Cmd{t.load()}
		if m.err != nil {
			cmds = append(cmds, fail(m.err))
		} else if m.text != "" {
			cmds = append(cmds, status(m.text))
		}
		return t, tea.Batch(cmds...)
	case tea.KeyMsg:
		k := m.String()
		if k == "c" && len(t.headsets) > 0 {
			return t, switchCallMode(t.headset())
		}
		if t.cur >= len(t.rows) || t.rows[t.cur].heading != "" {
			return t, nil
		}
		r := t.rows[t.cur]
		switch {
		case isUp(k):
			t.step(-1)
		case isDown(k):
			t.step(1)
		case k == "enter" || k == " ":
			return t, func() tea.Msg {
				kind := map[bool]string{true: "output", false: "input"}[r.sink]
				return soundDoneMsg{text: "Default " + kind + ": " + r.node.Name + " (remembered)", err: backend.SetDefaultAudio(r.node, r.sink)}
			}
		case k == "+" || k == "=" || k == "right" || k == "l":
			return t, func() tea.Msg { return soundDoneMsg{err: backend.AdjustVolume(r.node.ID, 0.05)} }
		case k == "-" || k == "left" || k == "h":
			return t, func() tea.Msg { return soundDoneMsg{err: backend.AdjustVolume(r.node.ID, -0.05)} }
		case k == "m":
			return t, func() tea.Msg { return soundDoneMsg{err: backend.ToggleMute(r.node.ID)} }
		}
	}
	return t, nil
}

// headset is the one the c key switches: the selected device's, else the first
func (t *soundTab) headset() backend.Headset {
	if t.cur < len(t.rows) {
		for _, h := range t.headsets {
			if h.Name == t.rows[t.cur].node.Name {
				return h
			}
		}
	}
	return t.headsets[0]
}

func switchCallMode(h backend.Headset) tea.Cmd {
	return func() tea.Msg {
		text := h.Name + ": music mode, its microphone is off"
		if !h.Call {
			text = h.Name + ": call mode, its microphone is on"
		}
		return soundDoneMsg{text: text, err: backend.SetCallMode(h, !h.Call)}
	}
}

func (t *soundTab) Help() string {
	help := "↑↓ select  ·  enter use as default  ·  ←→ or - + volume  ·  m mute"
	if len(t.headsets) > 0 {
		help += "  ·  c call mode"
	}
	return help
}

func volumeBar(v float64, muted bool) string {
	const width = 20
	n := int(v*width + 0.5)
	if n > width {
		n = width
	}
	full, rest := strings.Repeat("━", n), strings.Repeat("─", width-n)
	if muted {
		return styMuted.Render(full+rest) + styWarn.Render(" muted")
	}
	return styAccent.Render(full) + styMuted.Render(rest) + fmt.Sprintf(" %3d%%", int(v*100+0.5))
}

func (t *soundTab) SelfPaneled() bool { return true }

func (t *soundTab) View(w, h int) string {
	if t.err != "" {
		return panel("Sound", "", lines(styBad.Render(glyphBad+" "+clip(t.err, w-6)), styMuted.Render("WirePlumber has to be running.")), w, 5, true)
	}
	nameW := max(16, w-50)
	var out, in []string
	cur := &out
	for i, r := range t.rows {
		if r.heading != "" {
			if r.heading == "Input" {
				cur = &in
			}
			continue
		}
		dot := "  "
		if r.node.Default {
			dot = styGood.Render(glyphOK + " ")
		}
		name := pad(r.node.Name, nameW)
		if i == t.cur {
			name = styBold.Render(name)
		}
		*cur = append(*cur, marker(i == t.cur)+dot+name+"  "+volumeBar(r.node.Volume, r.node.Muted))
	}
	if len(t.a.Sinks) == 0 && len(t.a.Sources) == 0 {
		return panel("Sound", "", styMuted.Render("No sound devices found."), w, 4, true)
	}
	if len(out) == 0 {
		out = []string{styMuted.Render("no outputs")}
	}
	if len(in) == 0 {
		in = []string{styMuted.Render("no inputs")}
	}
	for _, h := range t.headsets {
		state := "music mode, microphone off  ·  c for call mode"
		if h.Call {
			state = "call mode, mono sound  ·  c for music mode"
		}
		in = append(in, "  "+styMuted.Render(clip(h.Name+": "+state, w-6)))
	}
	oh, ih := len(out)+2, len(in)+2
	return panel("Output", "where sound plays", lines(out...), w, oh, t.onSink()) + "\n" + panel("Input", "microphones", lines(in...), w, ih, !t.onSink())
}

// onSink is true while the selection is in the output list.
func (t *soundTab) onSink() bool {
	return t.cur < len(t.rows) && t.rows[t.cur].sink
}

// UsesLeft: this page keeps the Left key for its own values, so Esc takes the focus to the list of
// sections.
func (t *soundTab) UsesLeft() bool { return true }
