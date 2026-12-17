package ui

import (
	"strings"

	tea "github.com/charmbracelet/bubbletea"
)

// tab is one area of quarkos-control.
type tab interface {
	Title() string
	Init() tea.Cmd
	Update(msg tea.Msg) (tab, tea.Cmd)
	View(w, h int) string
	Help() string
	// Capturing is true while the tab has a text input or a dialog open, so the global keys (tab,
	// digits, q) go to it instead.
	Capturing() bool
}

// Messages that every tab understands.
type (
	focusMsg  struct{ gen int } // the tab became the visible one
	blurMsg   struct{}
	statusMsg struct { // a line for the footer
		text string
		err  bool
	}
)

func status(text string) tea.Cmd { return func() tea.Msg { return statusMsg{text: text} } }
func fail(err error) tea.Cmd {
	return func() tea.Msg { return statusMsg{text: err.Error(), err: true} }
}

// listCursor is the selected row of a scrolling list.
type listCursor struct{ pos, top int }

func (c *listCursor) move(delta, n, visible int) {
	c.pos += delta
	c.clamp(n, visible)
}

func (c *listCursor) clamp(n, visible int) {
	if n <= 0 {
		c.pos, c.top = 0, 0
		return
	}
	if c.pos < 0 {
		c.pos = 0
	}
	if c.pos >= n {
		c.pos = n - 1
	}
	if visible < 1 {
		visible = 1
	}
	if c.pos < c.top {
		c.top = c.pos
	}
	if c.pos >= c.top+visible {
		c.top = c.pos - visible + 1
	}
	if c.top < 0 {
		c.top = 0
	}
}

// window returns the range of rows to draw.
func (c *listCursor) window(n, visible int) (int, int) {
	c.clamp(n, visible)
	end := c.top + visible
	if end > n {
		end = n
	}
	return c.top, end
}

func isUp(k string) bool   { return k == "up" || k == "k" }
func isDown(k string) bool { return k == "down" || k == "j" }

func marker(selected bool) string {
	if selected {
		return styCursor.Render("▸ ")
	}
	return "  "
}

func lines(s ...string) string { return strings.Join(s, "\n") }

// box draws a small dialog.
func box(title string, body ...string) string {
	out := []string{styBold.Render(title), ""}
	out = append(out, body...)
	return strings.Join(out, "\n")
}
