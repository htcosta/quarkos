package backend

import (
	"encoding/json"
	"strings"
	"testing"
)

// M4: outside text drawn in the terminal must not carry an OSC 52 (clipboard) or other escape.
func TestCleanDefusesEscapes(t *testing.T) {
	osc52 := "invoice\x1b]52;c;ZWNobyBwd25lZAo=\x07.pdf"
	for _, got := range []string{Clean(osc52), CleanLine(osc52)} {
		if strings.ContainsRune(got, '\x1b') || strings.ContainsRune(got, '\x07') {
			t.Errorf("escape survived cleaning: %q", got)
		}
	}
	if strings.ContainsAny(CleanLine("a\nb\tc"), "\n\t") {
		t.Errorf("CleanLine kept a newline or tab")
	}
	if Clean("line1\nline2") != "line1\nline2" {
		t.Errorf("Clean dropped a legitimate newline")
	}
	// a journal MESSAGE given as a byte array (non-UTF-8 path) is cleaned too
	if strings.ContainsRune(messageText(json.RawMessage("[27,93,53,50]")), '\x1b') {
		t.Errorf("messageText did not clean a byte-array message")
	}
}
