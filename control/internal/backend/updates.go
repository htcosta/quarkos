package backend

import (
	"context"
	"encoding/json"
	"os"
	"sort"
	"strconv"
	"strings"
	"time"
)

// The Updates section: the quarkos image (what quarkos-os-status.timer found out as root and wrote
// down) and the mise tools of the person at the keyboard.

// OSStatusFile, OSReleaseFile and ProcStatFile are overridable for tests.
var (
	OSStatusFile  = "/var/lib/quarkos/os-status"
	OSReleaseFile = "/etc/os-release"
	ProcStatFile  = "/proc/stat"
)

type OSStatus struct {
	Checked time.Time `json:"checked"`
	Update  string    `json:"update"` // none, available, staged, unknown, stale
	Image   string    `json:"image"`
	Version string    `json:"version"`
	Built   string    `json:"built"`
	// Staging: quarkos-os-status downloads a newer image by itself (stage=on) and keeps it staged
	// until the next restart.
	StagedVersion string `json:"staged_version"`
	Stage         string `json:"stage"` // on or off (/etc/quarkos/updates.conf)
	// "", metered (not downloaded on a metered connection) or failed
	StageNote string `json:"stage_note"`
}

// ParseOSStatus reads the key=value file quarkos-os-status writes.
func ParseOSStatus(s string) OSStatus {
	st := OSStatus{Update: "unknown"}
	for _, l := range strings.Split(s, "\n") {
		k, v, ok := strings.Cut(strings.TrimSpace(l), "=")
		if !ok {
			continue
		}
		switch k {
		case "checked":
			st.Checked, _ = time.Parse(time.RFC3339, v)
		case "update":
			st.Update = v
		case "image":
			st.Image = v
		case "version":
			st.Version = v
		case "built":
			st.Built = v
		case "staged_version":
			st.StagedVersion = v
		case "stage":
			st.Stage = v
		case "stage_note":
			st.StageNote = v
		}
	}
	return st
}

// OSNotesFile holds what is new in the image that is staged or available: quarkos-os-status
// writes it with the same timer (the changes label of that image, one line each) and removes it
// when there is nothing newer.
var OSNotesFile = "/var/lib/quarkos/os-notes"

// ReadOSNotes is false when there is no note for a newer image.
func ReadOSNotes() (string, bool) {
	b, err := os.ReadFile(OSNotesFile)
	if err != nil || strings.TrimSpace(string(b)) == "" {
		return "", false
	}
	return Clean(string(b)), true
}

// ReadOSStatus is false when the check has never run. The version is the one of the running system.
// A check from before this boot is "stale": only its time and the stage setting are kept.
func ReadOSStatus() (OSStatus, bool) {
	b, err := os.ReadFile(OSStatusFile)
	if err != nil {
		return OSStatus{}, false
	}
	st := ParseOSStatus(string(b))
	if st.Checked.Unix() < bootTime() {
		st = OSStatus{Update: "stale", Checked: st.Checked, Stage: st.Stage}
	}
	if v := fileValue(OSReleaseFile, "IMAGE_VERSION="); v != "" {
		st.Version = strings.Trim(v, `"`)
	}
	return st, true
}

// bootTime is the start of this boot in Unix seconds, 0 when it cannot be read.
func bootTime() int64 {
	t, _ := strconv.ParseInt(fileValue(ProcStatFile, "btime "), 10, 64)
	return t
}

// fileValue is the rest of the first line of the file that starts with prefix.
func fileValue(path, prefix string) string {
	b, _ := os.ReadFile(path)
	for _, l := range strings.Split(string(b), "\n") {
		if v, ok := strings.CutPrefix(l, prefix); ok {
			return v
		}
	}
	return ""
}

// MiseTool is one tool of the global list whose installed version is behind, or which is not
// installed at all (Missing). mise already compares with the newest release that is old enough for
// minimum_release_age (7 days), so a newer release that is younger does not show up here.
type MiseTool struct {
	Name      string `json:"name"`
	Current   string `json:"current"`
	Latest    string `json:"latest"`
	Requested string `json:"requested"`
	Missing   bool   `json:"-"`
}

// ParseMiseOutdated reads `mise outdated --json`: an object keyed by tool name.
func ParseMiseOutdated(js string) ([]MiseTool, error) {
	var m map[string]MiseTool
	if err := json.Unmarshal([]byte(js), &m); err != nil {
		return nil, err
	}
	var ts []MiseTool
	for name, t := range m {
		if t.Name == "" {
			t.Name = name
		}
		// npm tools are installed as "26.6.0~aube~<hash>": the same version as "26.6.0", not an older one
		if base, _, _ := strings.Cut(t.Current, "~"); t.Current != "" && base == t.Latest {
			continue
		}
		t.Missing = t.Current == ""
		ts = append(ts, t)
	}
	sort.Slice(ts, func(i, j int) bool { return ts[i].Name < ts[j].Name })
	return ts, nil
}

// MiseOutdated asks mise (it queries the registries, so it can take a few seconds).
func MiseOutdated() ([]MiseTool, error) {
	ctx, cancel := context.WithTimeout(context.Background(), 90*time.Second)
	defer cancel()
	// from the home folder: mise answers for the config of the folder it is in, and this is about the
	// global one
	out, err := Run(ctx, "", "sh", "-c", `cd "$HOME" && exec mise outdated --json --no-header`)
	if err != nil && strings.TrimSpace(out) == "" {
		return nil, err
	}
	if strings.TrimSpace(out) == "" {
		return nil, nil
	}
	return ParseMiseOutdated(out)
}

func HaveMise() bool {
	_, err := run("mise", "--version")
	return err == nil
}
