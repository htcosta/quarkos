package ui

import (
	"fmt"
	"sort"
	"strings"
	"sync"
	"time"

	tea "github.com/charmbracelet/bubbletea"
	"github.com/charmbracelet/lipgloss"

	"quarkos/control/internal/backend"
)

type scrMode int

const (
	scrList scrMode = iota
	scrModePick
	scrScalePick
	scrLayoutPick
	scrConfirm
	scrConfirmForget
)

// confirmSeconds is how long a changed screen setting stays before it is reverted unless it is
// kept.
const confirmSeconds = 10

type (
	scrLoadMsg struct {
		outs   []backend.Output
		bright map[string]brightInfo
		mirSrc string
		mirDst string
		mirOn  bool
		err    error
	}
	scrAppliedMsg struct {
		what string
		undo func() error
		err  error
	}
	scrFinishedMsg struct {
		text string
		err  error
	}
	scrTickMsg struct{ id int }
)

// scrRow is one line of the list: a connected screen, or one that is remembered but not plugged in.
type scrRow struct {
	out       *backend.Output
	id        string
	setting   backend.DisplaySetting
	connected bool
}

// brightInfo is the brightness of one screen: a laptop panel through its backlight, an external
// monitor through DDC/CI. why says what is wrong when it is not known.
type brightInfo struct {
	percent int
	ok      bool
	why     string
}

// layoutChoice is one line of the layout list: put this screen next to another one, show another
// one on it (mirror), use it alone, or stop mirroring.
type layoutChoice struct {
	label string
	kind  string // extend, mirror, only, stop
	side  backend.Side
	ref   backend.Output
}

type screensTab struct {
	outs    []backend.Output
	rows    []scrRow
	cur     listCursor
	mode    scrMode
	err     string
	seeded  bool
	focused bool
	w, h    int

	// pickers
	pick    listCursor
	modes   []backend.Mode
	scales  []backend.ScaleChoice
	layouts []layoutChoice
	target  backend.Output // the screen being changed
	bright  map[string]brightInfo
	mirSrc  string
	mirDst  string
	mirOn   bool
	pending string // what the confirm dialog is about
	undo    func() error
	left    int
	timerID int
}

func newScreens() *screensTab { return &screensTab{} }

func (t *screensTab) Title() string   { return "Displays" }
func (t *screensTab) Capturing() bool { return t.mode != scrList }
func (t *screensTab) Init() tea.Cmd   { return t.load() }

func (t *screensTab) load() tea.Cmd {
	return func() tea.Msg {
		outs, err := backend.ListOutputs()
		bright := map[string]brightInfo{}
		var mu sync.Mutex
		var wg sync.WaitGroup
		for _, o := range outs {
			if !o.Active {
				continue
			}
			wg.Add(1)
			go func(o backend.Output) {
				defer wg.Done()
				var bi brightInfo
				if backend.IsInternalOutput(o.Name) {
					if b, ok := backend.ReadBrightness(); ok {
						bi = brightInfo{percent: b.Percent, ok: true}
					} else {
						bi.why = "this panel has no backlight to set"
					}
				} else if p, e := backend.ReadDDCBrightness(o.Name); e == nil {
					bi = brightInfo{percent: p, ok: true}
				} else {
					bi.why = e.Error()
				}
				mu.Lock()
				bright[o.Name] = bi
				mu.Unlock()
			}(o)
		}
		wg.Wait()
		src, dst, on := backend.MirrorState()
		return scrLoadMsg{outs, bright, src, dst, on, err}
	}
}

func (t *screensTab) buildRows() {
	t.rows = t.rows[:0]
	seen := map[string]bool{}
	for i := range t.outs {
		o := &t.outs[i]
		seen[o.ID()] = true
		t.rows = append(t.rows, scrRow{out: o, id: o.ID(), connected: true})
	}
	var rest []string
	remembered := backend.LoadState().Displays
	for id := range remembered {
		if !seen[id] {
			rest = append(rest, id)
		}
	}
	sort.Strings(rest)
	for _, id := range rest {
		t.rows = append(t.rows, scrRow{id: id, setting: remembered[id]})
	}
}

func (t *screensTab) selected() (scrRow, bool) {
	if t.cur.pos < 0 || t.cur.pos >= len(t.rows) {
		return scrRow{}, false
	}
	return t.rows[t.cur.pos], true
}

func (t *screensTab) Update(msg tea.Msg) (tab, tea.Cmd) {
	switch m := msg.(type) {
	case focusMsg:
		t.focused = true
		return t, t.load()
	case blurMsg:
		t.focused = false
		return t, nil
	case scrLoadMsg:
		if m.err != nil {
			t.err = m.err.Error()
			return t, nil
		}
		t.err = ""
		t.outs, t.bright, t.mirSrc, t.mirDst, t.mirOn = m.outs, m.bright, m.mirSrc, m.mirDst, m.mirOn
		t.buildRows()
		var cmds []tea.Cmd
		if !t.seeded {
			// every screen seen for the first time is remembered as it is, so it comes back the same next
			// time
			t.seeded = true
			known := backend.LoadState().Displays
			for _, o := range t.outs {
				if _, ok := known[o.ID()]; !ok && o.ID() != "" {
					outs := t.outs
					cmds = append(cmds, func() tea.Msg {
						if err := backend.RememberDisplays(outs); err != nil {
							return statusMsg{text: "Could not remember the screens: " + err.Error(), err: true}
						}
						return nil
					})
					break
				}
			}
		}
		return t, tea.Batch(cmds...)
	case scrAppliedMsg:
		if m.err != nil {
			return t, tea.Batch(fail(m.err), t.load())
		}
		t.mode, t.pending, t.undo, t.left = scrConfirm, m.what, m.undo, confirmSeconds
		t.timerID++
		return t, tea.Batch(t.load(), t.countdown())
	case scrTickMsg:
		if t.mode != scrConfirm || m.id != t.timerID {
			return t, nil
		}
		t.left--
		if t.left <= 0 {
			return t, t.revert("Screen setting reverted")
		}
		return t, t.countdown()
	case scrFinishedMsg:
		t.mode = scrList
		cmds := []tea.Cmd{t.load()}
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

func (t *screensTab) countdown() tea.Cmd {
	id := t.timerID
	return tea.Tick(time.Second, func(time.Time) tea.Msg { return scrTickMsg{id} })
}

func (t *screensTab) keep() tea.Cmd {
	t.timerID++
	t.mode = scrList
	return func() tea.Msg {
		outs, err := backend.ListOutputs()
		if err == nil {
			err = backend.RememberDisplays(outs)
		}
		// a mirror that is kept comes back at the next session, and so does the absence of one
		if err == nil {
			src, dst, on := backend.MirrorState()
			err = backend.RememberMirror(outs, src, dst, on)
		}
		return scrFinishedMsg{text: "Saved: the screens come back like this every time", err: err}
	}
}

func (t *screensTab) revert(text string) tea.Cmd {
	undo := t.undo
	t.timerID++
	t.mode = scrList
	return func() tea.Msg {
		var err error
		if undo != nil {
			err = undo()
		}
		return scrFinishedMsg{text: text, err: err}
	}
}

// apply runs do, then asks to keep the result; undo puts the old setting back.
func (t *screensTab) apply(what string, do, undo func() error) tea.Cmd {
	return func() tea.Msg { return scrAppliedMsg{what: what, undo: undo, err: do()} }
}

func (t *screensTab) activeCount() int {
	n := 0
	for _, o := range t.outs {
		if o.Active {
			n++
		}
	}
	return n
}

func (t *screensTab) key(m tea.KeyMsg) (tab, tea.Cmd) {
	k := m.String()
	switch t.mode {
	case scrConfirm:
		switch k {
		case "y", "enter":
			return t, t.keep()
		case "n", "esc":
			return t, t.revert("Reverted")
		}
		return t, nil
	case scrConfirmForget:
		t.mode = scrList
		if k == "y" {
			r, ok := t.selected()
			if ok {
				return t, func() tea.Msg {
					return scrFinishedMsg{text: "Forgot " + r.setting.Label, err: backend.ForgetDisplay(r.id)}
				}
			}
		}
		return t, nil
	case scrModePick:
		vis := t.h - 4
		switch {
		case k == "esc":
			t.mode = scrList
		case isUp(k):
			t.pick.move(-1, len(t.modes), vis)
		case isDown(k):
			t.pick.move(1, len(t.modes), vis)
		case k == "enter":
			t.mode = scrList
			o, mode := t.target, t.modes[t.pick.pos]
			prev := o.CurrentMode
			set := func(m backend.Mode) func() error {
				return func() error {
					return backend.Resize(o.Name, func() error { return backend.SetOutputMode(o.Name, m) })
				}
			}
			undo := func() error {
				if prev == nil {
					return nil
				}
				return set(*prev)()
			}
			return t, t.apply("Resolution "+mode.Label(), set(mode), undo)
		}
		return t, nil
	case scrScalePick:
		vis := t.h - 4
		switch {
		case k == "esc":
			t.mode = scrList
		case isUp(k):
			t.pick.move(-1, len(t.scales), vis)
		case isDown(k):
			t.pick.move(1, len(t.scales), vis)
		case k == "enter":
			t.mode = scrList
			o, sc := t.target, t.scales[t.pick.pos]
			prev := o.Scale
			set := func(s float64) func() error {
				return func() error {
					return backend.Resize(o.Name, func() error { return backend.SetOutputScale(o.Name, s) })
				}
			}
			return t, t.apply("Scale "+sc.Percent(), set(sc.Scale), set(prev))
		}
		return t, nil
	case scrLayoutPick:
		vis := t.h - 4
		switch {
		case k == "esc":
			t.mode = scrList
		case isUp(k):
			t.pick.move(-1, len(t.layouts), vis)
		case isDown(k):
			t.pick.move(1, len(t.layouts), vis)
		case k == "enter":
			t.mode = scrList
			return t, t.applyLayout(t.target, t.layouts[t.pick.pos])
		}
		return t, nil
	}

	vis := max(t.h-12, 3)
	switch {
	case k == "+" || k == "=" || k == "-":
		delta := 5
		if k == "-" {
			delta = -5
		}
		r, ok := t.selected()
		if !ok || !r.connected || !r.out.Active {
			return t, fail(fmt.Errorf("select a screen that is on"))
		}
		name := r.out.Name
		if bi := t.bright[name]; !bi.ok {
			return t, fail(fmt.Errorf("%s: %s", name, bi.why))
		}
		return t, func() tea.Msg {
			if backend.IsInternalOutput(name) {
				return scrFinishedMsg{err: backend.StepBrightness(delta)}
			}
			_, err := backend.StepDDCBrightness(name, delta)
			return scrFinishedMsg{err: err}
		}
	case isUp(k):
		t.cur.move(-1, len(t.rows), vis)
	case isDown(k):
		t.cur.move(1, len(t.rows), vis)
	case k == "r":
		return t, t.load()
	}
	r, ok := t.selected()
	if !ok {
		return t, nil
	}
	if !r.connected {
		if k == "f" {
			t.mode = scrConfirmForget
		}
		return t, nil
	}
	o := *r.out
	switch k {
	case "e", "enter":
		if o.Active && t.activeCount() <= 1 {
			return t, fail(fmt.Errorf("%s is the only screen in use; it cannot be switched off", o.Name))
		}
		on, prev := !o.Active, backend.Positions(t.outs)
		return t, t.apply(map[bool]string{true: "Screen on", false: "Screen off"}[on],
			func() error { return backend.Switch(o.Name, on) },
			func() error {
				if err := backend.SetOutputEnabled(o.Name, !on); err != nil {
					return err
				}
				return backend.SetPositions(prev)
			})
	case "s":
		if !o.Active || o.CurrentMode == nil {
			return t, fail(fmt.Errorf("%s is off", o.Name))
		}
		t.target, t.scales, t.mode = o, backend.ScaleChoices(o), scrScalePick
		t.pick = listCursor{}
		for i, sc := range t.scales {
			if sc.Scale == o.Scale {
				t.pick.pos = i
			}
		}
	case "t":
		if !o.Active {
			return t, fail(fmt.Errorf("%s is off", o.Name))
		}
		next := backend.NextTransform(o.Transform)
		prev := o.Transform
		if prev == "" {
			prev = "normal"
		}
		set := func(tr string) func() error {
			return func() error {
				return backend.Resize(o.Name, func() error { return backend.SetOutputTransform(o.Name, tr) })
			}
		}
		return t, t.apply("Rotation "+next, set(next), set(prev))
	case "m":
		if !o.Active || len(o.Modes) == 0 {
			return t, fail(fmt.Errorf("%s is off", o.Name))
		}
		t.target, t.modes, t.mode = o, o.Modes, scrModePick
		t.pick = listCursor{}
		for i, md := range o.Modes {
			if o.CurrentMode != nil && md == *o.CurrentMode {
				t.pick.pos = i
			}
		}
	case "l", "p":
		if !o.Active {
			return t, fail(fmt.Errorf("%s is off", o.Name))
		}
		t.layouts = t.layoutChoices(o)
		if len(t.layouts) == 0 {
			return t, fail(fmt.Errorf("there is no other screen to arrange %s with", o.Name))
		}
		t.target, t.mode, t.pick = o, scrLayoutPick, listCursor{}
	}
	return t, nil
}

// layoutChoices lists what can be done with the arrangement from the point of view of the screen o:
// extend the desktop onto it from each side of another screen, show another screen on it (mirror),
// use it alone, or stop a mirror that runs.
func (t *screensTab) layoutChoices(o backend.Output) []layoutChoice {
	var out []layoutChoice
	var others []backend.Output
	for _, ref := range t.outs {
		if ref.Name != o.Name && ref.Active {
			others = append(others, ref)
		}
	}
	for _, ref := range others {
		for _, side := range []backend.Side{backend.RightOf, backend.LeftOf, backend.Above, backend.Below} {
			out = append(out, layoutChoice{label: fmt.Sprintf("Extend: %s %s %s", o.Name, side, ref.Label()), kind: "extend", side: side, ref: ref})
		}
	}
	for _, ref := range others {
		out = append(out, layoutChoice{label: fmt.Sprintf("Mirror: show %s on %s", ref.Label(), o.Name), kind: "mirror", ref: ref})
	}
	if len(others) > 0 {
		out = append(out, layoutChoice{label: "Only " + o.Label() + ": switch the others off", kind: "only"})
	}
	if t.mirOn {
		out = append(out, layoutChoice{label: fmt.Sprintf("Stop mirroring (%s is shown on %s)", t.mirSrc, t.mirDst), kind: "stop"})
	}
	return out
}

// applyLayout runs one entry of the layout list, as a change that is kept or reverted like any
// other.
func (t *screensTab) applyLayout(o backend.Output, c layoutChoice) tea.Cmd {
	wasOn, wasSrc, wasDst := t.mirOn, t.mirSrc, t.mirDst
	restoreMirror := func() error {
		if wasOn {
			return backend.StartMirror(wasSrc, wasDst)
		}
		return backend.StopMirror()
	}
	switch c.kind {
	case "extend":
		prev, next := backend.Positions(t.outs), backend.Arrange(t.outs, o.Name, c.ref.Name, c.side)
		return t.apply("Layout: "+c.label, func() error {
			if err := backend.StopMirror(); err != nil {
				return err
			}
			return backend.SetPositions(next)
		}, func() error {
			if err := backend.SetPositions(prev); err != nil {
				return err
			}
			return restoreMirror()
		})
	case "mirror":
		return t.apply("Mirror of "+c.ref.Name+" on "+o.Name, func() error { return backend.StartMirror(c.ref.Name, o.Name) }, restoreMirror)
	case "stop":
		return t.apply("Stop mirroring", func() error { return backend.StopMirror() }, restoreMirror)
	default: // only
		var others []string
		for _, x := range t.outs {
			if x.Name != o.Name && x.Active {
				others = append(others, x.Name)
			}
		}
		return t.apply("Only "+o.Name, func() error {
			if err := backend.StopMirror(); err != nil {
				return err
			}
			for _, n := range others {
				if err := backend.SetOutputEnabled(n, false); err != nil {
					return err
				}
			}
			return nil
		}, func() error {
			for _, n := range others {
				if err := backend.SetOutputEnabled(n, true); err != nil {
					return err
				}
			}
			return restoreMirror()
		})
	}
}

func (t *screensTab) Help() string {
	switch t.mode {
	case scrConfirm:
		return "y keep this setting  ·  n revert now  ·  otherwise it reverts by itself"
	case scrModePick, scrScalePick, scrLayoutPick:
		return "↑↓ select  ·  enter apply  ·  esc cancel"
	case scrConfirmForget:
		return "y forget  ·  any other key cancels"
	}
	return "↑↓ select  ·  enter actions  ·  e on/off  ·  m resolution  ·  s scale  ·  l position (left, right, above, below, mirror)  ·  t rotate  ·  + - brightness  ·  f forget  ·  r refresh"
}

func modeText(o backend.Output) string {
	if !o.Active || o.CurrentMode == nil {
		return "off"
	}
	return fmt.Sprintf("%dx%d @%.0fHz", o.CurrentMode.Width, o.CurrentMode.Height, o.CurrentMode.Hz())
}

func (t *screensTab) SelfPaneled() bool { return true }

func (t *screensTab) dialog(title string, body []string, w, h int) string {
	bw := min(w, 70)
	return lipgloss.Place(w, h, lipgloss.Center, lipgloss.Center, panel(title, "", strings.Join(body, "\n"), bw, len(body)+2, true))
}

func (t *screensTab) View(w, h int) string {
	t.w, t.h = w, h
	switch t.mode {
	case scrConfirm:
		return t.dialog("Keep "+t.pending+"?", []string{
			fmt.Sprintf("Reverting in %d seconds if there is nothing to see or you do not answer.", t.left),
			styWarn.Render(strings.Repeat("█", t.left)) + styMuted.Render(strings.Repeat("░", max(confirmSeconds-t.left, 0))), "",
			question(styBold.Render("y") + " keep   " + styBold.Render("n") + " revert")}, w, h)
	case scrConfirmForget:
		r, _ := t.selected()
		return t.dialog("Forget "+r.setting.Label+"?", []string{"Its saved settings are deleted; it is set up from scratch when plugged in."}, w, h)
	case scrModePick:
		var out []string
		s, e := t.pick.window(len(t.modes), max(h-4, 3))
		for i := s; i < e; i++ {
			line := t.modes[i].Label()
			if t.target.CurrentMode != nil && t.modes[i] == *t.target.CurrentMode {
				line += styMuted.Render("   current")
			}
			out = append(out, marker(i == t.pick.pos)+line)
		}
		return panel("Resolution for "+t.target.Label(), "", strings.Join(out, "\n"), w, min(len(out)+2, h), true)
	case scrScalePick:
		var out []string
		s, e := t.pick.window(len(t.scales), max(h-4, 3))
		for i := s; i < e; i++ {
			sc := t.scales[i]
			line := pad(sc.Percent(), 7) + styMuted.Render(fmt.Sprintf("room for %d x %d", sc.Width, sc.Height))
			if sc.Scale == t.target.Scale {
				line += styMuted.Render("   current")
			}
			out = append(out, marker(i == t.pick.pos)+line)
		}
		return panel("Scale of "+t.target.Label(), "bigger = larger text and less room", strings.Join(out, "\n"), w, min(len(out)+2, h), true)
	case scrLayoutPick:
		var out []string
		s, e := t.pick.window(len(t.layouts), max(h-4, 3))
		for i := s; i < e; i++ {
			out = append(out, marker(i == t.pick.pos)+t.layouts[i].label)
		}
		return panel("Layout for "+t.target.Label(), "extend or mirror", strings.Join(out, "\n"), w, min(len(out)+2, h), true)
	}
	if t.err != "" {
		return panel("Displays", "", styBad.Render(glyphBad+" "+clip(t.err, w-6)), w, 4, true)
	}
	if len(t.rows) == 0 {
		return panel("Displays", "", styMuted.Render("No screens reported by niri (is this a desktop session?)"), w, 4, true)
	}
	sel, _ := t.selected()
	selName := ""
	if sel.connected {
		selName = sel.out.Name
	}
	var out []string
	// the arrangement, to scale
	archH := min(max(h/3, 6), 12)
	out = append(out, panel("Arrangement", "drawn to scale", strings.Join(arrangement(t.outs, selName, w-4, archH-2), "\n"), w, archH, false))
	// the list
	listH := min(len(t.rows)+2, max(h-archH-9, 4))
	var rows []string
	s, e := t.cur.window(len(t.rows), listH-2)
	for i := s; i < e; i++ {
		r := t.rows[i]
		selRow := i == t.cur.pos
		if r.connected {
			o := r.out
			dot := styMuted.Render(glyphNote + " ")
			if o.Active {
				dot = styGood.Render(glyphOK + " ")
			}
			label := pad(o.Label(), max(16, w-60))
			if selRow {
				label = styBold.Render(label)
			}
			tr := o.Transform
			if tr == "" {
				tr = "normal"
			}
			line := marker(selRow) + dot + label + "  " + styMuted.Render("off")
			if o.Active {
				line = marker(selRow) + dot + label + "  " + pad(modeText(*o), 17) + pad(fmt.Sprintf("%gx", o.Scale), 7) + pad(tr, 8) + fmt.Sprintf("%d,%d", o.Rect.X, o.Rect.Y)
			}
			rows = append(rows, line)
		} else {
			rows = append(rows, marker(selRow)+styMuted.Render("  "+pad(r.setting.Label, max(16, w-60))+"  remembered, not connected"))
		}
	}
	out = append(out, panel("Screens", fmt.Sprintf("%d connected", len(t.outs)), strings.Join(rows, "\n"), w, listH, true))
	// what the selected screen has, and the brightness
	var det []string
	switch {
	case !sel.connected:
		det = append(det, styMuted.Render("Not plugged in; its settings are applied the moment it is. f forgets it."))
	case sel.out.Active:
		o := sel.out
		det = append(det, kv("name    ", o.Name+"   "+styMuted.Render(o.ID())), kv("modes   ", fmt.Sprintf("%d available, m picks one", len(o.Modes))),
			styMuted.Render("changes are saved and restored whenever this screen is connected"))
	default:
		det = append(det, styMuted.Render("This screen is off. e turns it on."))
	}
	if sel.connected && sel.out.Active {
		if bi, ok := t.bright[sel.out.Name]; ok && bi.ok {
			what := "backlight"
			if !backend.IsInternalOutput(sel.out.Name) {
				what = "brightness"
			}
			det = append(det, kv(pad(what, 10), meterStyled(float64(bi.percent), 20, styAccent)+fmt.Sprintf(" %d%%", bi.percent)+styMuted.Render("   + - change")))
		} else if ok {
			det = append(det, kv(pad("brightness", 10), styMuted.Render(clip(bi.why+": use the buttons of the monitor", w-20))))
		}
	}
	if t.mirOn {
		det = append(det, kv(pad("mirror", 10), fmt.Sprintf("%s is shown on %s", t.mirSrc, t.mirDst)+styMuted.Render("   l changes it")))
	}
	detH := min(len(det)+2, h-archH-listH)
	if detH >= 3 {
		out = append(out, panel("Selected", "", strings.Join(det, "\n"), w, detH, false))
	}
	return strings.Join(out, "\n")
}
