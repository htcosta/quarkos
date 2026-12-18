package ui

import (
	"os"
	"strings"

	"github.com/charmbracelet/lipgloss"
)

// The look follows the terminal: text and the semantic colours are the terminal's own palette (on
// the console the kernel command line carries the quarkos palette), and only the accent is fixed:
// iris, the accent of the quarkos design: on the Linux console (TERM=linux) it is palette slot 12,
// which the kernel command line sets to iris, because the console snaps an RGB colour to the
// nearest of the 16 slots and lands on the wrong one. Symbols are plain ASCII so the Linux
// console font has them all.
var (
	accent = accentColor()
	muted  = lipgloss.Color("8")
	good   = lipgloss.Color("2")
	warn   = lipgloss.Color("3")
	bad    = lipgloss.Color("1")

	styAccent = lipgloss.NewStyle().Foreground(accent)
	styBold   = lipgloss.NewStyle().Bold(true)
	styMuted  = lipgloss.NewStyle().Foreground(muted)
	styGood   = lipgloss.NewStyle().Foreground(good)
	styWarn   = lipgloss.NewStyle().Foreground(warn)
	styBad    = lipgloss.NewStyle().Foreground(bad)
	styTitle  = lipgloss.NewStyle().Foreground(accent).Bold(true)
	styBox    = lipgloss.NewStyle().Border(lipgloss.NormalBorder()).BorderForeground(muted).Padding(0, 2)
	styWarnBx = lipgloss.NewStyle().Border(lipgloss.NormalBorder()).BorderForeground(warn).Padding(0, 2)
)

func accentColor() lipgloss.Color {
	if os.Getenv("TERM") == "linux" {
		return lipgloss.Color("12")
	}
	return lipgloss.Color("#ADB8FF")
}

// clip shortens s to n display cells.
func clip(s string, n int) string {
	if n <= 0 {
		return ""
	}
	if lipgloss.Width(s) <= n {
		return s
	}
	r := []rune(s)
	for len(r) > 0 && lipgloss.Width(string(r))+3 > n {
		r = r[:len(r)-1]
	}
	return string(r) + "..."
}

func pad(s string, n int) string {
	s = clip(s, n)
	if w := lipgloss.Width(s); w < n {
		s += strings.Repeat(" ", n-w)
	}
	return s
}

// wrap breaks text into lines of at most w cells, on spaces.
func wrap(s string, w int) []string {
	var out []string
	for _, para := range strings.Split(s, "\n") {
		line := ""
		for _, word := range strings.Fields(para) {
			if line != "" && lipgloss.Width(line)+1+lipgloss.Width(word) > w {
				out = append(out, line)
				line = word
				continue
			}
			if line != "" {
				line += " "
			}
			line += word
		}
		out = append(out, line)
	}
	return out
}

func lipglossPlain() lipgloss.Style { return lipgloss.NewStyle() }
