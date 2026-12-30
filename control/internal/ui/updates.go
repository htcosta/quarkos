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
	updLoadMsg struct {
		os    backend.OSStatus
		have  bool
		notes string
	}
	updMiseMsg struct {
		tools []backend.MiseTool
		err   error
	}
	updUserDoneMsg struct{ err error }
	updTickMsg     struct{ gen int }
)

type updTab struct {
	os       backend.OSStatus
	haveOS   bool
	tools    []backend.MiseTool
	miseErr  string
	checking bool // mise outdated is running
	haveMise bool
	cur      listCursor
	focus    int // 0 the image, 1 the tools
	flow     adminFlow
	gen      int
	focused  bool
	notes    string // what is new in the staged or available image ("" when unknown)
	showNote bool   // the notes replace the image panel
	noteTop  int    // first line of the notes that is shown
}

func newUpdates() *updTab { return &updTab{} }

func (t *updTab) Title() string     { return "Updates" }
func (t *updTab) SelfPaneled() bool { return true }
func (t *updTab) Panels() int       { return 2 }
func (t *updTab) PanelIndex() int   { return t.focus }
func (t *updTab) Crumb() string {
	if t.focus == 1 {
		return "Tools"
	}
	return "The image"
}
func (t *updTab) Capturing() bool { return t.flow.open || t.showNote }
func (t *updTab) Init() tea.Cmd   { return t.loadOS() }

func (t *updTab) Badge() (string, lipgloss.Style) {
	n, _ := t.counts()
	switch {
	case t.haveOS && t.os.Update == "available":
		return "image!", styWarn
	case t.haveOS && t.os.Update == "staged":
		return "restart", styWarn
	case n > 0:
		return fmt.Sprint(n), lipgloss.NewStyle().Foreground(lipgloss.Color("4"))
	}
	return "", styMuted
}

// counts is how many of the tools are behind and how many are not installed at all
func (t *updTab) counts() (behind, missing int) {
	for _, x := range t.tools {
		if x.Missing {
			missing++
		} else {
			behind++
		}
	}
	return behind, missing
}

func (t *updTab) loadOS() tea.Cmd {
	return func() tea.Msg {
		s, ok := backend.ReadOSStatus()
		n, _ := backend.ReadOSNotes()
		if s.Update == "stale" {
			n = "" // about the image that waited before the restart
		}
		return updLoadMsg{s, ok, n}
	}
}

func (t *updTab) loadMise() tea.Cmd {
	t.checking = true
	return func() tea.Msg {
		ts, err := backend.MiseOutdated()
		return updMiseMsg{ts, err}
	}
}

func (t *updTab) tick() tea.Cmd {
	gen := t.gen
	return tea.Tick(30*time.Second, func(time.Time) tea.Msg { return updTickMsg{gen} })
}

// runInTerminal runs a user command with the interface suspended, so its output and questions are
// visible, and waits for Enter.
func runInTerminal(script string) tea.Cmd {
	c := exec.Command("sh", "-c", script+`; echo; printf 'Press Enter to go back to quarkos-control... '; read _`)
	return tea.ExecProcess(c, func(err error) tea.Msg { return updUserDoneMsg{err} })
}

func (t *updTab) Update(msg tea.Msg) (tab, tea.Cmd) {
	switch m := msg.(type) {
	case focusMsg:
		t.focused, t.gen = true, m.gen
		cmds := []tea.Cmd{t.loadOS(), t.tick()}
		if !t.haveMise && !t.checking {
			cmds = append(cmds, t.loadMise())
		}
		return t, tea.Batch(cmds...)
	case blurMsg:
		t.focused = false
	case updTickMsg:
		if t.focused && m.gen == t.gen {
			return t, tea.Batch(t.loadOS(), t.tick())
		}
	case updLoadMsg:
		t.os, t.haveOS, t.notes = m.os, m.have, m.notes
		if t.notes == "" {
			t.showNote = false
		}
	case updMiseMsg:
		t.checking, t.haveMise = false, true
		if m.err != nil {
			t.miseErr = m.err.Error()
			return t, nil
		}
		t.miseErr, t.tools = "", m.tools
		t.cur.clamp(len(t.tools), 8)
	case updUserDoneMsg:
		cmds := []tea.Cmd{t.loadMise(), t.loadOS()}
		if m.err != nil {
			cmds = append(cmds, fail(m.err))
		}
		return t, tea.Batch(cmds...)
	case adminDoneMsg:
		if m.owner != "updates" {
			return t, nil
		}
		t.flow.close()
		if m.err != nil {
			return t, tea.Batch(t.loadOS(), fail(fmt.Errorf("it did not finish: %v", m.err)))
		}
		return t, tea.Batch(t.loadOS(), status("Done."))
	case tea.KeyMsg:
		return t.key(m.String())
	}
	return t, nil
}

func (t *updTab) key(k string) (tab, tea.Cmd) {
	if t.flow.open {
		return t, t.flow.key(k)
	}
	if t.showNote {
		switch {
		case k == "esc" || k == "n" || k == "q":
			t.showNote = false
		case isUp(k):
			t.noteTop = max(t.noteTop-1, 0)
		case isDown(k):
			t.noteTop++
		case k == "pgup":
			t.noteTop = max(t.noteTop-8, 0)
		case k == "pgdown":
			t.noteTop += 8
		}
		return t, nil
	}
	switch k {
	case "tab", "shift+tab":
		t.focus = 1 - t.focus
		return t, nil
	}
	if t.focus == 0 {
		var st backend.AdminStep
		switch k {
		case "n":
			if t.notes != "" {
				t.showNote, t.noteTop = true, 0
			}
			return t, nil
		case "c":
			st = backend.AdminStep{Title: "Look for a newer quarkos image", Body: "systemctl start quarkos-os-status.service\n", Script: "systemctl start quarkos-os-status.service\n"}
		case "u":
			st = backend.AdminStep{Title: "Download the newer image and stage it (it is used from the next restart)", Body: "bootc upgrade\n", Script: "bootc upgrade\n"}
		case "R":
			st = backend.AdminStep{Title: "Restart the computer now (the staged image, if there is one, becomes the running system)", Body: "systemctl reboot\n", Script: "systemctl reboot\n"}
		case "B":
			st = backend.AdminStep{Title: "Make the previous image the one that starts next time", Body: "bootc rollback\n", Script: "bootc rollback\n"}
		default:
			return t, nil
		}
		t.flow.ask("updates", []backend.AdminStep{st})
		return t, nil
	}
	switch {
	case isUp(k):
		t.cur.move(-1, len(t.tools), 8)
	case isDown(k):
		t.cur.move(1, len(t.tools), 8)
	case k == "r":
		return t, t.loadMise()
	case k == "l":
		return t, runInTerminal("quarkos tools lock --bump")
	case k == "i":
		return t, runInTerminal("mise install")
	}
	return t, nil
}

func (t *updTab) Help() string {
	if t.flow.open {
		return "enter ask for the password  ·  esc cancel"
	}
	if t.showNote {
		return "↑↓ scroll  ·  pgup pgdn page  ·  esc back"
	}
	if t.focus == 0 {
		h := "c check now  ·  u download and stage  ·  m more  ·  R restart  ·  B roll back  ·  tab mise tools"
		if t.notes != "" {
			h = "n what is new  ·  " + h
		}
		return h
	}
	return "↑↓ select  ·  l move the lock to the newest allowed  ·  i install  ·  r refresh  ·  tab the image"
}

// notesPanel shows what is new in the downloaded or available image, a screenful at a time.
func (t *updTab) notesPanel(w, h int) string {
	var lines []string
	for _, l := range strings.Split(strings.TrimRight(t.notes, "\n"), "\n") {
		lines = append(lines, wrap(l, w-6, "  ")...)
		if strings.TrimSpace(l) == "" {
			lines = append(lines, "")
		}
	}
	room := max(h-2, 1)
	t.noteTop = min(t.noteTop, max(len(lines)-room, 0))
	end := min(t.noteTop+room, len(lines))
	shown := lines[t.noteTop:end]
	for i := range shown {
		shown[i] = fit(shown[i], w-4)
	}
	ver := "the newer image"
	if t.os.StagedVersion != "" {
		ver = t.os.StagedVersion
	}
	more := ""
	if end < len(lines) {
		more = fmt.Sprintf("%d more lines", len(lines)-end)
	}
	return panel("What is new in "+ver, styMuted.Render(more), strings.Join(shown, "\n"), w, h, true)
}

func (t *updTab) imagePanel(w, h int) string {
	if t.showNote {
		return t.notesPanel(w, h)
	}
	var lines []string
	if !t.haveOS {
		lines = []string{styMuted.Render(glyphNote + " never checked. c asks now (it needs the administrator)."),
			styMuted.Render("A check also runs by itself a few minutes after boot, then daily.")}
	} else {
		s := t.os
		var state string
		switch s.Update {
		case "none":
			state = styGood.Render("✓ Up to date")
		case "available":
			why := "   u downloads it"
			switch {
			case s.StageNote == "metered":
				why = "   not downloaded by itself: metered connection. u downloads it"
			case s.StageNote == "failed":
				why = "   the automatic download failed. u tries again"
			case s.Stage == "off":
				why = "   automatic download is off. u downloads it"
			}
			state = styWarn.Render(glyphWarn+" A newer image is available") + styMuted.Render(why)
		case "staged":
			ver := ""
			if s.StagedVersion != "" {
				ver = " (" + s.StagedVersion + ")"
			}
			state = styWarn.Render(glyphWarn+" A newer image is downloaded"+ver) + styMuted.Render("   it is used after the next restart (R restarts now)")
		case "stale":
			state = styMuted.Render(glyphNote + " Not checked since this start   c asks now")
		default:
			state = styWarn.Render(glyphWarn+" The last check did not get an answer") + styMuted.Render(" (no network, or no registry)")
		}
		ago := "never"
		if !s.Checked.IsZero() {
			ago = backend.Ago(s.Checked, time.Now())
		}
		lines = []string{state + "    " + kv("checked", ago)}
		img := s.Image
		if img == "" {
			img = "-"
		}
		lines = append(lines, kv("follows ", img), kv("version ", dash(s.Version)+"   "+styMuted.Render("built "+dash(s.Built))))
		if strings.HasPrefix(s.Image, "localhost/") || strings.Contains(s.Image, "containers-storage") {
			lines = append(lines, styWarn.Render(glyphWarn)+" This system follows an image on this machine, not a registry, so no update can be found.")
		}
	}
	if t.notes != "" {
		lines = append(lines, styBold.Render("n")+" shows what is new in it")
	}
	auto := "A newer image is downloaded by itself (daily, never on a metered connection) and only used after a restart. Nothing restarts the computer."
	if t.haveOS && t.os.Stage == "off" {
		auto = "Automatic download is off (stage=off in /etc/quarkos/updates.conf): an update is downloaded when you ask (u) and used after a restart (R)."
	}
	lines = append(lines, "", styMuted.Render(auto), styMuted.Render("B makes the previous image the next boot, if the new one misbehaves."))
	for i := range lines {
		lines[i] = fit(lines[i], w-4)
	}
	return panel("quarkos (the system image)", styMuted.Render("bootc, administrator"), strings.Join(lines, "\n"), w, h, t.focus == 0)
}

func (t *updTab) toolsPanel(w, h int) string {
	var rows []string
	switch {
	case t.checking && !t.haveMise:
		rows = []string{styMuted.Render("asking the tool registries... (a few seconds)")}
	case t.miseErr != "":
		rows = []string{styBad.Render(glyphBad + " " + clip(t.miseErr, w-6)), styMuted.Render("Is mise installed? Run: mise install")}
	case len(t.tools) == 0:
		rows = []string{styGood.Render("✓ Every mise tool is at the newest version your list allows (a release younger than 7 days does not count).")}
	default:
		rows = append(rows, styMuted.Render("   "+pad("tool", 22)+pad("installed", 16)+pad("newest", 16)+"list says"))
		s, e := t.cur.window(len(t.tools), max(h-2-1-3, 1))
		for i := s; i < e; i++ {
			x := t.tools[i]
			sel := i == t.cur.pos && t.focus == 1
			name := pad(x.Name, 22)
			if sel {
				name = styBold.Render(name)
			}
			cur := x.Current
			if x.Missing {
				cur = styMuted.Render("not installed")
			}
			rows = append(rows, marker(sel)+name+pad(cur, 16)+styWarn.Render(pad(x.Latest, 16))+styMuted.Render(x.Requested))
		}
	}
	rows = append(rows, "", styMuted.Render("l runs quarkos tools lock --bump: the lock moves to the newest version that is at"),
		styMuted.Render("least 7 days old, and each is checked against your provenance policy."),
		styMuted.Render("i runs mise install for exactly what the lock holds. Both run in the terminal."))
	for i := range rows {
		rows[i] = fit(rows[i], w-4)
	}
	behind, missing := t.counts()
	note := fmt.Sprintf("%d can be updated", behind)
	if missing > 0 {
		note += fmt.Sprintf(", %d not installed", missing)
	}
	if t.checking {
		note = "checking..."
	}
	return panel("mise tools", note, strings.Join(rows, "\n"), w, h, t.focus == 1)
}

func (t *updTab) View(w, h int) string {
	if t.flow.open {
		return t.flow.view(w, h)
	}
	ih := min(9, h/2)
	return t.imagePanel(w, ih) + "\n" + t.toolsPanel(w, h-ih)
}
