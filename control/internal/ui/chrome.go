package ui

import (
	"fmt"
	"strconv"
	"strings"
	"time"

	"github.com/charmbracelet/lipgloss"
	"github.com/charmbracelet/x/ansi"
)

// Everything that draws the frame of the interface: titled square panels, the header, the sidebar,
// meters and sparklines. The sections only fill panels with text.

// trunc shortens an already styled string to n cells.
func trunc(s string, n int) string {
	if n <= 0 {
		return ""
	}
	return ansi.Truncate(s, n, "…")
}

// fit pads or cuts a styled string to exactly n cells.
func fit(s string, n int) string {
	s = trunc(s, n)
	if w := lipgloss.Width(s); w < n {
		s += strings.Repeat(" ", n-w)
	}
	return s
}

// panel draws body in a square box of w x h cells with the title in the top border (and, when
// given, a note at the right end).
// The focused panel has an accent border.
func panel(title, note, body string, w, h int, focused bool) string {
	if w < 6 || h < 3 {
		return ""
	}
	bc, tc := styRule, styBold
	if focused {
		bc, tc = styAccent, styAccent.Bold(true)
	}
	t, r := "", ""
	if title != "" {
		t = " " + title + " "
	}
	if note != "" {
		r = " " + note + " "
	}
	room := w - 4 // "┌─" and "─┐"
	if lipgloss.Width(t)+lipgloss.Width(r) > room {
		r = trunc(r, max(0, room-lipgloss.Width(t)))
		if lipgloss.Width(t) > room {
			t, r = trunc(t, room), ""
		}
	}
	fill := room - lipgloss.Width(t) - lipgloss.Width(r)
	top := bc.Render("┌─") + tc.Render(t) + bc.Render(strings.Repeat("─", fill)) + styMuted.Render(r) + bc.Render("─┐")
	inner := w - 4
	rows := strings.Split(body, "\n")
	out := []string{top}
	side := bc.Render("│")
	for i := 0; i < h-2; i++ {
		line := ""
		if i < len(rows) {
			line = rows[i]
		}
		out = append(out, side+" "+fit(line, inner)+" "+side)
	}
	out = append(out, bc.Render("└"+strings.Repeat("─", w-2)+"┘"))
	return strings.Join(out, "\n")
}

// joinH puts blocks side by side, each as high as the tallest, with gap blank cells between them.
func joinH(gap int, blocks ...string) string {
	parts := make([]string, 0, len(blocks)*2)
	for i, b := range blocks {
		if i > 0 && gap > 0 {
			parts = append(parts, strings.Repeat(" ", gap))
		}
		parts = append(parts, b)
	}
	return lipgloss.JoinHorizontal(lipgloss.Top, parts...)
}

// meter is a bar of w cells, green below 70 percent, yellow below 90, red above.
func meter(pct float64, w int) string {
	return meterStyled(pct, w, levelStyle(pct))
}

func levelStyle(pct float64) lipgloss.Style {
	switch {
	case pct >= 90:
		return styBad
	case pct >= 70:
		return styWarn
	}
	return styGood
}

func meterStyled(pct float64, w int, st lipgloss.Style) string {
	if pct < 0 {
		pct = 0
	}
	if pct > 100 {
		pct = 100
	}
	n := int(pct/100*float64(w) + 0.5)
	return st.Render(strings.Repeat("█", n)) + styMuted.Render(strings.Repeat("░", w-n))
}

// spark draws the last n values as a one-line graph, scaled to max (the largest value when max is
// 0).
func spark(vals []float64, max float64, n int, st lipgloss.Style) string {
	if len(vals) > n {
		vals = vals[len(vals)-n:]
	}
	if max <= 0 {
		for _, v := range vals {
			if v > max {
				max = v
			}
		}
	}
	const bars = "▁▂▃▄▅▆▇█"
	rs := []rune(bars)
	var b strings.Builder
	for _, v := range vals {
		i := 0
		if max > 0 {
			i = int(v/max*float64(len(rs)-1) + 0.5)
		}
		if i < 0 {
			i = 0
		}
		if i >= len(rs) {
			i = len(rs) - 1
		}
		b.WriteRune(rs[i])
	}
	s := b.String()
	if w := len(vals); w < n {
		s = strings.Repeat(" ", n-w) + s
	}
	return st.Render(s)
}

// kv is a dim label followed by a value.
func kv(label, value string) string { return styMuted.Render(label) + " " + value }

// humanBytes is 1536 -> "1.5 KiB".
func humanBytes(n uint64) string {
	const k = 1024.0
	v := float64(n)
	units := []string{"B", "KiB", "MiB", "GiB", "TiB"}
	i := 0
	for v >= k && i < len(units)-1 {
		v /= k
		i++
	}
	if i == 0 {
		return strconv.Itoa(int(v)) + " B"
	}
	return trimFloat(v) + " " + units[i]
}

// humanRate is bytes per second as "1.8 MB/s" (decimal units, as network speeds are quoted).
func humanRate(bps float64) string {
	units := []string{"B/s", "KB/s", "MB/s", "GB/s"}
	i := 0
	for bps >= 1000 && i < len(units)-1 {
		bps /= 1000
		i++
	}
	if i == 0 {
		return strconv.Itoa(int(bps)) + " B/s"
	}
	return trimFloat(bps) + " " + units[i]
}

func trimFloat(v float64) string {
	s := strings.TrimRight(strings.TrimRight(fmt.Sprintf("%.1f", v), "0"), ".")
	return s
}

// hint is one key and what it does, shown in the header and the footer.
type hint struct{ key, text string }

// parseHints reads a tab's help line ("↑↓ select  ·  enter connect") into hints. The first word
// of each part is the key.
func parseHints(help string) []hint {
	var hs []hint
	for _, part := range strings.Split(help, "  ·  ") {
		part = strings.TrimSpace(part)
		if part == "" {
			continue
		}
		k, t, _ := strings.Cut(part, " ")
		hs = append(hs, hint{k, t})
	}
	return hs
}

func (h hint) render() string {
	return styBold.Render(spaceArrows(h.key)) + " " + styMuted.Render(h.text)
}

// spaceArrows puts a space between the arrows of a key made only of arrows ("←↑↓→" is read as
// "← ↑ ↓ →"): drawn side by side they run together in the terminal font and are hard to tell apart.
func spaceArrows(k string) string {
	rs := []rune(k)
	if len(rs) < 2 {
		return k
	}
	for _, r := range rs {
		if !strings.ContainsRune("←↑↓→", r) {
			return k
		}
	}
	out := make([]string, len(rs))
	for i, r := range rs {
		out[i] = string(r)
	}
	return strings.Join(out, " ")
}

func humanUptime(d time.Duration) string {
	h := int(d.Hours())
	m := int(d.Minutes()) % 60
	if h >= 24 {
		return strconv.Itoa(h/24) + "d " + pad2(h%24) + ":" + pad2(m)
	}
	return pad2(h) + ":" + pad2(m)
}

func pad2(n int) string {
	if n < 10 {
		return "0" + strconv.Itoa(n)
	}
	return strconv.Itoa(n)
}

func itoaN(n int) string { return strconv.Itoa(n) }

// ansiCut keeps the cells from..to of a styled string.
func ansiCut(s string, from, to int) string { return ansi.Cut(s, from, to) }

// wrap breaks plain text into lines of at most w cells between words, the later lines indented.
func wrap(s string, w int, indent string) []string {
	var out []string
	cur := ""
	for _, word := range strings.Fields(s) {
		switch {
		case cur == "":
			cur = word
		case lipgloss.Width(cur)+1+lipgloss.Width(word) <= w:
			cur += " " + word
		default:
			out = append(out, cur)
			cur = indent + word
		}
	}
	if cur != "" {
		out = append(out, cur)
	}
	return out
}
