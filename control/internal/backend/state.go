package backend

import (
	"encoding/json"
	"os"
	"path/filepath"
	"sync"
)

// DisplaySetting is what quarkos-control remembers about one screen, keyed by "Make Model Serial"
// (see Output.ID), so it survives the connector name changing (DP-3 today, DP-5 behind another dock
// port) and the screen being unplugged for weeks.
type DisplaySetting struct {
	Label     string  `json:"label"` // human name, for the list of screens that are remembered but not connected
	Enabled   bool    `json:"enabled"`
	Mode      string  `json:"mode"` // "2880x1800@120.000Hz", empty: sway's preferred mode
	Scale     float64 `json:"scale"`
	Transform string  `json:"transform"`
	X         int     `json:"x"`
	Y         int     `json:"y"`
}

// State is quarkos-control's own memory, ~/.local/state/quarkos/control/state.json. Wi-Fi networks,
// Bluetooth pairings and the sound defaults are remembered by NetworkManager, BlueZ and WirePlumber
// themselves; this file holds what no other tool keeps: the screen layout, and a copy of the power
// profile and sound choices that `quarkos-control apply` puts back at login if the system lost
// them.
type State struct {
	PowerProfile string                    `json:"power_profile,omitempty"`
	AudioOutput  string                    `json:"audio_output,omitempty"` // description of the chosen sink
	AudioInput   string                    `json:"audio_input,omitempty"`
	Displays     map[string]DisplaySetting `json:"displays,omitempty"`
	Mirror       *MirrorSetting            `json:"mirror,omitempty"`           // which screen is shown on which, by screen ID, restored at the start of a session
	Reviewed     map[string]bool           `json:"selinux_reviewed,omitempty"` // SELinux denials marked as seen, by group key
	Muted        []string                  `json:"log_muted,omitempty"`        // log patterns muted in the Logs section
}

var stateMu sync.Mutex

// StatePath is overridable for tests.
var StatePath = func() string {
	base := os.Getenv("XDG_STATE_HOME")
	if base == "" {
		base = filepath.Join(os.Getenv("HOME"), ".local", "state")
	}
	return filepath.Join(base, "quarkos", "control", "state.json")
}

func LoadState() State {
	stateMu.Lock()
	defer stateMu.Unlock()
	return loadState()
}

func loadState() State {
	var s State
	if b, err := os.ReadFile(StatePath()); err == nil {
		_ = json.Unmarshal(b, &s)
	}
	if s.Displays == nil {
		s.Displays = map[string]DisplaySetting{}
	}
	return s
}

// UpdateState loads, lets fn change, and atomically writes the state back.
func UpdateState(fn func(*State)) error {
	stateMu.Lock()
	defer stateMu.Unlock()
	s := loadState()
	fn(&s)
	return writeFileAtomic(StatePath(), mustJSON(s), 0o600)
}

func mustJSON(v any) []byte {
	b, _ := json.MarshalIndent(v, "", "  ")
	return append(b, '\n')
}

func writeFileAtomic(path string, data []byte, perm os.FileMode) error {
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return err
	}
	tmp, err := os.CreateTemp(filepath.Dir(path), ".tmp-*")
	if err != nil {
		return err
	}
	defer os.Remove(tmp.Name())
	if _, err := tmp.Write(data); err != nil {
		tmp.Close()
		return err
	}
	if err := tmp.Chmod(perm); err != nil {
		tmp.Close()
		return err
	}
	if err := tmp.Close(); err != nil {
		return err
	}
	return os.Rename(tmp.Name(), path)
}
