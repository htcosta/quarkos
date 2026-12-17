package backend

import (
	"strconv"
	"strings"
)

// Brightness is the built-in panel's backlight, through brightnessctl.
type Brightness struct {
	Device  string `json:"device"`
	Percent int    `json:"percent"`
}

// ParseBrightness reads `brightnessctl -m` ("intel_backlight,backlight,5000,80%,6250"), taking the
// first backlight (not LED) device.
func ParseBrightness(out string) (Brightness, bool) {
	for _, l := range strings.Split(out, "\n") {
		f := strings.Split(strings.TrimSpace(l), ",")
		if len(f) < 5 || f[1] != "backlight" {
			continue
		}
		p, err := strconv.Atoi(strings.TrimSuffix(f[3], "%"))
		if err != nil {
			continue
		}
		return Brightness{Device: f[0], Percent: p}, true
	}
	return Brightness{}, false
}

func ReadBrightness() (Brightness, bool) {
	out, err := run("brightnessctl", "-m")
	if err != nil {
		return Brightness{}, false
	}
	return ParseBrightness(out)
}

// StepBrightness changes the backlight by delta percent points and never to zero (a black screen is
// not a setting).
func StepBrightness(delta int) error {
	arg := strconv.Itoa(abs(delta)) + "%+"
	if delta < 0 {
		arg = strconv.Itoa(abs(delta)) + "%-"
	}
	_, err := run("brightnessctl", "--min-value=1", "--class=backlight", "set", arg)
	return err
}

func abs(n int) int {
	if n < 0 {
		return -n
	}
	return n
}
