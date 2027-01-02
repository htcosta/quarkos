package backend

import (
	"context"
	"errors"
	"maps"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestSplitTerse(t *testing.T) {
	got := splitTerse(`*:My\:Net:80:WPA2:AA\:BB\:CC\:DD\:EE\:FF`)
	want := []string{"*", "My:Net", "80", "WPA2", "AA:BB:CC:DD:EE:FF"}
	if strings.Join(got, "|") != strings.Join(want, "|") {
		t.Fatalf("got %q want %q", got, want)
	}
}

func TestParseWifiList(t *testing.T) {
	out := `*:Home:82:WPA2:AA\:00\:00\:00\:00\:01
 :Home:61:WPA2:AA\:00\:00\:00\:00\:02
 :Cafe:44:--:BB\:00\:00\:00\:00\:01
 :Office:90:WPA2 802.1X:CC\:00\:00\:00\:00\:01
 ::30:WPA2:DD\:00\:00\:00\:00\:01
 :Neighbour:70:WPA2 WPA3:EE\:00\:00\:00\:00\:01
`
	nets := ParseWifiList(out, map[string]bool{"Neighbour": true})
	var names []string
	for _, n := range nets {
		names = append(names, n.SSID)
	}
	if got := strings.Join(names, ","); got != "Home,Neighbour,Office,Cafe" {
		t.Fatalf("order/dedupe: %s", got)
	}
	if !nets[0].InUse || nets[0].Signal != 82 {
		t.Errorf("in-use network should be the 82 percent one: %+v", nets[0])
	}
	if !nets[1].Saved || nets[1].Open() {
		t.Errorf("saved flag: %+v", nets[1])
	}
	if !nets[2].Enterprise() {
		t.Errorf("enterprise not detected: %+v", nets[2])
	}
	if !nets[3].Open() {
		t.Errorf("open network: %+v", nets[3])
	}
}

func TestParseSavedWifi(t *testing.T) {
	s := ParseSavedWifi("Home:802-11-wireless\nWired connection 1:802-3-ethernet\nlo:loopback\nCafe\\: guest:802-11-wireless\n")
	if !s["Home"] || !s["Cafe: guest"] || s["Wired connection 1"] {
		t.Fatalf("%v", s)
	}
}

func TestBars(t *testing.T) {
	if Bars(90) != "▂▄▆█" || Bars(40) != "▂▄  " || Bars(0) != "    " {
		t.Fatalf("%q %q %q", Bars(90), Bars(40), Bars(0))
	}
}

func TestMergeDevices(t *testing.T) {
	all := `Device 00:11:22:33:44:55 WH-1000XM4
Device 00:11:22:33:44:66 Logitech MX Keys
Device 4C-2A-11-22-33-44 4C-2A-11-22-33-44
Device AA:BB:CC:DD:EE:FF 
Device 12:34:56:78:9A:BC Pixel 8
`
	paired := "Device 00:11:22:33:44:55 WH-1000XM4\nDevice 00:11:22:33:44:66 Logitech MX Keys\n"
	trusted := paired
	connected := "Device 00:11:22:33:44:55 WH-1000XM4\n"
	devs := MergeDevices(all, paired, trusted, connected)
	var names []string
	for _, d := range devs {
		names = append(names, d.Name)
	}
	if got := strings.Join(names, ","); got != "WH-1000XM4,Logitech MX Keys,Pixel 8" {
		t.Fatalf("got %s", got)
	}
	if !devs[0].Connected || !devs[0].Paired || !devs[0].Trusted || devs[2].Paired {
		t.Errorf("flags: %+v", devs)
	}
}

func TestParseBtShow(t *testing.T) {
	st := ParseBtShow("Controller 11:22:33:44:55:66 (public)\n\tName: laptop\n\tPowered: yes\n\tDiscovering: no\n")
	if !st.Present || !st.Powered || st.Discovering {
		t.Fatalf("%+v", st)
	}
	if ParseBtShow("No default controller available\n").Present {
		t.Fatal("no controller must not be present")
	}
}

func TestClassifyPairLine(t *testing.T) {
	cases := []struct{ line, kind string }{
		{"[agent] Confirm passkey 123456 (yes/no): ", "confirm"},
		{"[agent] Enter PIN code: ", "pin"},
		{"[agent] Enter passkey (number in 0-999999): ", "pin"},
		{"[agent] PIN code: 0000", "display"},
		{"[agent] Passkey: 654321", "display"},
		{"[agent] Authorize service 0000110b-0000-1000-8000-00805f9b34fb (yes/no): ", "confirm"},
		{"[CHG] Device 00:11:22:33:44:55 Paired: yes", ""},
		{"Pairing successful", "paired"},
		{"Connection successful", "done"},
		{"Failed to pair: org.bluez.Error.AuthenticationFailed", "fail"},
		{"Failed to connect: org.bluez.Error.Failed", "fail"},
		{"Device 00:11:22:33:44:55 not available", "fail"},
		{"\x1b[0;94m[bluetooth]\x1b[0m# ", ""},
	}
	for _, c := range cases {
		ev, ok := ClassifyPairLine(c.line)
		if (c.kind == "") == ok || ev.Kind != c.kind {
			t.Errorf("%q: got %q ok=%v want %q", c.line, ev.Kind, ok, c.kind)
		}
	}
}

const niriOutputs = `{
 "DP-3":{"name":"DP-3","make":"Dell Inc.","model":"U2720Q","serial":"ABC123","current_mode":null,"logical":null,
  "modes":[{"width":3840,"height":2160,"refresh_rate":60000,"is_preferred":true}]},
 "eDP-1":{"name":"eDP-1","make":"Lenovo Group Limited","model":"0x40BD","serial":null,"current_mode":0,
  "logical":{"x":0,"y":0,"width":1920,"height":1200,"scale":1.5,"transform":"Normal"},
  "modes":[{"width":2880,"height":1800,"refresh_rate":120000,"is_preferred":true},{"width":2880,"height":1800,"refresh_rate":60001,"is_preferred":false},{"width":2880,"height":1800,"refresh_rate":120000,"is_preferred":false},{"width":1920,"height":1200,"refresh_rate":60000,"is_preferred":false}]}
}`

func TestParseOutputs(t *testing.T) {
	outs, err := ParseOutputs(niriOutputs)
	if err != nil {
		t.Fatal(err)
	}
	if len(outs) != 2 || len(outs[0].Modes) != 3 {
		t.Fatalf("modes should be de-duplicated: %d outputs, %d modes", len(outs), len(outs[0].Modes))
	}
	if outs[0].Modes[0].String() != "2880x1800@120.000" || outs[0].Modes[1].Label() != "2880 x 1800  60 Hz" {
		t.Errorf("mode format: %s / %s", outs[0].Modes[0], outs[0].Modes[1].Label())
	}
	if outs[0].ID() != "Lenovo Group Limited 0x40BD Unknown" {
		t.Errorf("id: %q", outs[0].ID())
	}
	if outs[1].CurrentMode != nil || outs[1].Active {
		t.Errorf("disabled output: %+v", outs[1])
	}
}

func TestLogicalSizeAndPlace(t *testing.T) {
	outs, _ := ParseOutputs(niriOutputs)
	laptop, dell := outs[0], outs[1]
	dell.Active, dell.Scale = true, 1.5
	dell.CurrentMode = &dell.Modes[0]
	if w, h := dell.LogicalSize(); w != 2560 || h != 1440 {
		t.Fatalf("logical size %dx%d", w, h)
	}
	dell.Transform = "90"
	dell.Active = false
	if w, h := dell.LogicalSize(); w != 1440 || h != 2560 {
		t.Fatalf("rotated logical size %dx%d", w, h)
	}
	x, y := Place(dell, laptop, RightOf)
	if x != 1920 || y != 0 {
		t.Errorf("right of: %d,%d", x, y)
	}
	x, _ = Place(dell, laptop, LeftOf)
	if x != -1440 {
		t.Errorf("left of: %d", x)
	}
	_, y = Place(dell, laptop, Below)
	if y != 1200 {
		t.Errorf("below: %d", y)
	}
}

// a fresh laptop: the monitor is right of the panel, and is moved to its left
func TestArrangePinsEveryScreenWithoutNegatives(t *testing.T) {
	outs := []Output{
		{Name: "eDP-1", Active: true, Rect: Rect{X: 0, Y: 0, Width: 1920, Height: 1200}},
		{Name: "DP-1", Active: true, Rect: Rect{X: 1920, Y: 0, Width: 2560, Height: 1440}},
		{Name: "DP-2"},
	}
	want := map[string]Pos{"DP-1": {0, 0}, "eDP-1": {2560, 0}}
	if got := Arrange(outs, "DP-1", "eDP-1", LeftOf); !maps.Equal(got, want) {
		t.Errorf("left of: %v", got)
	}
	want = map[string]Pos{"DP-1": {0, 0}, "eDP-1": {0, 1440}}
	if got := Arrange(outs, "DP-1", "eDP-1", Above); !maps.Equal(got, want) {
		t.Errorf("above: %v", got)
	}
}

func TestShiftKeepsNeighboursTouching(t *testing.T) {
	before := []Output{
		{Name: "DP-1", Active: true, Rect: Rect{X: 0, Y: 0, Width: 2560, Height: 1440}},
		{Name: "eDP-1", Active: true, Rect: Rect{X: 2560, Y: 0, Width: 1920, Height: 1200}},
	}
	after := []Output{{Name: "DP-1", Active: true, Rect: Rect{Width: 1707, Height: 960}}}
	want := map[string]Pos{"DP-1": {0, 0}, "eDP-1": {1707, 0}}
	if got := Shift(before, after, "DP-1"); !maps.Equal(got, want) {
		t.Errorf("shift: %v", got)
	}
}

func TestANegativePositionIsNoOption(t *testing.T) {
	var ran []string
	old := Run
	t.Cleanup(func() { Run = old })
	Run = func(_ context.Context, _, name string, args ...string) (string, error) {
		ran = append(ran, name+" "+strings.Join(args, " "))
		return "[]", nil
	}
	if err := SetOutputPos("DP-1", -1920, 0); err != nil {
		t.Fatal(err)
	}
	if len(ran) != 1 || ran[0] != "niri msg output DP-1 position set -- -1920 0" {
		t.Errorf("ran: %q", ran)
	}
}

func TestCycles(t *testing.T) {
	if NextScale(1.5) != 1.75 || NextScale(3) != 1 || NextScale(1.33) != 1 {
		t.Error("scale cycle")
	}
	if NextTransform("normal") != "90" || NextTransform("270") != "normal" || NextTransform("flipped") != "normal" {
		t.Error("transform cycle")
	}
}

func TestRememberSkipsThePanelTheLidTurnedOff(t *testing.T) {
	dir := t.TempDir()
	StatePath = func() string { return filepath.Join(dir, "state.json") }
	ConfigPath = func() string { return filepath.Join(dir, "niri", "outputs.kdl") }
	old := LidStateFiles
	t.Cleanup(func() { LidStateFiles = old })
	LidStateFiles = filepath.Join(dir, "lid*")
	panel := Output{Name: "eDP-1", Make: "Maker", Model: "Panel", Serial: "1", Active: true, Scale: 2}
	external := Output{Name: "DP-1", Make: "Maker", Model: "Monitor", Serial: "2", Active: true, Scale: 1}
	if err := RememberDisplays([]Output{panel, external}); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "lid0"), []byte("state:      closed\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	panel.Active = false
	if err := RememberDisplays([]Output{panel, external}); err != nil {
		t.Fatal(err)
	}
	if !LoadState().Displays[panel.ID()].Enabled {
		t.Error("the panel was remembered as off while the lid was closed")
	}
	external.Active = false
	if err := RememberDisplays([]Output{panel, external}); err != nil {
		t.Fatal(err)
	}
	if LoadState().Displays[external.ID()].Enabled {
		t.Error("a monitor that was switched off is not the panel: it has to be remembered as off")
	}
}

func TestOutputsConfigAndRemember(t *testing.T) {
	dir := t.TempDir()
	StatePath = func() string { return filepath.Join(dir, "state.json") }
	ConfigPath = func() string { return filepath.Join(dir, "niri", "outputs.kdl") }
	outs, _ := ParseOutputs(niriOutputs)
	if err := RememberDisplays(outs); err != nil {
		t.Fatal(err)
	}
	b, err := os.ReadFile(ConfigPath())
	if err != nil {
		t.Fatal(err)
	}
	conf := string(b)
	for _, want := range []string{
		"output \"Lenovo Group Limited 0x40BD Unknown\" {\n    mode \"2880x1800@120.000\"\n    scale 1.5\n    transform \"normal\"\n    position x=0 y=0\n}\n",
		"output \"Dell Inc. U2720Q ABC123\" {\n    off\n}\n",
	} {
		if !strings.Contains(conf, want) {
			t.Errorf("config lacks %q:\n%s", want, conf)
		}
	}
	// a screen that is not connected any more stays remembered; forgetting removes it
	if err := RememberDisplays(outs[:1]); err != nil {
		t.Fatal(err)
	}
	if st := LoadState(); len(st.Displays) != 2 {
		t.Errorf("remembered displays: %d", len(st.Displays))
	}
	if err := ForgetDisplay("Dell Inc. U2720Q ABC123"); err != nil {
		t.Fatal(err)
	}
	b, _ = os.ReadFile(ConfigPath())
	if strings.Contains(string(b), "Dell") || LoadState().Displays["Dell Inc. U2720Q ABC123"].Label != "" {
		t.Error("forgotten display still present")
	}
	if fi, _ := os.Stat(StatePath()); fi.Mode().Perm() != 0o600 {
		t.Errorf("state file mode %v", fi.Mode().Perm())
	}
}

func TestTheNameOfAScreenCannotLeaveItsPlaceInTheConfig(t *testing.T) {
	got := RenderOutputsConfig(map[string]DisplaySetting{"A\\ \"B\" {\n}": {Label: "x\nspawn-at-startup \"y\"", Enabled: false}})
	if !strings.Contains(got, "output \"A\\\\ \\\"B\\\" { }\" {\n    off\n}\n") || strings.Contains(got, "\nspawn") {
		t.Errorf("config:\n%s", got)
	}
}

func TestTransformNames(t *testing.T) {
	for in, want := range map[string]string{"Normal": "normal", "90": "90", "Flipped": "flipped", "Flipped180": "flipped-180"} {
		if got := transformName(in); got != want {
			t.Errorf("%s: %s", in, got)
		}
	}
}

func TestAScreenWithoutDataGoesByItsConnector(t *testing.T) {
	if id := (Output{Name: "HDMI-A-1", Make: "Unknown", Model: "Unknown", Serial: "Unknown"}).ID(); id != "HDMI-A-1" {
		t.Errorf("id: %q", id)
	}
}

func TestParseProfiles(t *testing.T) {
	out := `  performance:
      CpuDriver:	intel_pstate
      PlatformDriver:	platform_profile
      Degraded:	no

* balanced:
      CpuDriver:	intel_pstate
      PlatformDriver:	platform_profile

  power-saver:
      CpuDriver:	intel_pstate
      PlatformDriver:	platform_profile
`
	ps := ParseProfiles(out)
	if len(ps) != 3 || ps[0].Label != "power-saver" || ps[1].Name != "balanced" || !ps[1].Active || ps[2].Label != "performance" {
		t.Fatalf("%+v", ps)
	}
}

func TestReadBattery(t *testing.T) {
	dir := t.TempDir()
	SysPowerSupply = dir
	for name, files := range map[string]map[string]string{
		"AC":   {"type": "Mains", "online": "1"},
		"BAT0": {"type": "Battery", "capacity": "73", "status": "Charging"},
	} {
		_ = os.MkdirAll(filepath.Join(dir, name), 0o755)
		for f, v := range files {
			_ = os.WriteFile(filepath.Join(dir, name, f), []byte(v+"\n"), 0o644)
		}
	}
	b := ReadBattery()
	if !b.Present || b.Percent != 73 || b.Status != "Charging" || !b.AC {
		t.Fatalf("%+v", b)
	}
}

const wpctlStatus = `PipeWire 'pipewire-0' [1.6.5, user@host, cookie:123456]
 └─ Clients:
        33. WirePlumber                         [1.6.5, user@host, pid:1000]
        34. pipewire                            [1.6.5, user@host, pid:1001]

Audio
 ├─ Devices:
 │      47. Built-in Audio                      [alsa]
 │      48. WH-1000XM4                          [bluez5]
 │
 ├─ Sinks:
 │  *   54. Built-in Audio Analog Stereo        [vol: 0.40]
 │      55. WH-1000XM4                          [vol: 0.65 MUTED]
 │
 ├─ Sink endpoints:
 │
 ├─ Sources:
 │  *   56. Built-in Audio Analog Stereo        [vol: 1.00]
 │      57. WH-1000XM4 (handsfree)              [vol: 0.50]
 │
 ├─ Filters:
 │
 └─ Streams:
        60. Brave
             61. output_FL > Built-in Audio:playback_FL   [active]

Video
 ├─ Devices:
 │      62. Integrated Camera                   [v4l2]
 │
 ├─ Sinks:
 ├─ Sources:
 │      70. Integrated Camera (V4L2)

Settings
 └─ Default Configured Devices:
        0. Audio/Sink    alsa_output.pci-0000_00_1f.3.analog-stereo
`

func TestParseAudio(t *testing.T) {
	a := ParseAudio(wpctlStatus)
	if len(a.Sinks) != 2 || len(a.Sources) != 2 {
		t.Fatalf("sinks %d sources %d: %+v", len(a.Sinks), len(a.Sources), a)
	}
	if a.Sinks[0].ID != 54 || !a.Sinks[0].Default || a.Sinks[0].Volume != 0.40 || a.Sinks[0].Name != "Built-in Audio Analog Stereo" {
		t.Errorf("sink 0: %+v", a.Sinks[0])
	}
	if !a.Sinks[1].Muted || a.Sinks[1].Default || a.Sinks[1].Volume != 0.65 {
		t.Errorf("sink 1: %+v", a.Sinks[1])
	}
	if a.Sources[1].Name != "WH-1000XM4 (handsfree)" || a.Sources[0].ID != 56 {
		t.Errorf("sources: %+v", a.Sources)
	}
}

// the headset microphone as WirePlumber 0.5 lists it: under Filters, by node name, no volume
func TestReadAudioHeadsetMic(t *testing.T) {
	old := Run
	defer func() { Run = old }()
	Run = func(_ context.Context, _ string, _ string, args ...string) (string, error) {
		switch strings.Join(args, " ") {
		case "status":
			return `Audio
 ├─ Sources:
 │      56. Built-in Audio Analog Stereo        [vol: 1.00]
 │  
 ├─ Filters:
 │    - loopback-2314-19
 │  *   40. bluez_input.AA:BB:CC                                         [Audio/Source]
 │      41. bluez_capture_internal.AA_BB_CC                              [Stream/Input/Audio/Internal]
 │  
 └─ Streams:
`, nil
		case "inspect 40":
			return "id 40, type PipeWire:Interface:Node\n    api.bluez5.address = \"AA:BB:CC\"\n  * node.description = \"Pixel Buds\"\n", nil
		case "get-volume 40":
			return "Volume: 0.80 [MUTED]\n", nil
		}
		return "", errors.New("unexpected: " + strings.Join(args, " "))
	}
	a, err := ReadAudio()
	if err != nil || len(a.Sources) != 2 {
		t.Fatalf("%v %+v", err, a)
	}
	got := a.Sources[1]
	if got.ID != 40 || got.Name != "Pixel Buds" || !got.Default || got.Volume != 0.80 || !got.Muted {
		t.Errorf("headset mic: %+v", got)
	}
}

func TestHeadsetCallMode(t *testing.T) {
	dump := func(profile string) string {
		return `[{"id":30,"type":"PipeWire:Interface:Node","info":{"props":{}}},
{"id":52,"type":"PipeWire:Interface:Device","info":{"props":{"device.api":"bluez5",
"device.description":"Pixel Buds"},"params":{"EnumProfile":[
{"index":0,"name":"off","priority":0,"available":"yes"},
{"index":1,"name":"a2dp-sink-sbc","priority":18,"available":"yes"},
{"index":2,"name":"a2dp-sink","priority":20,"available":"yes"},
{"index":3,"name":"headset-head-unit-cvsd","priority":2,"available":"yes"},
{"index":4,"name":"headset-head-unit","priority":3,"available":"yes"}],
"Profile":[{"index":1,"name":"` + profile + `"}]}}},
{"id":60,"type":"PipeWire:Interface:Device","info":{"props":{"device.api":"alsa"}}}]`
	}
	h, err := ParseHeadsets(dump("a2dp-sink"))
	if err != nil || len(h) != 1 || h[0].ID != 52 || h[0].Name != "Pixel Buds" || h[0].Call {
		t.Fatalf("%v %+v", err, h)
	}
	if on, _ := ParseHeadsets(dump("headset-head-unit")); len(on) != 1 || !on[0].Call {
		t.Fatalf("call mode not seen: %+v", on)
	}

	var calls []string
	old, wait := Run, micWait
	defer func() { Run, micWait = old, wait }()
	micWait = 0
	mic := `      40. bluez_input.AA:BB:CC     [Audio/Source]`
	Run = func(_ context.Context, _ string, name string, args ...string) (string, error) {
		calls = append(calls, name+" "+strings.Join(args, " "))
		switch args[0] {
		case "status":
			// the internal node of the headset is listed first, under the same name
			return "Audio\n ├─ Sources:\n │      151. Pixel Buds   [vol: 1.00]\n" +
				" ├─ Filters:\n │" + mic + "\n", nil
		case "inspect":
			class := "Audio/Source"
			if args[1] == "151" {
				class = "Audio/Source/Internal"
			}
			return "  * media.class = \"" + class + "\"\n  * node.description = \"Pixel Buds\"\n", nil
		}
		return "", nil
	}
	if err := SetCallMode(h[0], true); err != nil {
		t.Fatal(err)
	}
	if got := strings.Join(calls, "; "); !strings.HasPrefix(got, "wpctl set-profile 52 4; ") ||
		!strings.HasSuffix(got, "wpctl set-default 40") {
		t.Errorf("call mode: %s", got)
	}
	calls = nil
	if err := SetCallMode(h[0], false); err != nil || strings.Join(calls, "; ") != "wpctl set-profile 52 2" {
		t.Errorf("music mode: %v %v", err, calls)
	}
	mic = ""
	if err := SetCallMode(h[0], true); err == nil {
		t.Error("a microphone that never appears is not reported")
	}
}

func TestApply(t *testing.T) {
	dir := t.TempDir()
	StatePath = func() string { return filepath.Join(dir, "state.json") }
	_ = UpdateState(func(s *State) {
		s.PowerProfile = "performance"
		s.AudioOutput = "WH-1000XM4"
	})
	var calls []string
	old := Run
	defer func() { Run = old }()
	Run = func(_ context.Context, _ string, name string, args ...string) (string, error) {
		calls = append(calls, name+" "+strings.Join(args, " "))
		switch name {
		case "powerprofilesctl":
			if args[0] == "list" {
				return "  performance:\n\n* balanced:\n\n  power-saver:\n", nil
			}
		case "wpctl":
			if args[0] == "status" {
				return wpctlStatus, nil
			}
		}
		return "", nil
	}
	done, err := Apply()
	if err != nil {
		t.Fatal(err)
	}
	joined := strings.Join(calls, "\n")
	if !strings.Contains(joined, "powerprofilesctl set performance") || !strings.Contains(joined, "wpctl set-default 55") {
		t.Errorf("calls:\n%s", joined)
	}
	if len(done) != 2 {
		t.Errorf("done: %v", done)
	}
}

// Without an adapter bluetoothctl never answers: the query must give up quickly and say what is
// wrong.
func TestBtQuickTimeout(t *testing.T) {
	old, oldTimeout := Run, btQueryTimeout
	defer func() { Run, btQueryTimeout = old, oldTimeout }()
	btQueryTimeout = 50 * time.Millisecond
	Run = func(ctx context.Context, _ string, name string, args ...string) (string, error) {
		<-ctx.Done()
		return "", errors.New(name + " timed out")
	}
	start := time.Now()
	if _, err := ListDevices(); err == nil || err.Error() != ErrNoBluez {
		t.Fatalf("ListDevices error = %v, want %q", err, ErrNoBluez)
	}
	if time.Since(start) > 2*time.Second {
		t.Fatalf("took %v, should give up after the short timeout", time.Since(start))
	}
	if st := BtStatusNow(); st.Present {
		t.Fatalf("no adapter must not look present: %+v", st)
	}
}

func TestNormalizeKernelPointers(t *testing.T) {
	a := Normalize("Bluetooth: hci0: urb 000000005be447c2 submission failed (-27)")
	b := Normalize("Bluetooth: hci0: urb 00000000a6c63013 submission failed (-27)")
	if a != b {
		t.Fatalf("two pointers must be one message:\n%q\n%q", a, b)
	}
	if got := Normalize("a defaced decade message"); got != "a defaced decade message" {
		t.Fatalf("words made of a-f letters are not pointers: %q", got)
	}
	p := Problem{Count: FloodMin}
	if !p.Flood() || (Problem{Count: FloodMin - 1}).Flood() {
		t.Fatal("a flood starts at FloodMin repeats")
	}
}
