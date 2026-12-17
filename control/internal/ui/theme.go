// Package ui is the terminal interface of quarkos-control: one tab per area, each with its own list
// and keys.
package ui

import (
	"os"
	"strings"

	"github.com/charmbracelet/lipgloss"
)

// The look follows the terminal: text and the semantic colours are the terminal's own palette (so
// the dark/light theme switch recolours quarkos-control with everything else), and only the accent
// is fixed, the clay of the quarkos design in its dark or light variant.
var (
	accent = lipgloss.Color("#E88855")
	selBg  = lipgloss.Color("#352F29") // the selected row, the same as the terminal's selection colour
	muted  = lipgloss.Color("8")
	rule   = lipgloss.Color("#3F3C36") // lines and borders only: far quieter than the muted text colour (design/earth.py, token "rule")
	good   = lipgloss.Color("2")
	warn   = lipgloss.Color("3")
	bad    = lipgloss.Color("1")

	styAccent = lipgloss.NewStyle().Foreground(accent)
	styBold   = lipgloss.NewStyle().Bold(true)
	styMuted  = lipgloss.NewStyle().Foreground(muted)
	styRule   = lipgloss.NewStyle().Foreground(rule)
	styGood   = lipgloss.NewStyle().Foreground(good)
	styWarn   = lipgloss.NewStyle().Foreground(warn)
	styBad    = lipgloss.NewStyle().Foreground(bad)
	styCursor = lipgloss.NewStyle().Foreground(accent).Bold(true)
)

func init() { applyMode(readMode()) }

// ThemeModeFile is where quarkos-theme-switch records "dark" or "light".
var ThemeModeFile = "/tmp/theme_switcher.mode"

func readMode() string {
	b, err := os.ReadFile(ThemeModeFile)
	if err != nil {
		return "dark"
	}
	return strings.TrimSpace(string(b))
}

func applyMode(mode string) {
	if mode == "light" {
		accent = lipgloss.Color("#974101")
		selBg = lipgloss.Color("#DDD3C3")
		rule = lipgloss.Color("#C5BFB7")
	} else {
		accent = lipgloss.Color("#E88855")
		selBg = lipgloss.Color("#352F29")
		rule = lipgloss.Color("#3F3C36")
	}
	styRule = styRule.Foreground(rule)
	styAccent = styAccent.Foreground(accent)
	styCursor = styCursor.Foreground(accent)
}

// clip shortens s to n display cells, with an ellipsis.
func clip(s string, n int) string {
	if n <= 0 {
		return ""
	}
	if lipgloss.Width(s) <= n {
		return s
	}
	r := []rune(s)
	for len(r) > 0 && lipgloss.Width(string(r))+1 > n {
		r = r[:len(r)-1]
	}
	return string(r) + "…"
}

// pad right-pads (or clips) s to exactly n cells.
func pad(s string, n int) string {
	s = clip(s, n)
	if w := lipgloss.Width(s); w < n {
		s += strings.Repeat(" ", n-w)
	}
	return s
}
