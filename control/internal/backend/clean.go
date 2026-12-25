package backend

import (
	"strings"
	"unicode"
)

// Clean replaces control characters in text that comes from outside (a journal message, an SSID, a
// file name, a release note) with the replacement character, so an escape sequence drawn in the
// terminal cannot move the cursor or write the clipboard (OSC 52). Tab and line break are kept, for
// text that is shown over several lines.
func Clean(s string) string {
	return strings.Map(func(r rune) rune {
		if r == '\n' || r == '\t' {
			return r
		}
		if unicode.IsControl(r) {
			return '�'
		}
		return r
	}, s)
}

// CleanLine is Clean for a value shown on one line (an SSID, a file name in a list): tab and line
// break are replaced too, so nothing can break the layout.
func CleanLine(s string) string {
	return strings.Map(func(r rune) rune {
		if unicode.IsControl(r) {
			return '�'
		}
		return r
	}, s)
}
