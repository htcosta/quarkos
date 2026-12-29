package main

import (
	"bytes"
	"strings"
	"testing"

	"quarkos/control/internal/ui"
)

func TestUsageIsPlainWhenNotATerminal(t *testing.T) {
	var b bytes.Buffer
	usage(&b, 80)
	out := b.String()
	if strings.Contains(out, "\033[") {
		t.Fatal("colour in output that is not a terminal")
	}
	for _, want := range []string{"usage  quarkos-control [SECTION | COMMAND]", "commands", "sections", "examples"} {
		if !strings.Contains(out, want) {
			t.Errorf("usage lacks %q", want)
		}
	}
	for _, line := range strings.Split(out, "\n") {
		if len([]rune(line)) > 80 {
			t.Errorf("wider than 80 columns: %q", line)
		}
	}
}

func TestUsageNamesOnlyRealSections(t *testing.T) {
	app := ui.New("")
	for _, g := range sectionGroups {
		for _, name := range strings.Fields(g[1]) {
			if !app.Has(name) {
				t.Errorf("usage names %q, which is not a section", name)
			}
		}
	}
}

func TestFailShowsTheFix(t *testing.T) {
	t.Setenv("LANG", "en_US.UTF-8")
	t.Setenv("LC_ALL", "")
	t.Setenv("LC_CTYPE", "")
	t.Setenv("TERM", "xterm")
	t.Setenv("QUARKOS_UI_COLOR", "")
	var b bytes.Buffer
	fail(&b, "quarkos-control has no section 'x'", "quarkos-control --help")
	if got, want := b.String(), "✗ quarkos-control has no section 'x'\n  fix   quarkos-control --help\n"; got != want {
		t.Errorf("got %q, want %q", got, want)
	}
}
