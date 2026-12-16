package ui

import (
	"strings"
	"testing"

	tea "github.com/charmbracelet/bubbletea"

	"quarkos/control/internal/backend"
)

func twoScreens() *screensTab {
	t := newScreens()
	lap := backend.Output{Name: "LVDS-1", Make: "LG Display", Model: "0x02D3", Active: true, Scale: 1, Transform: "normal", Rect: backend.Rect{X: 0, Y: 0, Width: 1366, Height: 768},
		CurrentMode: &backend.Mode{Width: 1366, Height: 768, Refresh: 60002}, Modes: []backend.Mode{{Width: 1366, Height: 768, Refresh: 60002}}}
	ext := backend.Output{Name: "DP-1", Make: "Samsung Electric Company", Model: "U32R59x", Active: true, Scale: 1, Transform: "normal", Rect: backend.Rect{X: 1366, Y: 0, Width: 3840, Height: 2160},
		CurrentMode: &backend.Mode{Width: 3840, Height: 2160, Refresh: 30000}, Modes: []backend.Mode{{Width: 3840, Height: 2160, Refresh: 30000}}}
	t.seeded = true
	t.Update(scrLoadMsg{outs: []backend.Output{lap, ext}, bright: map[string]brightInfo{
		"LVDS-1": {percent: 80, ok: true},
		"DP-1":   {why: "this monitor does not answer on its DDC wires"},
	}})
	return t
}

func pressScreens(t *screensTab, k string) {
	var m tea.KeyMsg
	switch k {
	case "down":
		m = tea.KeyMsg{Type: tea.KeyDown}
	case "enter":
		m = tea.KeyMsg{Type: tea.KeyEnter}
	default:
		m = tea.KeyMsg{Type: tea.KeyRunes, Runes: []rune(k)}
	}
	t.Update(m)
}

func TestScalePickerShowsRoom(t *testing.T) {
	s := twoScreens()
	pressScreens(s, "down") // the external screen
	pressScreens(s, "s")
	v := s.View(100, 30)
	for _, want := range []string{"Scale of", "150%", "room for 2560 x 1440", "200%", "room for 1920 x 1080", "current"} {
		if !strings.Contains(v, want) {
			t.Errorf("scale list lacks %q:\n%s", want, v)
		}
	}
}

func TestLayoutPickerOffersExtendMirrorAndOnly(t *testing.T) {
	s := twoScreens()
	pressScreens(s, "down")
	pressScreens(s, "l")
	v := s.View(120, 30)
	for _, want := range []string{"Extend: DP-1 right of", "Extend: DP-1 left of", "Mirror: show", "on DP-1", "Only "} {
		if !strings.Contains(v, want) {
			t.Errorf("layout list lacks %q:\n%s", want, v)
		}
	}
	if strings.Contains(v, "Stop mirroring") {
		t.Error("nothing is mirrored, so there is nothing to stop")
	}
	s.mirOn, s.mirSrc, s.mirDst = true, "LVDS-1", "DP-1"
	if got := s.layoutChoices(s.outs[1]); got[len(got)-1].kind != "stop" {
		t.Error("a running mirror should be offered for stopping")
	}
}

func TestBrightnessIsPerScreen(t *testing.T) {
	s := twoScreens()
	// the laptop: a backlight
	if v := s.View(120, 30); !strings.Contains(v, "backlight") || !strings.Contains(v, "80%") {
		t.Errorf("the laptop panel should show its backlight:\n%s", v)
	}
	// the external monitor: no answer on its wires, and the reason is shown
	pressScreens(s, "down")
	v := s.View(140, 30)
	if strings.Contains(v, "backlight") || !strings.Contains(v, "buttons of the monitor") {
		t.Errorf("a monitor that does not answer should say so:\n%s", v)
	}
	if _, cmd := s.Update(tea.KeyMsg{Type: tea.KeyRunes, Runes: []rune("+")}); cmd == nil {
		t.Error("+ on a monitor that does not answer should say why")
	} else if msg, ok := cmd().(statusMsg); !ok || !msg.err || !strings.Contains(msg.text, "DP-1") {
		t.Errorf("want an error naming the screen, got %#v", cmd())
	}
}
