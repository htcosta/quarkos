package ui

import (
	"strings"

	tea "github.com/charmbracelet/bubbletea"
	"github.com/charmbracelet/lipgloss"

	"quarkos/control/internal/backend"
)

// adminDoneMsg: the run0 command of one section finished. Every section sees every message, so it
// says whose it is.
type adminDoneMsg struct {
	owner string
	err   error
}

// adminFlow is the popup that comes before anything needs the administrator: it names what will be
// written and where, and only Enter there runs one run0 command (one password prompt) for all the
// steps.
type adminFlow struct {
	open  bool
	owner string
	steps []backend.AdminStep
}

func (f *adminFlow) ask(owner string, steps []backend.AdminStep) {
	f.open, f.owner, f.steps = true, owner, steps
}

func (f *adminFlow) close() { f.open, f.steps = false, nil }

// key handles a key while the popup is open.
func (f *adminFlow) key(k string) tea.Cmd {
	switch k {
	case "enter", "y":
		owner := f.owner
		return tea.ExecProcess(backend.AdminCommand(f.steps), func(err error) tea.Msg { return adminDoneMsg{owner, err} })
	case "esc", "n":
		f.close()
	}
	return nil
}

func (f *adminFlow) view(w, h int) string {
	var out []string
	out = append(out, styBold.Render("This changes the system, so it needs the administrator."), "")
	for _, s := range f.steps {
		out = append(out, styAccent.Bold(true).Render(s.Title))
		if s.File != "" {
			out = append(out, styMuted.Render("  file: "+s.File))
		}
		for _, l := range strings.Split(strings.TrimRight(s.Body, "\n"), "\n") {
			if !strings.HasPrefix(l, "#") && strings.TrimSpace(l) != "" {
				out = append(out, "    "+styGood.Render("+ "+l))
			}
		}
		out = append(out, "")
	}
	out = append(out, styMuted.Render("Enter asks for your password (run0). Esc cancels, nothing is written."))
	bw := min(w-4, 82)
	return lipgloss.Place(w, h, lipgloss.Center, lipgloss.Center, panel("Apply", "", strings.Join(out, "\n"), bw, min(len(out)+2, h), true))
}
