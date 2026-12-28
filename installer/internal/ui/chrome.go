package ui

import (
	"strings"

	"github.com/charmbracelet/lipgloss"
)

// The frame of the installer, in the language of quarkos-control: a titled panel for each task (a
// muted line, an accent line on the panel the person is in), the steps on the left, the keys on the
// last line. The corners are straight and every symbol is one the Linux console font has (box
// lines, bullets, blocks, > and [x]): the console has no rounded corners, no check marks, no arrows
// and no ellipsis.

// kind is the colour of a panel's line.
type kind int

const (
	kMuted kind = iota // an ordinary panel
	kFocus             // the panel the person is working in
	kWarn
	kGood
	kBad
	kHead // the header of the screen: a quiet line, the title and the step in the accent
)

func lineStyle(k kind) lipgloss.Style {
	switch k {
	case kFocus:
		return styAccent
	case kWarn:
		return styWarn
	case kGood:
		return styGood
	case kBad:
		return styBad
	}
	return styMuted
}

func titleStyleOf(k kind) lipgloss.Style {
	if k == kHead {
		return styTitle
	}
	if k == kMuted {
		return styBold
	}
	return lineStyle(k).Bold(true)
}

// fitTo cuts a styled string to n cells and pads it with spaces to exactly n.
func fitTo(s string, n int) string {
	if n <= 0 {
		return ""
	}
	s = lipgloss.NewStyle().MaxWidth(n).Render(s)
	if w := lipgloss.Width(s); w < n {
		s += strings.Repeat(" ", n-w)
	}
	return s
}

// panel draws body in a box w cells wide: the title is in the top line (and a note at its right
// end), with a blank line above and below the text and two blank cells at each side. It is as high
// as its text. Lines of the body must already be wrapped to w-6 cells; longer ones are cut.
func panel(title, note, body string, w int, k kind) string {
	return panelBox(title, note, body, w, 0, panelPad, k)
}

// panelPad is the number of blank lines above and below the text in a panel: 1, or 0 on a console
// too short for them (see View).
var panelPad = 1

// panelBox is panel with a height (0: as high as the text; else the box is padded to h lines) and
// the blank lines above and below given.
func panelBox(title, note, body string, w, h, vpad int, k kind) string {
	if w < 12 {
		w = 12
	}
	bc, tc := lineStyle(k), titleStyleOf(k)
	nc := styMuted
	if k == kHead {
		nc = styAccent
	}
	t, r := " "+title+" ", ""
	if note != "" {
		r = " " + note + " "
	}
	room := w - 4 // "┌─" and "─┐"
	if lipgloss.Width(t)+lipgloss.Width(r) > room {
		r = ""
		if lipgloss.Width(t) > room {
			t = lipgloss.NewStyle().MaxWidth(room).Render(t)
		}
	}
	fill := room - lipgloss.Width(t) - lipgloss.Width(r)
	if fill < 0 {
		fill = 0
	}
	top := bc.Render("┌─") + tc.Render(t) + bc.Render(strings.Repeat("─", fill)) + nc.Render(r) + bc.Render("─┐")
	inner := w - 6
	lines := []string{}
	if body != "" {
		lines = strings.Split(strings.TrimRight(body, "\n"), "\n")
	}
	rows := make([]string, 0, len(lines)+2*vpad)
	for i := 0; i < vpad; i++ {
		rows = append(rows, "")
	}
	rows = append(rows, lines...)
	for i := 0; i < vpad; i++ {
		rows = append(rows, "")
	}
	for h > 0 && len(rows) < h-2 {
		rows = append(rows, "")
	}
	side := bc.Render("│")
	out := []string{top}
	for _, l := range rows {
		out = append(out, side+"  "+fitTo(l, inner)+"  "+side)
	}
	out = append(out, bc.Render("└"+strings.Repeat("─", w-2)+"┘"))
	return strings.Join(out, "\n")
}

// leadText is the paragraph or two above the panels of a page: each paragraph wrapped to 62 cells
// (a comfortable line), up to 96 in a wide block, a blank line between them.
func leadText(w int, paras ...string) string {
	w = min(w, max(62, min(w*3/4, 96)))
	var out []string
	for _, p := range paras {
		if p == "" {
			continue
		}
		out = append(out, strings.Join(wrap(p, w), "\n"))
	}
	return strings.Join(out, "\n\n")
}

// compose puts the parts of a page one under the other with a blank line between them.
func compose(parts ...string) string {
	var out []string
	for _, p := range parts {
		if strings.TrimSpace(p) != "" {
			out = append(out, strings.TrimRight(p, "\n"))
		}
	}
	return strings.Join(out, "\n\n")
}

// textIn wraps text to the inside of a panel w cells wide.
func textIn(w int, s string) string { return strings.Join(wrap(s, w-6), "\n") }

// kvLine is a label in muted colour, padded to kw cells, and its value.
func kvLine(k, v string, kw int) string { return styMuted.Render(pad(k, kw)) + v }

// the steps

var stepNames = []string{"Keyboard", "Disk", "Account", "Encryption", "Computer name", "Time zone", "Network", "DNS", "Time", "Software", "Summary"}

// stepList lists the steps for the sidebar or the strip: done ([x]), current (>) and to do ([ ]).
// m.cur is the index of the page, 0 for the welcome page;
// after the summary comes Install, which is the current step on the installation page and done on
// the last one.
func (m *model) stepList(strip bool) []string {
	names := append([]string{}, stepNames...)
	if m.cur >= len(stepNames)+1 {
		names = append(names, "Install")
	}
	out := make([]string, len(names))
	for i, n := range names {
		page := i + 1 // the welcome page is page 0 and not a step
		switch {
		case m.cur > page:
			out[i] = styGood.Render("[x]") + " " + n
		case m.cur == page:
			sp := "   " // aligned with "[x] " in the sidebar
			if strip {
				sp = " "
			}
			out[i] = styTitle.Render(">") + sp + styTitle.Render(n)
		default:
			out[i] = styMuted.Render("[ ] " + n)
		}
	}
	return out
}

// stepStrip is the one-line version of the steps for a console under 100 columns, cut when it does
// not fit.
func (m *model) stepStrip(w int) string {
	list := m.stepList(true)
	cur := min(max(m.cur-1, 0), len(list)-1) // the welcome page is page 0 and not a step
	// the window grows around the current step while it fits: the step you are on is never the one
	// that gets cut off
	lo, hi := cur, cur
	width := func(l, h int) int {
		n := 0
		for i := l; i <= h; i++ {
			n += lipgloss.Width(list[i])
			if i > l {
				n += 2
			}
		}
		if l > 0 {
			n += 4
		}
		if h < len(list)-1 {
			n += 4
		}
		return n
	}
	for {
		grew := false
		if lo > 0 && width(lo-1, hi) <= w-3 {
			lo--
			grew = true
		}
		if hi < len(list)-1 && width(lo, hi+1) <= w-3 {
			hi++
			grew = true
		}
		if !grew {
			break
		}
	}
	var parts []string
	if lo > 0 {
		parts = append(parts, styMuted.Render(".."))
	}
	parts = append(parts, list[lo:hi+1]...)
	if hi < len(list)-1 {
		parts = append(parts, styMuted.Render(".."))
	}
	return strings.Join(parts, "  ")
}

// keys

// footer draws the hints of a page ("enter: next    esc: back") with the keys in accent colour.
func footer(hints string, w int) string {
	var parts []string
	for _, item := range strings.Split(hints, "    ") {
		item = strings.TrimSpace(item)
		if item == "" {
			continue
		}
		if k, d, ok := strings.Cut(item, ": "); ok {
			parts = append(parts, styTitle.Render(k)+" "+styMuted.Render(d))
		} else {
			parts = append(parts, styMuted.Render(item))
		}
	}
	return lipgloss.NewStyle().MaxWidth(w).Render(strings.Join(parts, "    "))
}

// the whole screen

// blockSize is the size of the installer's block: two thirds of the console each way, at least
// 104 x 36 cells and at most 150 x 46, or all of a smaller console.
func (m *model) blockSize() (int, int) {
	w, h := m.w, m.h
	if w <= 0 {
		w = 80
	}
	if h <= 0 {
		h = 24
	}
	return min(w, max(104, min(w*2/3, 150))), min(h, max(36, min(h*2/3, 46)))
}

const sideW = 26

// sidebar says whether the block has room for the steps on the left (100 columns).
func (m *model) sidebar() bool {
	w, _ := m.blockSize()
	return w >= 100
}

// mainW is the width of the column the page draws in.
func (m *model) mainW() int {
	w, _ := m.blockSize()
	if m.sidebar() {
		return w - sideW - 2
	}
	return w
}

// bodyRows is the number of lines the page may use: the block minus the header, the gaps and the
// key line.
func (m *model) bodyRows() int {
	_, h := m.blockSize()
	r := h - 6
	if m.sidebar() {
		r -= 2 // the header box has a blank line above and below its row
	}
	if r < 6 {
		r = 6
	}
	return r
}

// headerFacts is the line of facts in the header: the image, its build date and id, and whether
// Secure Boot is on.
func (m *model) headerFacts() (string, string) {
	name, digest := m.be.Image()
	short := strings.TrimPrefix(digest, "sha256:")
	if len(short) > 12 {
		short = short[:12]
	}
	left := styMuted.Render("image  ") + name
	if d := m.be.ImageBuilt(); d != "" {
		left += styMuted.Render("  built ") + d
	}
	if short != "" {
		left += styMuted.Render("  id " + short)
	}
	right := ""
	if on, known := m.be.SecureBoot(); known {
		if on {
			right = styMuted.Render("secure boot  ") + styGood.Render("enabled")
		} else {
			right = styMuted.Render("secure boot  ") + styWarn.Render("not enabled")
		}
	}
	return left, right
}

// frame puts the header, the steps, the page and the keys together.
func (m *model) frame(main string, hints string) string {
	bw, bh := m.blockSize()
	rows := m.bodyRows()
	lines := strings.Split(strings.TrimRight(main, "\n"), "\n")
	if len(lines) > rows {
		lines = lines[:rows]
	}
	for len(lines) < rows {
		lines = append(lines, "")
	}
	note := m.stepLabel()
	if note == "" {
		switch {
		case m.cur == 0:
			note = "welcome"
		case m.cur >= len(m.pages)-1:
			note = "done"
		default:
			note = "installing"
		}
	}
	var out []string
	if m.sidebar() {
		left, right := m.headerFacts()
		inner := bw - 6
		gap := inner - lipgloss.Width(left) - lipgloss.Width(right)
		if gap < 2 {
			gap = 2
		}
		out = append(out, panelBox("quarkos installer", note, left+strings.Repeat(" ", gap)+right, bw, 0, 1, kHead), "")
		side := panelBox("steps", "", strings.Join(m.stepList(false), "\n"), sideW, rows, 1, kMuted)
		body := lipgloss.JoinHorizontal(lipgloss.Top, side, "  ", strings.Join(lines, "\n"))
		out = append(out, body)
	} else {
		title := styTitle.Render("quarkos installer")
		gap := bw - lipgloss.Width(title) - lipgloss.Width(note)
		if gap < 1 {
			gap = 1
		}
		out = append(out, title+strings.Repeat(" ", gap)+styAccent.Render(note), m.stepStrip(bw), "")
		out = append(out, strings.Join(lines, "\n"))
	}
	out = append(out, "", footer(hints, bw))
	block := strings.Join(out, "\n")
	// every line the same width, so that centring moves the block as a whole and the key line stays
	// under its left edge
	bl := strings.Split(block, "\n")
	for i, l := range bl {
		bl[i] = fitTo(l, bw)
	}
	block = strings.Join(bl, "\n")
	if bw < m.w || bh < m.h {
		return lipgloss.Place(m.w, m.h, lipgloss.Center, lipgloss.Center, block)
	}
	return block
}
