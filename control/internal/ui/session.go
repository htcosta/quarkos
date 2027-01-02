package ui

import (
	"os"
	"os/exec"
	"strings"

	tea "github.com/charmbracelet/bubbletea"
	"github.com/charmbracelet/lipgloss"

	"quarkos/control/internal/backend"
)

// The session menu: `quarkos-control session`, opened by Super+Shift+L in a small floating window.
// One place for lock, log out, suspend, restart and shut down.
// Lock acts at once. The others ask for a second press (the same letter, or Enter) before they act,
// and the question is in the accent colour, never red.

// SessionRun runs one action; tests replace it.
var SessionRun = func(argv []string) error {
	c := exec.Command(argv[0], argv[1:]...)
	c.Stdin, c.Stdout, c.Stderr = nil, nil, nil
	return c.Run()
}

type sessionAction struct {
	key     string
	label   string
	hint    string
	argv    []string
	confirm bool // asks for a second press
}

func sessionActions() []sessionAction {
	restart := "restarts the computer"
	if st, ok := backend.ReadOSStatus(); ok && st.Update == "staged" {
		restart = "installs the downloaded update"
	}
	return []sessionAction{
		{"l", "Lock", "the screen locks, programs keep running", []string{"quarkos", "lock"}, false},
		{"o", "Log out", "closes this session and its programs", []string{"niri", "msg", "action", "quit", "--skip-confirmation"}, true},
		{"s", "Suspend", "locks first, wakes on a key", []string{"systemctl", "suspend"}, true},
		{"r", "Restart", restart, []string{"systemctl", "reboot"}, true},
		{"p", "Shut down", "powers off", []string{"systemctl", "poweroff"}, true},
	}
}

type sessionDoneMsg struct{ err error }

// SessionModel is the model of the session menu.
type SessionModel struct {
	acts   []sessionAction
	cur    int
	armed  bool // the selected action waits for its second press
	w, h   int
	err    string
	status string
}

func NewSession() SessionModel { return SessionModel{acts: sessionActions()} }

func (m SessionModel) Init() tea.Cmd { return nil }

func (m SessionModel) act() (tea.Model, tea.Cmd) {
	a := m.acts[m.cur]
	return m, func() tea.Msg { return sessionDoneMsg{SessionRun(a.argv)} }
}

// choose selects an action and acts on it, or arms it when it needs a second press.
func (m SessionModel) choose(i int, again bool) (tea.Model, tea.Cmd) {
	if i != m.cur {
		m.cur, m.armed = i, false
	}
	a := m.acts[m.cur]
	if !a.confirm || (m.armed && again) {
		return m.act()
	}
	m.armed = true
	return m, nil
}

func (m SessionModel) Update(msg tea.Msg) (tea.Model, tea.Cmd) {
	switch v := msg.(type) {
	case tea.WindowSizeMsg:
		m.w, m.h = v.Width, v.Height
	case sessionDoneMsg:
		if v.err != nil {
			m.err, m.armed = v.err.Error(), false
			return m, nil
		}
		return m, tea.Quit
	case tea.KeyMsg:
		k := v.String()
		m.err = ""
		switch {
		case k == "esc" || k == "q" || k == "ctrl+c":
			return m, tea.Quit
		case isUp(k):
			m.cur, m.armed = (m.cur+len(m.acts)-1)%len(m.acts), false
		case isDown(k):
			m.cur, m.armed = (m.cur+1)%len(m.acts), false
		case k == "enter" || k == " ":
			return m.choose(m.cur, true)
		default:
			for i, a := range m.acts {
				if k == a.key {
					return m.choose(i, i == m.cur)
				}
			}
			// any other key cancels a question that is open
			m.armed = false
		}
	}
	return m, nil
}

func (m SessionModel) View() string {
	user := os.Getenv("USER")
	rows := make([]string, 0, len(m.acts)+3)
	for i, a := range m.acts {
		sel := i == m.cur
		hint := styMuted.Render(a.hint)
		if sel && m.armed {
			hint = question("Enter again to confirm")
		}
		label := a.label
		if sel {
			label = styBold.Render(a.label)
		}
		// the selected row is marked by the arrow and the bold label only: no filled box behind it
		rows = append(rows, marker(sel)+styAccent.Bold(true).Render(strings.ToUpper(a.key))+"  "+pad(label, 11)+hint)
	}
	rows = append(rows, "", styMuted.Render("↑↓ choose  ·  Enter  ·  a letter  ·  Esc closes"))
	if m.err != "" {
		rows = append(rows, styAccent.Render(m.err))
	}
	w := 62
	if m.w > 0 && m.w < w+2 {
		w = max(m.w-2, 20)
	}
	for i := range rows {
		rows[i] = fit(rows[i], w-4)
	}
	box := panel("Session", user, strings.Join(rows, "\n"), w, len(rows)+2, true)
	if m.w > 0 && m.h > 0 {
		return lipgloss.Place(m.w, m.h, lipgloss.Center, lipgloss.Center, box)
	}
	return box
}
