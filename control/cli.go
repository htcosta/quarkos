// The command line prints like every other quarkos command: the shell side of that look is
// system_files/usr/share/quarkos/ui.sh, and this file follows it.
package main

import (
	"fmt"
	"io"
	"os"
	"strings"

	"github.com/charmbracelet/x/term"
)

// style holds the escape codes and glyphs for one output stream
type style struct {
	reset, good, bad, mute, acc, bold string
	ok, cross                         string
}

// styleFor gives colour only to a terminal (or with QUARKOS_UI_COLOR=1, for the tests)
func styleFor(w io.Writer) style {
	s := style{ok: "✓", cross: "✗"}
	locale := os.Getenv("LC_ALL")
	for _, k := range []string{"LC_CTYPE", "LANG"} {
		if locale == "" {
			locale = os.Getenv(k)
		}
	}
	up := strings.ToUpper(locale)
	if os.Getenv("TERM") == "linux" || (!strings.Contains(up, "UTF-8") && !strings.Contains(up, "UTF8")) {
		s.ok, s.cross = "ok", "x"
	}
	f, isFile := w.(*os.File)
	tty := isFile && term.IsTerminal(f.Fd()) && os.Getenv("NO_COLOR") == "" &&
		os.Getenv("TERM") != "" && os.Getenv("TERM") != "dumb"
	if tty || os.Getenv("QUARKOS_UI_COLOR") == "1" {
		s.reset, s.good, s.bad, s.mute = "\033[0m", "\033[32m", "\033[31m", "\033[90m"
		s.acc, s.bold = "\033[1;38;5;16m", "\033[1m"
	}
	return s
}

// fail prints what went wrong and, when one is given, the command that helps
func fail(w io.Writer, message, fix string) {
	s := styleFor(w)
	fmt.Fprintf(w, "%s%s%s %s\n", s.bad, s.cross, s.reset, message)
	if fix != "" {
		fmt.Fprintf(w, "  %sfix%s   %s%s%s\n", s.mute, s.reset, s.bold, fix, s.reset)
	}
}

// wrongLine is a command line that cannot be run: it ends with status 2
func wrongLine(message string) {
	fail(os.Stderr, message, "quarkos-control --help")
	os.Exit(2)
}

func done(w io.Writer, label, detail string) {
	s := styleFor(w)
	fmt.Fprintf(w, "%s%s%s %-13s %s%s%s\n", s.good, s.ok, s.reset, label, s.mute, detail, s.reset)
}

const dumpAreas = "wifi bluetooth screens vpn power sound state logs"

var sectionGroups = [][2]string{
	{"", "dashboard"},
	{"connect", "wifi bluetooth network vpn firewall traffic"},
	{"devices", "sound displays power"},
	{"security", "security selinux logs"},
	{"system", "hardware updates backup trash"},
}

func usage(w io.Writer, width int) {
	s := styleFor(w)
	name, note := "quarkos-control", "the control center of the machine"
	pad := max(width-len(name)-len(note)-2, 2)
	fmt.Fprintf(w, "%s%s%s%*s%s%s%s\n\n", s.acc, name, s.reset, pad, "", s.mute, note, s.reset)
	fmt.Fprintf(w, "%susage%s  quarkos-control [SECTION | COMMAND]\n\n", s.mute, s.reset)
	section := func(title string) { fmt.Fprintf(w, "%s%s%s\n", s.acc, title, s.reset) }
	row := func(col int, left, right string) {
		fmt.Fprintf(w, "  %s%-*s%s %s%s%s\n", s.bold, col, left, s.reset, s.mute, right, s.reset)
	}
	section("commands")
	row(26, "session", "lock, log out, suspend, restart, shut down")
	row(26, "apply", "restore the saved power profile and sound devices")
	row(26, "headset toggle", "music or call mode of a Bluetooth headset (Super+m)")
	row(26, "backup run JOB", "run a backup job now, as the timer does")
	row(26, "backup restic JOB -- ARGS", "restic, in the service that has the job's keys")
	row(26, "dump AREA", "what the program sees, as JSON (for debugging)")
	row(26, "--version", "the version of the program")
	fmt.Fprintln(w)
	section("sections")
	for _, g := range sectionGroups {
		row(9, g[0], g[1])
	}
	fmt.Fprintln(w)
	section("dump areas")
	row(9, "", dumpAreas)
	fmt.Fprintln(w)
	section("examples")
	for _, e := range []string{"quarkos-control vpn", "quarkos-control backup run home"} {
		fmt.Fprintf(w, "  %s%s%s\n", s.bold, e, s.reset)
	}
	fmt.Fprintf(w, "\nWith no argument it opens the dashboard. %sqctl%s is the short name.\n", s.bold, s.reset)
}

func terminalWidth() int {
	if w, _, err := term.GetSize(os.Stdout.Fd()); err == nil && w > 0 {
		return w
	}
	return 80
}
