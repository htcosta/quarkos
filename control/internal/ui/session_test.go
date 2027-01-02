package ui

import (
	"strings"
	"testing"

	tea "github.com/charmbracelet/bubbletea"
)

func sessionRig(t *testing.T) (*[][]string, func(m SessionModel, k string) (SessionModel, tea.Cmd)) {
	t.Helper()
	var ran [][]string
	old := SessionRun
	SessionRun = func(argv []string) error { ran = append(ran, argv); return nil }
	t.Cleanup(func() { SessionRun = old })
	press := func(m SessionModel, k string) (SessionModel, tea.Cmd) {
		var key tea.KeyMsg
		switch k {
		case "enter":
			key = tea.KeyMsg{Type: tea.KeyEnter}
		case "esc":
			key = tea.KeyMsg{Type: tea.KeyEsc}
		case "down":
			key = tea.KeyMsg{Type: tea.KeyDown}
		default:
			key = tea.KeyMsg{Type: tea.KeyRunes, Runes: []rune(k)}
		}
		nm, cmd := m.Update(key)
		m = nm.(SessionModel)
		// run what the key started (the action), as the program would
		for cmd != nil {
			msg := cmd()
			if _, quit := msg.(tea.QuitMsg); quit {
				return m, cmd
			}
			nm, cmd = m.Update(msg)
			m = nm.(SessionModel)
		}
		return m, nil
	}
	return &ran, press
}

func TestSessionLockActsAtOnce(t *testing.T) {
	ran, press := sessionRig(t)
	m, _ := press(NewSession(), "l")
	_ = m
	if len(*ran) != 1 || strings.Join((*ran)[0], " ") != "quarkos lock" {
		t.Fatalf("lock should run at once: %v", *ran)
	}
}

func TestSessionLogOutNeedsASecondPress(t *testing.T) {
	ran, press := sessionRig(t)
	m, _ := press(NewSession(), "o")
	if len(*ran) != 0 {
		t.Fatalf("the first press must only ask: %v", *ran)
	}
	if v := m.View(); !strings.Contains(v, "Enter again to confirm") {
		t.Fatalf("the question is missing:\n%s", v)
	}
	press(m, "enter")
	if len(*ran) != 1 || strings.Join((*ran)[0], " ") != "niri msg action quit --skip-confirmation" {
		t.Fatalf("log out should run on the second press: %v", *ran)
	}
}

func TestSessionSameLetterTwiceConfirms(t *testing.T) {
	ran, press := sessionRig(t)
	m, _ := press(NewSession(), "p")
	press(m, "p")
	if len(*ran) != 1 || strings.Join((*ran)[0], " ") != "systemctl poweroff" {
		t.Fatalf("p p should shut down: %v", *ran)
	}
}

func TestSessionAnotherKeyCancelsTheQuestion(t *testing.T) {
	ran, press := sessionRig(t)
	m, _ := press(NewSession(), "o")
	m, _ = press(m, "x") // not an action: cancels
	press(m, "enter")    // arms again, does not act
	if len(*ran) != 0 {
		t.Fatalf("nothing should have run: %v", *ran)
	}
}

func TestSessionOtherLetterMovesTheQuestion(t *testing.T) {
	ran, press := sessionRig(t)
	m, _ := press(NewSession(), "o")
	m, _ = press(m, "r") // asks about restart now, does not confirm log out
	if len(*ran) != 0 {
		t.Fatalf("a different letter must not confirm: %v", *ran)
	}
	press(m, "enter")
	if len(*ran) != 1 || strings.Join((*ran)[0], " ") != "systemctl reboot" {
		t.Fatalf("enter confirms the restart: %v", *ran)
	}
}

func TestSessionEscCloses(t *testing.T) {
	ran, press := sessionRig(t)
	_, cmd := press(NewSession(), "esc")
	if cmd == nil || len(*ran) != 0 {
		t.Fatal("esc closes and does nothing")
	}
}

func TestSessionViewHasNoRed(t *testing.T) {
	m := NewSession()
	m.armed = true
	v := m.View()
	for _, want := range []string{"Session", "Lock", "Log out", "Suspend", "Restart", "Shut down"} {
		if !strings.Contains(v, want) {
			t.Errorf("missing %q", want)
		}
	}
	if strings.Contains(v, "\x1b[31m") || strings.Contains(v, "38;5;1m") {
		t.Error("the confirmation must not be red")
	}
}
