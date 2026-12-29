package backend

import (
	"strings"
	"testing"
)

func TestIdleRoundTrip(t *testing.T) {
	c := ParseIdle("# comment\nlock_battery=120\ndisplay_ac=0\nbogus=5\nsuspend_battery=abc\nlock_ac=-4\n")
	if c.LockBattery != 120 || c.DisplayAC != 0 || c.LockAC != DefaultIdle.LockAC || c.SuspendBattery != DefaultIdle.SuspendBattery {
		t.Fatalf("bad numbers and unknown keys must be ignored: %+v", c)
	}
	if again := ParseIdle(c.Render()); again != c {
		t.Fatalf("render then parse changed it: %+v vs %+v", again, c)
	}
	if ParseIdle("") != DefaultIdle {
		t.Fatal("an empty file is the defaults")
	}
}

func TestLidParsingFollowsLogind(t *testing.T) {
	c := ParseLid("[Login]\nHandleLidSwitch=lock\n")
	if c.Lid != "lock" || c.LidAC != "lock" || c.Docked != "ignore" || c.PowerKey != "poweroff" {
		t.Fatalf("an unset external-power value is the same as HandleLidSwitch: %+v", c)
	}
	c.LidAC, c.PowerKey = "suspend", "ignore"
	if again := ParseLid(c.Render()); again != c {
		t.Fatalf("%+v vs %+v", again, c)
	}
}

func TestAdminSteps(t *testing.T) {
	s := WriteFileStep("Lid", "/etc/systemd/logind.conf.d/50-x.conf", "[Login]\nHandleLidSwitch=suspend\n", ReloadLogind)
	for _, want := range []string{"install -d -m 0755 '/etc/systemd/logind.conf.d'", "cat > '/etc/systemd/logind.conf.d/50-x.conf' <<'QUARKOS_EOF_", "HandleLidSwitch=suspend", "systemctl kill -s HUP systemd-logind"} {
		if !strings.Contains(s.Script, want) {
			t.Errorf("script lacks %q:\n%s", want, s.Script)
		}
	}
	// install and cat are separate lines, not an && chain, so a failed install stops the shell
	if strings.Contains(s.Script, "&& cat") {
		t.Errorf("install and cat must not be chained with &&:\n%s", s.Script)
	}
	cmd := AdminCommand([]AdminStep{s})
	if cmd.Args[0] != "run0" || cmd.Args[1] != "--background=" || cmd.Args[2] != "sh" || !strings.HasPrefix(cmd.Args[4], "set -e\n") {
		t.Fatalf("%v", cmd.Args)
	}
	lim := ChargeLimitStep("/sys/class/power_supply/BAT0", 80)
	if !strings.Contains(lim.Body, "w- /sys/class/power_supply/BAT0/charge_control_end_threshold - - - - 80") ||
		!strings.Contains(lim.Body, "start_threshold - - - - 75") {
		t.Fatalf("%s", lim.Body)
	}
	// at run time the start level goes to 0 first, so the firmware never sees start >= stop
	i0 := strings.Index(lim.Script, "echo 0 >")
	if strings.HasSuffix(strings.TrimSpace(lim.Script), "]") || strings.Contains(lim.Script, "] && ") {
		t.Fatalf("a script ending in a false test would look failed under set -e:\n%s", lim.Script)
	}
	iStop := strings.Index(lim.Script, "echo 80 >")
	iStart := strings.Index(lim.Script, "echo 75 >")
	if !(i0 >= 0 && i0 < iStop && iStop < iStart) {
		t.Fatalf("order of writes:\n%s", lim.Script)
	}
	off := ChargeLimitStep("/sys/class/power_supply/BAT0", 100)
	if !strings.Contains(off.Script, "rm -f '/etc/tmpfiles.d/50-quarkos-battery.conf'") || !strings.Contains(off.Script, "echo 100 >") {
		t.Fatalf("%s", off.Script)
	}
}

func TestSuspendDefaultsAndNever(t *testing.T) {
	if DefaultIdle.SuspendBattery != 900 || DefaultIdle.SuspendAC != 0 {
		t.Fatalf("defaults %+v", DefaultIdle)
	}
	if c := ParseIdle("suspend_battery=0\nsuspend_ac=1800\n"); c.SuspendBattery != 0 || c.SuspendAC != 1800 {
		t.Fatalf("parsed %+v", c)
	}
}

func TestDimDefaultsAndParsing(t *testing.T) {
	if DefaultIdle.DimBattery != 30 || DefaultIdle.DimAC != 0 {
		t.Fatalf("defaults %+v", DefaultIdle)
	}
	c := ParseIdle("dim_battery=15\ndim_ac=120\n")
	if c.DimBattery != 15 || c.DimAC != 120 {
		t.Fatalf("parsed %+v", c)
	}
	if !strings.Contains(c.Render(), "dim_battery=15") {
		t.Fatal("not written")
	}
}
