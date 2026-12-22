package ui

import (
	"context"
	"fmt"
	"time"

	tea "github.com/charmbracelet/bubbletea"

	"quarkos/installer/internal/answers"
	"quarkos/installer/internal/engine"
)

// page is one screen: it is entered, handles messages (and says whether to go on or back), and
// draws itself.
type page interface {
	name() string
	enter(m *model) tea.Cmd
	update(m *model, msg tea.Msg) (adv, back bool, cmd tea.Cmd)
	view(m *model, w int) string
	hints() string
}

type model struct {
	be    Backend
	a     answers.Answers
	w, h  int
	pages []page
	cur   int
	tick  int
	ctx   context.Context
	stop  context.CancelFunc

	confirmQuit bool
	result      engine.Result
	exit        string // "", "reboot", "poweroff", "shell"
}

type tickMsg time.Time

func tickCmd() tea.Cmd {
	return tea.Tick(150*time.Millisecond, func(t time.Time) tea.Msg { return tickMsg(t) })
}

// New returns the interface model; a is where the answers start.
func New(ctx context.Context, be Backend, a answers.Answers) tea.Model {
	ctx, stop := context.WithCancel(ctx)
	m := &model{be: be, a: a, ctx: ctx, stop: stop}
	m.pages = []page{&welcomePage{}, &keyboardPage{}, &diskPage{}, &accountPage{}, &cryptPage{}, &hostPage{}, &zonePage{}, &netPage{}, &dnsPage{}, &timePage{}, &softwarePage{}, &summaryPage{}, &installPage{}, &donePage{}}
	return m
}

// Exit tells main what the person chose at the end: "reboot", "poweroff", "shell" or "" (quit).
func Exit(m tea.Model) string {
	if mm, ok := m.(*model); ok {
		return mm.exit
	}
	return ""
}

func (m *model) Init() tea.Cmd { return tea.Batch(tickCmd(), m.pages[0].enter(m)) }

func (m *model) goTo(i int) tea.Cmd {
	if i < 0 || i >= len(m.pages) {
		return nil
	}
	m.cur = i
	return m.pages[i].enter(m)
}

func (m *model) Update(msg tea.Msg) (tea.Model, tea.Cmd) {
	switch t := msg.(type) {
	case tea.WindowSizeMsg:
		// the console can change size under the installer (the font is chosen when the display driver
		// appears): repaint every cell, not only the changed lines
		m.w, m.h = t.Width, t.Height
		return m, tea.ClearScreen
	case tickMsg:
		m.tick++
		cmd := tickCmd()
		// the pages see ticks too (spinners), but they must not be the only thing that keeps the clock
		// running
		_, _, c := m.pages[m.cur].update(m, msg)
		return m, tea.Batch(cmd, c)
	case tea.KeyMsg:
		if m.confirmQuit {
			switch t.String() {
			case "y", "Y":
				m.stop()
				return m, tea.Quit
			default:
				m.confirmQuit = false
			}
			return m, nil
		}
		if t.String() == "ctrl+c" {
			m.confirmQuit = true
			return m, nil
		}
	}
	adv, back, cmd := m.pages[m.cur].update(m, msg)
	switch {
	case adv && m.cur < len(m.pages)-1:
		return m, tea.Batch(cmd, m.goTo(m.cur+1))
	case back && m.cur > 0 && m.pages[m.cur].name() != "install":
		return m, tea.Batch(cmd, m.goTo(m.cur-1))
	}
	if m.exit != "" {
		return m, tea.Quit
	}
	return m, cmd
}

func (m *model) View() string {
	p := m.pages[m.cur]
	panelPad = 1
	// an 80x25 console: no blank lines inside the panels, so the longest page still fits
	if m.bodyRows() < 24 {
		panelPad = 0
	}
	if m.confirmQuit {
		w := m.mainW()
		body := panel("Quit the installer?", "", textIn(w, "Nothing has been written to a disk unless the installation step has started.")+"\n\n"+styTitle.Render("y")+" quit    any other key: go on", w, kWarn)
		return m.frame(body, "")
	}
	return m.frame(p.view(m, m.mainW()), p.hints())
}

// fit returns how many list rows fit in the page when it has `before` lines above the list and
// `after` below it.
func (m *model) fit(before, after int) int {
	r := m.bodyRows() - before - after
	if r < 3 {
		r = 3
	}
	if r > 30 {
		r = 30
	}
	return r
}

func (m *model) stepLabel() string {
	// steps run from the keyboard to the summary; the welcome page, the installation and the end are
	// not counted
	n := len(m.pages) - 3
	if m.cur == 0 || m.cur > n {
		return ""
	}
	return fmt.Sprintf("step %d of %d", m.cur, n)
}

func max(a, b int) int {
	if a > b {
		return a
	}
	return b
}
