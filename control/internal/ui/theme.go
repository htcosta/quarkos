// Package ui is the terminal interface of quarkos-control: one tab per area, each with its own list
// and keys.
package ui

import (
	"os"
	"path/filepath"
	"strings"

	"github.com/charmbracelet/lipgloss"
)

// The look follows the terminal: text and the semantic colours are the terminal's own palette (so
// the dark/light theme switch recolours quarkos-control with everything else), and only the accent,
// the selected row and the lines are the theme's own: they are read from colors.env of the theme in
// use (see ThemeColorsFile), and are iris of the quarkos design until that file is there.
var (
	accent = lipgloss.Color("#ADB8FF")
	selBg  = lipgloss.Color("#303134") // the selected row, the same as the terminal's selection colour
	muted  = lipgloss.Color("8")
	// lines and borders only: far quieter than the muted text colour (the token "rule")
	rule = lipgloss.Color("#383A3D")
	good = lipgloss.Color("2")
	warn = lipgloss.Color("3")
	bad  = lipgloss.Color("1")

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

// ThemeModeFile is where quarkos theme records "dark" or "light": the runtime folder of the
// session. Without one it is empty, and the mode is dark.
var ThemeModeFile = func() string {
	if d := os.Getenv("XDG_RUNTIME_DIR"); d != "" {
		return d + "/theme_switcher.mode"
	}
	return ""
}()

func readMode() string {
	b, err := os.ReadFile(ThemeModeFile)
	if err != nil {
		return "dark"
	}
	return strings.TrimSpace(string(b))
}

// ThemeColorsFile is the colours of the theme and the mode in use: quarkos theme keeps
// ~/.config/quarkos/theme pointing at them (a test sets it to another file).
var ThemeColorsFile = filepath.Join(os.Getenv("HOME"), ".config/quarkos/theme/colors.env")

// readColors reads the KEY='#RRGGBB' lines of colors.env.
func readColors(path string) map[string]string {
	out := map[string]string{}
	b, err := os.ReadFile(path)
	if err != nil {
		return out
	}
	for _, line := range strings.Split(string(b), "\n") {
		k, v, ok := strings.Cut(strings.TrimSpace(line), "=")
		v = strings.Trim(v, "'\"")
		if ok && len(v) == 7 && v[0] == '#' && !strings.HasPrefix(k, "#") {
			out[k] = v
		}
	}
	return out
}

func applyMode(mode string) {
	// the iris colours, for when the theme's own file is not there
	if mode == "light" {
		accent = lipgloss.Color("#3F3BB6")
		selBg = lipgloss.Color("#DED3BE")
		rule = lipgloss.Color("#D5CAB6")
	} else {
		accent = lipgloss.Color("#ADB8FF")
		selBg = lipgloss.Color("#303134")
		rule = lipgloss.Color("#383A3D")
	}
	c := readColors(ThemeColorsFile)
	if v, ok := c["ACCENT"]; ok {
		accent = lipgloss.Color(v)
	}
	if v, ok := c["SELECTION"]; ok {
		selBg = lipgloss.Color(v)
	}
	if v, ok := c["RULE"]; ok {
		rule = lipgloss.Color(v)
	}
	styRule = styRule.Foreground(rule)
	styAccent = styAccent.Foreground(accent)
	styCursor = styCursor.Foreground(accent)
}

// The state glyphs of every quarkos command (ui.py and ui.sh), and no others: ok, warning, bad and
// a muted note. A question starts with an accent "?".
const (
	glyphOK   = "✓"
	glyphWarn = "!"
	glyphBad  = "✗"
	glyphNote = "·"
)

// question marks a line that waits for an answer, as ui.ask does.
func question(text string) string { return styAccent.Bold(true).Render("?") + " " + text }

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
