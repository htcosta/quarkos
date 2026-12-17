package backend

import (
	"errors"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"time"
)

// Profile is one power profile of power-profiles-daemon, under the name quarkos-control shows.
type Profile struct {
	Name   string `json:"name"`  // power-saver, balanced, performance
	Label  string `json:"label"` // the same as Name: the daemon's own words, nothing renamed
	Active bool   `json:"active"`
}

// ProfileLabel is the name shown for a profile: the daemon's own (power-saver, balanced,
// performance), so what the screen says is what powerprofilesctl and every other tool say.
func ProfileLabel(name string) string { return name }

var profileLine = regexp.MustCompile(`^(\*| ) ([a-z-]+):\s*$`)

// ParseProfiles parses `powerprofilesctl list`, in the order the daemon reports it (it lists
// performance first; quarkos-control reorders).
func ParseProfiles(out string) []Profile {
	var ps []Profile
	for _, line := range strings.Split(out, "\n") {
		if g := profileLine.FindStringSubmatch(strings.TrimRight(line, " \t")); g != nil {
			ps = append(ps, Profile{Name: g[2], Label: ProfileLabel(g[2]), Active: g[1] == "*"})
		}
	}
	order := map[string]int{"power-saver": 0, "balanced": 1, "performance": 2}
	for i := 1; i < len(ps); i++ { // insertion sort, three items
		for j := i; j > 0 && order[ps[j].Name] < order[ps[j-1].Name]; j-- {
			ps[j], ps[j-1] = ps[j-1], ps[j]
		}
	}
	return ps
}

func ListProfiles() ([]Profile, error) {
	out, err := run("powerprofilesctl", "list")
	if err != nil {
		return nil, err
	}
	ps := ParseProfiles(out)
	if len(ps) == 0 {
		return nil, errors.New("power-profiles-daemon reports no profiles")
	}
	return ps, nil
}

// SetProfile selects a profile by the daemon's name and remembers it for `quarkos-control apply`.
func SetProfile(name string) error {
	if _, err := run("powerprofilesctl", "set", name); err != nil {
		return err
	}
	return UpdateState(func(s *State) { s.PowerProfile = name })
}

// Battery is the first battery's charge and state, and whether mains power is connected.
type Battery struct {
	Present    bool    `json:"present"`
	Percent    int     `json:"percent"`
	Status     string  `json:"status"` // Charging, Discharging, Full, Not charging
	AC         bool    `json:"ac"`
	PowerW     float64 `json:"power_w"`       // what it is giving or taking right now, 0 when unknown
	NowWh      float64 `json:"now_wh"`        // energy in it now
	FullWh     float64 `json:"full_wh"`       // energy when full today
	DesignWh   float64 `json:"design_wh"`     // energy when full, new
	Cycles     int     `json:"cycles"`        // charge cycles, -1 when the firmware does not say
	StartLimit int     `json:"start_limit"`   // charging starts below this percent, -1 when not supported
	StopLimit  int     `json:"stop_limit"`    // charging stops at this percent, -1 when not supported
	Dir        string  `json:"dir,omitempty"` // the sysfs directory, for writing the limits
}

// Health is the full-charge energy as a percentage of the design energy, 0 when unknown.
func (b Battery) Health() int {
	if b.DesignWh <= 0 || b.FullWh <= 0 {
		return 0
	}
	return int(b.FullWh*100/b.DesignWh + 0.5)
}

// Remaining is the estimated time to empty (discharging) or to full (charging), 0 when it cannot be
// told.
func (b Battery) Remaining() time.Duration {
	if b.PowerW < 0.5 {
		return 0
	}
	var wh float64
	switch b.Status {
	case "Discharging":
		wh = b.NowWh
	case "Charging":
		wh = b.FullWh - b.NowWh
	default:
		return 0
	}
	if wh <= 0 {
		return 0
	}
	return time.Duration(wh / b.PowerW * float64(time.Hour))
}

// SysPowerSupply is overridable for tests.
var SysPowerSupply = "/sys/class/power_supply"

func readNum(path string) (float64, bool) {
	v, err := strconv.ParseFloat(readTrim(path), 64)
	return v, err == nil
}

func ReadBattery() Battery {
	b := Battery{Cycles: -1, StartLimit: -1, StopLimit: -1}
	entries, _ := filepath.Glob(filepath.Join(SysPowerSupply, "*"))
	for _, e := range entries {
		typ := readTrim(filepath.Join(e, "type"))
		switch typ {
		case "Mains":
			if readTrim(filepath.Join(e, "online")) == "1" {
				b.AC = true
			}
		case "Battery":
			if b.Present {
				continue
			}
			b.Present = true
			b.Dir = e
			b.Percent, _ = strconv.Atoi(readTrim(filepath.Join(e, "capacity")))
			b.Status = readTrim(filepath.Join(e, "status"))
			volt, _ := readNum(filepath.Join(e, "voltage_now")) // microvolts
			toWh := func(energy, charge string) float64 {
				if v, ok := readNum(filepath.Join(e, energy)); ok {
					return v / 1e6
				}
				if v, ok := readNum(filepath.Join(e, charge)); ok && volt > 0 {
					return v / 1e6 * volt / 1e6 // microamp-hours times volts
				}
				return 0
			}
			b.NowWh = toWh("energy_now", "charge_now")
			b.FullWh = toWh("energy_full", "charge_full")
			b.DesignWh = toWh("energy_full_design", "charge_full_design")
			if v, ok := readNum(filepath.Join(e, "power_now")); ok {
				b.PowerW = v / 1e6
			} else if cur, ok := readNum(filepath.Join(e, "current_now")); ok && volt > 0 {
				b.PowerW = cur / 1e6 * volt / 1e6
			}
			if v, ok := readNum(filepath.Join(e, "cycle_count")); ok && v >= 0 {
				b.Cycles = int(v)
			}
			if v, ok := readNum(filepath.Join(e, "charge_control_start_threshold")); ok {
				b.StartLimit = int(v)
			}
			if v, ok := readNum(filepath.Join(e, "charge_control_end_threshold")); ok {
				b.StopLimit = int(v)
			}
		}
	}
	return b
}

func readTrim(path string) string {
	b, err := os.ReadFile(path)
	if err != nil {
		return ""
	}
	return strings.TrimSpace(string(b))
}
