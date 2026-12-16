package ui

import (
	"fmt"

	"github.com/charmbracelet/lipgloss"
)

// One word of state for each section, shown at the right of its row in the sidebar. They come from what the sections have already
// loaded, so drawing the sidebar never runs a command.

func (t *wifiTab) Badge() (string, lipgloss.Style) {
	if !t.st.Present {
		return "", styMuted
	}
	if !t.st.Radio {
		return "off", styWarn
	}
	for _, n := range t.nets {
		if n.InUse {
			return n.SSID, styGood
		}
	}
	return "-", styMuted
}

func (t *btTab) Badge() (string, lipgloss.Style) {
	if !t.st.Present {
		return "", styMuted
	}
	if !t.st.Powered {
		return "off", styWarn
	}
	n := 0
	for _, d := range t.devs {
		if d.Connected {
			n++
		}
	}
	if n == 0 {
		return "-", styMuted
	}
	return fmt.Sprint(n), lipgloss.NewStyle().Foreground(lipgloss.Color("6"))
}

func (t *soundTab) Badge() (string, lipgloss.Style) {
	for _, s := range t.a.Sinks {
		if s.Default {
			if s.Muted {
				return "muted", styWarn
			}
			return fmt.Sprintf("%.0f%%", s.Volume*100), styMuted
		}
	}
	return "", styMuted
}

func (t *screensTab) Badge() (string, lipgloss.Style) {
	if len(t.outs) == 0 {
		return "", styMuted
	}
	return fmt.Sprint(len(t.outs)), styMuted
}

func (t *powerTab) Badge() (string, lipgloss.Style) {
	if !t.bat.Present {
		return "", styMuted
	}
	st := styMuted
	if !t.bat.AC && t.bat.Percent <= 15 {
		st = styBad
	}
	return fmt.Sprintf("%d%%", t.bat.Percent), st
}
