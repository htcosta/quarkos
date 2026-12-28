package backend

import (
	"crypto/rand"
	"encoding/hex"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
)

// The settings of the Power section that are not the power profile: when the screen locks, switches
// off and the computer suspends (a file in the user's own folder, read by the idle handler), and
// what closing the lid, pressing the power button and the battery charge limit do (system files,
// written through run0).

// IdleConfig holds idle timeouts in seconds, 0 meaning never, for each power source.
type IdleConfig struct {
	LockBattery, LockAC       int
	DisplayBattery, DisplayAC int
	SuspendBattery, SuspendAC int
	DimBattery, DimAC         int // the backlight goes down to 30 % after this long without input
}

// DefaultIdle is what the idle handler does without a file.
var DefaultIdle = IdleConfig{LockBattery: 300, LockAC: 300, DisplayBattery: 600, DisplayAC: 600, SuspendBattery: 900, DimBattery: 30}

// IdlePath is overridable for tests.
var IdlePath = func() string {
	base := os.Getenv("XDG_CONFIG_HOME")
	if base == "" {
		base = filepath.Join(os.Getenv("HOME"), ".config")
	}
	return filepath.Join(base, "quarkos", "idle.conf")
}

func (c *IdleConfig) fields() map[string]*int {
	return map[string]*int{
		"lock_battery": &c.LockBattery, "lock_ac": &c.LockAC,
		"display_battery": &c.DisplayBattery, "display_ac": &c.DisplayAC,
		"suspend_battery": &c.SuspendBattery, "suspend_ac": &c.SuspendAC,
		"dim_battery": &c.DimBattery, "dim_ac": &c.DimAC,
	}
}

// ParseIdle reads key=value lines on top of the defaults. Unknown keys and bad numbers are ignored,
// so a hand-edited file cannot break the session.
func ParseIdle(s string) IdleConfig {
	c := DefaultIdle
	f := c.fields()
	for _, l := range strings.Split(s, "\n") {
		l = strings.TrimSpace(l)
		if l == "" || strings.HasPrefix(l, "#") {
			continue
		}
		k, v, ok := strings.Cut(l, "=")
		if !ok {
			continue
		}
		if p, known := f[strings.TrimSpace(k)]; known {
			if n, err := strconv.Atoi(strings.TrimSpace(v)); err == nil && n >= 0 {
				*p = n
			}
		}
	}
	return c
}

func LoadIdle() IdleConfig {
	b, err := os.ReadFile(IdlePath())
	if err != nil {
		return DefaultIdle
	}
	return ParseIdle(string(b))
}

func (c IdleConfig) Render() string {
	f := c.fields()
	keys := make([]string, 0, len(f))
	for k := range f {
		keys = append(keys, k)
	}
	sort.Strings(keys)
	var b strings.Builder
	b.WriteString("# Written by quarkos-control (Power). Seconds, 0 means never. the idle handler reads this file.\n")
	for _, k := range keys {
		fmt.Fprintf(&b, "%s=%d\n", k, *f[k])
	}
	return b.String()
}

func SaveIdle(c IdleConfig) error { return writeFileAtomic(IdlePath(), []byte(c.Render()), 0o644) }

// LidConfig is what systemd-logind does on each event: ignore, lock, suspend or poweroff.
type LidConfig struct{ Lid, LidAC, Docked, PowerKey string }

// DefaultLid is systemd's own default, which applies when there is no file.
var DefaultLid = LidConfig{Lid: "suspend", LidAC: "suspend", Docked: "ignore", PowerKey: "poweroff"}

var LidChoices = []string{"ignore", "lock", "suspend", "poweroff"}

const (
	LidFile     = "/etc/systemd/logind.conf.d/50-quarkos-power.conf"
	BatteryFile = "/etc/tmpfiles.d/50-quarkos-battery.conf"
)

// LidPath is overridable for tests.
var LidPath = LidFile

func ParseLid(s string) LidConfig {
	c := DefaultLid
	seenAC := false
	for _, l := range strings.Split(s, "\n") {
		k, v, ok := strings.Cut(strings.TrimSpace(l), "=")
		if !ok {
			continue
		}
		v = strings.TrimSpace(v)
		switch strings.TrimSpace(k) {
		case "HandleLidSwitch":
			c.Lid = v
		case "HandleLidSwitchExternalPower":
			c.LidAC, seenAC = v, true
		case "HandleLidSwitchDocked":
			c.Docked = v
		case "HandlePowerKey":
			c.PowerKey = v
		}
	}
	if !seenAC { // logind: unset means "the same as HandleLidSwitch"
		c.LidAC = c.Lid
	}
	return c
}

func LoadLid() LidConfig {
	b, err := os.ReadFile(LidPath)
	if err != nil {
		return DefaultLid
	}
	return ParseLid(string(b))
}

func (c LidConfig) Render() string {
	return fmt.Sprintf("# Written by quarkos-control (Power).\n[Login]\nHandleLidSwitch=%s\nHandleLidSwitchExternalPower=%s\nHandleLidSwitchDocked=%s\nHandlePowerKey=%s\n",
		c.Lid, c.LidAC, c.Docked, c.PowerKey)
}

// ChargeLimitFile renders the tmpfiles.d lines that set the limit at every boot: the stop level
// first (the start level still has its default of 0 then, so it is always below it), then charging
// resumes 5 points below. Both lines are "w-": a computer without one of the two thresholds skips
// that line instead of failing.
func ChargeLimitFile(dir string, stop int) string {
	return fmt.Sprintf("# Written by quarkos-control (Power): stop charging at %d%%.\nw- %s/charge_control_end_threshold - - - - %d\nw- %s/charge_control_start_threshold - - - - %d\n",
		stop, dir, stop, dir, max(stop-5, 0))
}

// AdminStep is one thing that needs the administrator: what it does in words, and the shell that
// does it.
type AdminStep struct {
	Title  string
	File   string // the file it writes, if any
	Body   string // what goes in the file, shown before the password is asked for
	Script string
}

// WriteFileStep writes content to path (and creates the folder), then runs after. The heredoc
// delimiter carries a random suffix, so no content can close it early and have the rest run as
// root, and install and cat are separate lines so a failed install stops the shell (AdminCommand
// runs under set -e, where a failure in the middle of an && chain does not).
func WriteFileStep(title, path, content, after string) AdminStep {
	eof := "QUARKOS_EOF_" + randHex()
	s := fmt.Sprintf("install -d -m 0755 %s\n", shq(filepath.Dir(path)))
	s += fmt.Sprintf("cat > %s <<'%s'\n%s%s\n", shq(path), eof, content, eof)
	if after != "" {
		s += after + "\n"
	}
	return AdminStep{Title: title, File: path, Body: content, Script: s}
}

// randHex is 16 hex characters for a unique heredoc delimiter. A read that fails leaves it all
// zeros, which is still a delimiter no generated file content contains.
func randHex() string {
	b := make([]byte, 8)
	_, _ = rand.Read(b)
	return hex.EncodeToString(b)
}

func shq(s string) string { return "'" + strings.ReplaceAll(s, "'", `'\''`) + "'" }

// AdminCommand runs the steps in one shell as root through run0, so the administrator password is
// asked for once.
func AdminCommand(steps []AdminStep) *exec.Cmd {
	var b strings.Builder
	b.WriteString("set -e\n")
	for _, s := range steps {
		b.WriteString(s.Script)
	}
	return exec.Command("run0", "--background=", "sh", "-c", b.String())
}

// ReloadLogind is what makes logind read the new file (a hangup, not a restart, so the session is
// untouched).
const ReloadLogind = "systemctl kill -s HUP systemd-logind"

// ChargeLimitStep sets the limit now and at every boot; 100 removes the file and restores the
// firmware's own behaviour. Changing the limit at run time sets the start level to 0 first, because
// the firmware refuses a start level at or above the stop level.
func ChargeLimitStep(dir string, stop int) AdminStep {
	// "if", not "[ ] &&": under set -e a last line that is a false test would make the whole command
	// look failed
	startSet := func(v int) string {
		return fmt.Sprintf("if [ -w %[1]s/charge_control_start_threshold ]; then echo %[2]d > %[1]s/charge_control_start_threshold; fi\n", dir, v)
	}
	if stop >= 100 {
		return AdminStep{Title: "Charge the battery fully again", File: BatteryFile, Body: "(the file is removed)\n",
			Script: fmt.Sprintf("rm -f %s\n", shq(BatteryFile)) + startSet(0) + fmt.Sprintf("echo 100 > %s/charge_control_end_threshold\n", dir)}
	}
	now := startSet(0) + fmt.Sprintf("echo %d > %s/charge_control_end_threshold\n", stop, dir) + startSet(max(stop-5, 0))
	return WriteFileStep(fmt.Sprintf("Stop charging at %d%%", stop), BatteryFile, ChargeLimitFile(dir, stop), now)
}
