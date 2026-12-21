package backend

import (
	"os"
	"os/exec"
	"strconv"
	"strings"
)

// EtcDriftFile is the summary that quarkos check etc writes (a root timer, world readable):
//
//	checked=<UTC time>  changed=<n>  watched=<n>  ---
//
// then one line per file: "~ path" (changed or new) or "- path" (removed), with a "!" after the
// sign when the file is in a place that matters.
var EtcDriftFile = "/var/lib/quarkos/etc-drift"

// EtcChange is one file of /etc that differs from the baseline.
type EtcChange struct {
	Path    string
	Removed bool
	Watched bool
}

// EtcDrift is the state of /etc against the install-time baseline.
type EtcDrift struct {
	Known   bool // a scan has run
	Checked string
	Changed int
	Watched int
	Files   []EtcChange
}

// ReadEtcDrift reads the summary; Known is false when there is none yet.
func ReadEtcDrift() EtcDrift {
	path := EtcDriftFile
	if v := os.Getenv("QUARKOS_ETC_DRIFT"); v != "" { // used by the tests and the tmux walk
		path = v
	}
	b, err := os.ReadFile(path)
	if err != nil {
		return EtcDrift{}
	}
	return ParseEtcDrift(string(b))
}

// ParseEtcDrift parses the text of the summary file.
func ParseEtcDrift(text string) EtcDrift {
	d := EtcDrift{Known: true}
	inList := false
	for _, line := range strings.Split(text, "\n") {
		if inList {
			if len(line) < 3 {
				continue
			}
			c := EtcChange{Removed: line[0] == '-'}
			rest := line[1:]
			if strings.HasPrefix(rest, "!") {
				c.Watched = true
				rest = rest[1:]
			}
			c.Path = strings.TrimSpace(rest)
			if c.Path != "" {
				d.Files = append(d.Files, c)
			}
			continue
		}
		switch {
		case line == "---":
			inList = true
		case strings.HasPrefix(line, "checked="):
			d.Checked = strings.TrimPrefix(line, "checked=")
		case strings.HasPrefix(line, "changed="):
			d.Changed, _ = strconv.Atoi(strings.TrimPrefix(line, "changed="))
		case strings.HasPrefix(line, "watched="):
			d.Watched, _ = strconv.Atoi(strings.TrimPrefix(line, "watched="))
		}
	}
	return d
}

// EtcDriftAcceptCommand is the command that takes the present state of /etc as the new baseline; it
// asks for the administrator password itself, so it is run with the interface suspended (it
// has the terminal).
func EtcDriftAcceptCommand() *exec.Cmd {
	return exec.Command("/usr/bin/quarkos", "check", "etc", "accept")
}
