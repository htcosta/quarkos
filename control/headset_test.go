package main

import (
	"context"
	"strings"
	"testing"

	"quarkos/control/internal/backend"
)

func TestHeadsetBar(t *testing.T) {
	if got := headsetBar([]backend.Headset{{Name: "Buds"}}); got != `{"text":""}` {
		t.Errorf("music mode shows %s", got)
	}
	got := headsetBar([]backend.Headset{{Name: "Speaker"}, {Name: "Buds", Call: true}})
	if !strings.Contains(got, `"class":"call"`) || !strings.Contains(got, "Buds: headset microphone on") {
		t.Errorf("call mode shows %s", got)
	}
}

func TestHeadsetToggleWithoutHeadset(t *testing.T) {
	var calls []string
	old := backend.Run
	defer func() { backend.Run = old }()
	backend.Run = func(_ context.Context, _ string, name string, args ...string) (string, error) {
		calls = append(calls, name+" "+strings.Join(args, " "))
		if name == "pw-dump" {
			return "[]", nil
		}
		return "", nil
	}
	if err := headsetToggle(); err != nil {
		t.Fatal(err)
	}
	got := strings.Join(calls, "; ")
	if !strings.Contains(got, "No Bluetooth headset") || strings.Contains(got, "set-profile") {
		t.Errorf("calls: %s", got)
	}
}
