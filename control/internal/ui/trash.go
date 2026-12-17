package ui

import (
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"time"

	tea "github.com/charmbracelet/bubbletea"
	"github.com/charmbracelet/lipgloss"

	"quarkos/control/internal/backend"
)

// Trash: what `rm` (an alias for trash-it) moved aside. Your own trash is read at once. Root's
// lives in /root/.trash and only root can read it, so it stays locked until the owner presses "u":
// that runs one run0 command (the password prompt of the system, with this interface suspended)
// which writes root's report to a file in the user's own runtime folder; root's folder is never
// opened to the account.

type (
	tsLoadMsg struct {
		root bool
		t    backend.Trash
		err  error
	}
	tsDoneMsg struct {
		root bool
		what string
		err  error
	}
	tsTickMsg struct{ gen int }
)

type tsSide struct {
	loaded bool
	t      backend.Trash
	err    string
	cur    listCursor
}

type trashTab struct {
	me, root tsSide
	onRoot   bool   // the list shows root's trash
	confirm  string // "purge", "empty" or ""
	gen      int
	focused  bool
}

func newTrash() *trashTab { return &trashTab{} }

func (t *trashTab) Title() string     { return "Trash" }
func (t *trashTab) SelfPaneled() bool { return true }
func (t *trashTab) Capturing() bool   { return t.confirm != "" }
func (t *trashTab) Init() tea.Cmd     { return t.loadMe() }

func (t *trashTab) side() *tsSide {
	if t.onRoot {
		return &t.root
	}
	return &t.me
}

// Badge is the size of your trash once it is worth a look (1 GiB), nothing before.
func (t *trashTab) Badge() (string, lipgloss.Style) {
	if t.me.loaded && t.me.t.Bytes >= 1<<30 {
		return humanBytes(t.me.t.Bytes), styWarn
	}
	return "", styMuted
}

func (t *trashTab) loadMe() tea.Cmd {
	return func() tea.Msg {
		tr, err := backend.ReadTrash()
		return tsLoadMsg{false, tr, err}
	}
}

func (t *trashTab) tick() tea.Cmd {
	gen := t.gen
	return tea.Tick(20*time.Second, func(time.Time) tea.Msg { return tsTickMsg{gen} })
}

// unlock asks for the administrator and reads root's report from the file that the elevated command
// writes.
func (t *trashTab) unlock() tea.Cmd {
	dir := os.Getenv("XDG_RUNTIME_DIR")
	if dir == "" {
		dir = os.TempDir()
	}
	out := filepath.Join(dir, fmt.Sprintf("quarkos-control-root-trash-%d", os.Getpid()))
	_ = os.Remove(out)
	c := backend.RootTrashCommand(out, os.Getuid())
	return tea.ExecProcess(c, func(err error) tea.Msg {
		defer os.Remove(out)
		if err != nil {
			return tsLoadMsg{true, backend.Trash{}, fmt.Errorf("not unlocked: %v", err)}
		}
		b, rerr := os.ReadFile(out)
		if rerr != nil {
			return tsLoadMsg{true, backend.Trash{}, rerr}
		}
		tr, perr := backend.ParseTrash(string(b))
		return tsLoadMsg{true, tr, perr}
	})
}

// act runs one action on the selected item (or all of it for "empty") of the account that is shown.
func (t *trashTab) act(action string) tea.Cmd {
	s := t.side()
	name := ""
	if action != "empty" {
		if s.cur.pos < 0 || s.cur.pos >= len(s.t.Items) {
			return nil
		}
		name = s.t.Items[s.cur.pos].Name
	}
	root := t.onRoot
	what := map[string]string{"restore": "restored", "purge": "deleted for good", "empty": "emptied"}[action]
	if !root {
		return func() tea.Msg { return tsDoneMsg{false, what, backend.TrashAction(action, name)} }
	}
	c, err := backend.RootTrashActionCommand(action, name)
	if err != nil {
		return fail(err)
	}
	return tea.ExecProcess(c, func(err error) tea.Msg { return tsDoneMsg{true, what, err} })
}

func (t *trashTab) Update(msg tea.Msg) (tab, tea.Cmd) {
	switch m := msg.(type) {
	case focusMsg:
		t.focused, t.gen = true, m.gen
		return t, tea.Batch(t.loadMe(), t.tick())
	case blurMsg:
		t.focused = false
	case tsTickMsg:
		if t.focused && m.gen == t.gen {
			return t, tea.Batch(t.loadMe(), t.tick())
		}
	case tsLoadMsg:
		s := &t.me
		if m.root {
			s = &t.root
		}
		if m.err != nil {
			s.err = m.err.Error()
			if m.root {
				return t, fail(m.err)
			}
			return t, nil
		}
		s.loaded, s.err, s.t = true, "", m.t
		s.cur.clamp(len(s.t.Items), 8)
	case tsDoneMsg:
		t.confirm = ""
		cmds := []tea.Cmd{t.loadMe()}
		if m.root {
			cmds = append(cmds, t.unlock())
		}
		if m.err != nil {
			cmds = append(cmds, fail(m.err))
		} else {
			cmds = append(cmds, status("Trash: "+m.what))
		}
		return t, tea.Batch(cmds...)
	case tea.KeyMsg:
		return t.key(m.String())
	}
	return t, nil
}

func (t *trashTab) key(k string) (tab, tea.Cmd) {
	s := t.side()
	if t.confirm != "" {
		switch k {
		case "y", "enter":
			a := t.confirm
			t.confirm = ""
			return t, t.act(a)
		case "n", "esc":
			t.confirm = ""
		}
		return t, nil
	}
	n := len(s.t.Items)
	switch {
	case isUp(k):
		s.cur.move(-1, n, 8)
	case isDown(k):
		s.cur.move(1, n, 8)
	case k == "a":
		t.onRoot = !t.onRoot
	case k == "u":
		return t, t.unlock()
	case k == "r":
		if n > 0 {
			return t, t.act("restore")
		}
	case k == "x" || k == "delete":
		if n > 0 {
			t.confirm = "purge"
		}
	case k == "e":
		if n > 0 {
			t.confirm = "empty"
		}
	}
	return t, nil
}

func (t *trashTab) Help() string {
	if t.confirm != "" {
		return "y delete for good  ·  n or esc keep it"
	}
	return "↑↓ select  ·  r restore  ·  x delete for good  ·  m more  ·  e empty  ·  a switch account  ·  u unlock root's trash"
}

// summary line of one account
func (t *trashTab) row(label, dir string, s *tsSide, root bool, shown bool) string {
	mark := "  "
	if shown {
		mark = styCursor.Render("▸ ")
	}
	var v string
	switch {
	case root && !s.loaded && s.err != "":
		v = styWarn.Render(s.err)
	case root && !s.loaded:
		v = styMuted.Render("locked: only root can read it. ") + styAccent.Render("u") + styMuted.Render(" asks for your password")
	case !s.loaded && s.err != "":
		v = styWarn.Render(s.err)
	case !s.loaded:
		v = styMuted.Render("reading...")
	case s.t.Count == 0:
		v = styGood.Render("empty")
	default:
		sz := styBold.Render(humanBytes(s.t.Bytes))
		if s.t.Bytes >= 1<<30 {
			sz = styWarn.Bold(true).Render(humanBytes(s.t.Bytes))
		}
		v = fmt.Sprintf("%d item(s) · ", s.t.Count) + sz
	}
	return mark + styBold.Render(pad(label, 13)) + styMuted.Render(pad(dir, 14)) + v
}

func (t *trashTab) summaryPanel(w int) string {
	lines := []string{
		t.row("Your trash", "~/.trash", &t.me, false, !t.onRoot),
		t.row("Root's trash", "/root/.trash", &t.root, true, t.onRoot),
	}
	note := styMuted.Render("rm moves things here; \\rm deletes for real")
	if t.confirm != "" {
		note = ""
	}
	if t.confirm != "" {
		s := t.side()
		what := "everything in this trash"
		if t.confirm == "purge" && s.cur.pos < len(s.t.Items) {
			what = "'" + s.t.Items[s.cur.pos].Name + "'"
		}
		who := "your trash"
		if t.onRoot {
			who = "root's trash (asks for your password)"
		}
		lines = append(lines, styBad.Render("Delete "+what+" from "+who+" for good? ")+styAccent.Render("y")+styMuted.Render(" / ")+styAccent.Render("n"))
	}
	for i := range lines {
		lines[i] = fit(lines[i], w-4)
	}
	return panel("Trash", note, strings.Join(lines, "\n"), w, len(lines)+2, t.confirm == "")
}

func (t *trashTab) listPanel(w, h int) string {
	s := t.side()
	title := "Your trash, newest first"
	if t.onRoot {
		title = "Root's trash, newest first"
	}
	var rows []string
	switch {
	case t.onRoot && !s.loaded:
		rows = []string{styMuted.Render("Root's trash is locked. Press ") + styAccent.Render("u") + styMuted.Render(": the password is asked by the system (run0), nothing else is unlocked.")}
	case !s.loaded:
		rows = []string{styMuted.Render("reading...")}
	case len(s.t.Items) == 0:
		rows = []string{styGood.Render("✓ Nothing here.")}
	default:
		rows = append(rows, styMuted.Render("  "+pad("deleted", 13)+pad("size", 11)+"what, and where it came from"))
		start, end := s.cur.window(len(s.t.Items), max(h-4, 1))
		for i := start; i < end; i++ {
			it := s.t.Items[i]
			sel := i == s.cur.pos
			name := it.Name
			if it.Path != "" {
				name = it.Path
			}
			nm := name
			if sel {
				nm = styBold.Render(name)
			}
			rows = append(rows, marker(sel)+pad(it.When.Format("Jan 02 15:04"), 13)+pad(humanBytes(it.Bytes), 11)+nm)
		}
	}
	for i := range rows {
		rows[i] = fit(rows[i], w-4)
	}
	note := ""
	if len(s.t.Items) > 0 {
		note = styMuted.Render(fmt.Sprintf("%d of %d", s.cur.pos+1, len(s.t.Items)))
	}
	return panel(title, note, strings.Join(rows, "\n"), w, h, t.confirm != "")
}

func (t *trashTab) View(w, h int) string {
	sum := t.summaryPanel(w)
	sh := lipgloss.Height(sum)
	return sum + "\n" + t.listPanel(w, max(h-sh, 5))
}
