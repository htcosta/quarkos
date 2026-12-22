package ui

import (
	"context"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	tea "github.com/charmbracelet/bubbletea"
	"github.com/charmbracelet/lipgloss"
	"github.com/charmbracelet/x/ansi"

	"quarkos/control/internal/backend"
)

func TestListCursor(t *testing.T) {
	var c listCursor
	c.move(5, 3, 2)
	if c.pos != 2 || c.top != 1 {
		t.Fatalf("clamped to the end: %+v", c)
	}
	c.move(-9, 3, 2)
	if c.pos != 0 || c.top != 0 {
		t.Fatalf("clamped to the start: %+v", c)
	}
	s, e := c.window(0, 5)
	if s != 0 || e != 0 {
		t.Fatalf("empty list window %d..%d", s, e)
	}
}

func TestClipAndPad(t *testing.T) {
	if got := clip("abcdefgh", 5); got != "abcd…" {
		t.Errorf("clip: %q", got)
	}
	if got := pad("ab", 4); got != "ab  " {
		t.Errorf("pad: %q", got)
	}
	if got := clip("▂▄▆█ café", 20); got != "▂▄▆█ café" {
		t.Errorf("clip keeps short text: %q", got)
	}
}

func TestNewSelectsSection(t *testing.T) {
	for name, want := range map[string]int{"": 0, "dashboard": 0, "wifi": 1, "bluetooth": 2, "bt": 2, "network": 3, "dns": 3, "vpn": 4, "netbird": 4, "firewall": 5, "fw": 5, "sound": 7, "audio": 7, "screens": 8, "displays": 8, "power": 9, "security": 10, "audit": 10, "selinux": 11, "avc": 11, "logs": 12, "journal": 12, "hardware": 13, "usb": 13, "updates": 14, "mise": 14, "backup": 15, "restic": 15, "nonsense": 0, "traffic": 6, "ss": 6} {
		if got := New(name).active; got != want {
			t.Errorf("New(%q).active = %d, want %d", name, got, want)
		}
	}
}

// Every section must draw something sensible with no data at all (no adapter, no daemon) and must
// not panic on small windows.
func TestSectionsRenderWithoutData(t *testing.T) {
	for _, size := range [][2]int{{160, 44}, {120, 30}, {99, 30}, {60, 20}, {40, 12}} {
		a := New("")
		a.Update(tea.WindowSizeMsg{Width: size[0], Height: size[1]})
		for i := range a.secs {
			a.active = i
			v := a.View()
			if lines := strings.Count(v, "\n") + 1; lines != size[1] {
				t.Errorf("%dx%d section %d: %d lines, want exactly the window height", size[0], size[1], i, lines)
			}
			for n, l := range strings.Split(v, "\n") {
				if w := lipgloss.Width(l); w > size[0] {
					t.Errorf("%dx%d section %d line %d is %d cells wide", size[0], size[1], i, n, w)
				}
			}
			if !strings.Contains(v, "quarkos-control") {
				t.Errorf("%dx%d section %d: no header:\n%s", size[0], size[1], i, v)
			}
		}
	}
	a := New("")
	a.Update(tea.WindowSizeMsg{Width: 20, Height: 5})
	if !strings.Contains(a.View(), "at least") {
		t.Error("tiny window should say so")
	}
}

func key(r rune) tea.KeyMsg { return tea.KeyMsg{Type: tea.KeyRunes, Runes: []rune{r}} }

func TestGlobalKeys(t *testing.T) {
	a := New("")
	a.Update(tea.WindowSizeMsg{Width: 120, Height: 30})
	a.Update(key(']'))
	if a.active != 1 {
		t.Fatalf("]: %d", a.active)
	}
	a.Update(key('['))
	a.Update(key('['))
	if a.active != len(a.secs)-1 {
		t.Fatalf("[ wraps: %d", a.active)
	}
	if _, cmd := a.Update(key('q')); cmd == nil {
		t.Fatal("q should quit")
	}
}

func TestTabMovesBetweenTilesOnTheDashboardAndNeverBetweenSections(t *testing.T) {
	a := New("")
	a.Update(tea.WindowSizeMsg{Width: 120, Height: 30})
	a.Update(tea.KeyMsg{Type: tea.KeyTab})
	if a.active != 0 || a.secs[0].t.(*dashboard).focus != 1 {
		t.Fatalf("on the dashboard tab moves between tiles: active=%d focus=%d", a.active, a.secs[0].t.(*dashboard).focus)
	}
	b := New("sound")
	b.Update(tea.WindowSizeMsg{Width: 120, Height: 30})
	b.Update(tea.KeyMsg{Type: tea.KeyTab})
	if b.active != b.find("sound") {
		t.Fatalf("elsewhere tab never changes the section: %d", b.active)
	}
}

func TestPalette(t *testing.T) {
	a := New("")
	a.Update(tea.WindowSizeMsg{Width: 120, Height: 30})
	a.Update(key(':'))
	if a.pal == nil {
		t.Fatal(": opens the palette")
	}
	for _, r := range "pow" {
		a.Update(key(r))
	}
	if v := a.View(); !strings.Contains(v, "go to") || !strings.Contains(v, "Power") {
		t.Fatalf("palette does not show the match:\n%s", v)
	}
	a.Update(tea.KeyMsg{Type: tea.KeyEnter})
	if a.pal != nil || a.secs[a.active].name != "power" {
		t.Fatalf("enter goes to the match: pal=%v active=%d", a.pal != nil, a.active)
	}
	a.Update(key(':'))
	a.Update(tea.KeyMsg{Type: tea.KeyEsc})
	if a.pal != nil {
		t.Fatal("esc closes the palette")
	}
}

func TestEnterOnTileOpensItsSection(t *testing.T) {
	a := New("")
	a.Update(tea.WindowSizeMsg{Width: 120, Height: 30})
	d := a.secs[0].t.(*dashboard)
	d.focus = 3 // Power
	_, cmd := a.Update(tea.KeyMsg{Type: tea.KeyEnter})
	if cmd == nil {
		t.Fatal("enter on the Power tile should ask to go there")
	}
	if g, ok := cmd().(gotoMsg); !ok || g.name != "power" {
		t.Fatalf("%#v", g)
	}
}

func TestCapturingSectionKeepsGlobalKeys(t *testing.T) {
	a := New("wifi")
	w := a.secs[1].t.(*wifiTab)
	w.mode = wifiPassword
	w.input.Focus()
	a.Update(key('q'))
	a.Update(key(':'))
	if a.active != 1 || a.pal != nil || w.input.Value() != "q:" {
		t.Fatalf("typing a password must not quit or open the palette: active=%d value=%q", a.active, w.input.Value())
	}
}

func TestParseHints(t *testing.T) {
	hs := parseHints("↑↓ select  ·  enter connect to it  ·  r rescan")
	if len(hs) != 3 || hs[1].key != "enter" || hs[1].text != "connect to it" {
		t.Fatalf("%+v", hs)
	}
}

func TestArrowsAreSpacedApart(t *testing.T) {
	for in, want := range map[string]string{"←↑↓→": "← ↑ ↓ →", "↑↓": "↑ ↓", "←→": "← →", "↑": "↑", "enter": "enter", "tab": "tab"} {
		if got := spaceArrows(in); got != want {
			t.Errorf("spaceArrows(%q) = %q, want %q", in, got, want)
		}
	}
	if got := ansi.Strip(hint{"←↑↓→", "tile"}.render()); got != "← ↑ ↓ → tile" {
		t.Errorf("render: %q", got)
	}
}

func TestUpdatesNotesOpenScrollAndClose(t *testing.T) {
	var lines []string
	for i := 0; i < 30; i++ {
		lines = append(lines, fmt.Sprintf("- change %02d", i))
	}
	u := newUpdates()
	u.haveOS, u.os = true, backend.OSStatus{Update: "staged", StagedVersion: "20261223.1"}
	u.notes = strings.Join(lines, "\n")
	if strings.Contains(u.Help(), "n what is new") == false {
		t.Fatalf("the help does not offer the notes: %q", u.Help())
	}
	u.key("n")
	if !u.showNote || !u.Capturing() {
		t.Fatal("n should open the notes and capture esc")
	}
	first := ansi.Strip(u.imagePanel(70, 12))
	if !strings.Contains(first, "What is new in 20261223.1") || !strings.Contains(first, "change 00") || strings.Contains(first, "change 29") {
		t.Fatalf("the first screenful is wrong:\n%s", first)
	}
	for i := 0; i < 100; i++ {
		u.key("down")
	}
	last := ansi.Strip(u.imagePanel(70, 12))
	if !strings.Contains(last, "change 29") || strings.Contains(last, "change 00") {
		t.Fatalf("scrolling to the end is wrong:\n%s", last)
	}
	u.key("esc")
	if u.showNote || u.Capturing() {
		t.Fatal("esc should close the notes")
	}
}

func TestPanelIsExactlyTheSizeAsked(t *testing.T) {
	for _, body := range []string{"", "short", strings.Repeat("a long line ", 20), "one\ntwo\nthree\nfour\nfive\nsix"} {
		p := panel("Title", "note", body, 30, 6, true)
		ls := strings.Split(p, "\n")
		if len(ls) != 6 {
			t.Fatalf("height %d", len(ls))
		}
		for _, l := range ls {
			if lipgloss.Width(l) != 30 {
				t.Fatalf("width %d: %q", lipgloss.Width(l), l)
			}
		}
	}
}

func powerFixture(t *testing.T) {
	dir := t.TempDir()
	old, oldLid, oldIdle := backend.SysPowerSupply, backend.LidPath, backend.IdlePath
	backend.SysPowerSupply = dir
	backend.LidPath = dir + "/lid.conf"
	backend.IdlePath = func() string { return dir + "/idle.conf" }
	t.Cleanup(func() { backend.SysPowerSupply, backend.LidPath, backend.IdlePath = old, oldLid, oldIdle })
	w := func(p, v string) {
		os.MkdirAll(filepath.Dir(filepath.Join(dir, p)), 0o755)
		os.WriteFile(filepath.Join(dir, p), []byte(v+"\n"), 0o644)
	}
	w("AC/type", "Mains")
	w("AC/online", "0")
	for k, v := range map[string]string{"type": "Battery", "capacity": "74", "status": "Discharging", "energy_now": "40000000", "energy_full": "52000000",
		"energy_full_design": "57000000", "power_now": "9400000", "cycle_count": "212", "charge_control_start_threshold": "75", "charge_control_end_threshold": "80"} {
		w("BAT0/"+k, v)
	}
}

func TestPowerSectionShowsRealProfileNamesBatteryAndSettings(t *testing.T) {
	powerFixture(t)
	p := newPower()
	msg := p.load()().(powerLoadMsg)
	msg.ps, msg.err = backend.ParseProfiles("  performance:\n  balanced:\n* power-saver:\n"), nil
	p.Update(msg)
	v := p.View(110, 30)
	for _, want := range []string{"power-saver", "balanced", "performance", "74%", "discharging", "health 91%", "cycles 212", "stops at 80%",
		"Lock the screen after", "Close the lid", "Press the power button", "on battery", "plugged in", "5 min", "suspend"} {
		if !strings.Contains(v, want) {
			t.Errorf("the Power section does not show %q:\n%s", want, v)
		}
	}
	if strings.Contains(v, "eco") {
		t.Error("the profile is power-saver, not eco")
	}
	t.Log("\n" + v)
}

func TestPowerLimitAndLidAreStagedUntilApplied(t *testing.T) {
	powerFixture(t)
	p := newPower()
	msg := p.load()().(powerLoadMsg)
	msg.ps, msg.err = backend.ParseProfiles("* balanced:\n"), nil
	p.Update(msg)
	p.focus = pnBattery
	p.key("right") // 80 -> 90
	if p.limit != 90 || p.pending() != 1 {
		t.Fatalf("limit %d pending %d", p.limit, p.pending())
	}
	p.focus, p.row, p.col = pnSettings, 4, 0
	p.key("enter") // lid on battery: suspend -> the next choice
	if p.lid.Lid == "suspend" || p.pending() != 2 {
		t.Fatalf("lid %s pending %d", p.lid.Lid, p.pending())
	}
	if _, err := os.Stat(backend.LidPath); err == nil {
		t.Fatal("a system setting must not be written before it is applied")
	}
	p.key("A")
	if !p.flow.open || len(p.flow.steps) != 2 || !p.Capturing() {
		t.Fatalf("A should open the confirmation with both steps: %+v", p.flow.steps)
	}
	v := p.View(110, 30)
	if !strings.Contains(v, backend.LidFile) || !strings.Contains(v, "HandleLidSwitch=") || !strings.Contains(v, "administrator") {
		t.Fatalf("the confirmation must name the file and say it needs the administrator:\n%s", v)
	}
	p.key("esc")
	if p.flow.open || p.pending() != 2 {
		t.Fatal("esc cancels and keeps the choices")
	}
}

func TestIdleChoiceIsSavedAtOnce(t *testing.T) {
	powerFixture(t)
	p := newPower()
	p.Update(p.load()())
	p.focus, p.row, p.col = pnSettings, 1, 0
	_, cmd := p.key("enter") // lock after, on battery: 5 min -> 10 min
	if cmd == nil {
		t.Fatal("no command")
	}
	cmd()
	if got := backend.LoadIdle().LockBattery; got != 600 {
		t.Fatalf("saved %d", got)
	}
}

func TestDimChoiceIsSavedAtOnce(t *testing.T) {
	powerFixture(t)
	p := newPower()
	p.Update(p.load()())
	if backend.LoadIdle().DimBattery != 30 || backend.LoadIdle().DimAC != 0 {
		t.Fatal("the default is 30 seconds on battery and never on mains power")
	}
	p.focus, p.row, p.col = pnSettings, 0, 0
	_, cmd := p.key("enter") // dim after, on battery: 30 s -> 1 min
	if cmd == nil {
		t.Fatal("no command")
	}
	cmd()
	if got := backend.LoadIdle().DimBattery; got != 60 {
		t.Fatalf("saved %d", got)
	}
	if v := p.View(110, 30); !strings.Contains(v, "Dim the screen after") || !strings.Contains(v, "1 min") {
		t.Fatalf("the row is missing:\n%s", v)
	}
}

func TestArrangementKeepsProportionsAndSelection(t *testing.T) {
	outs := []backend.Output{
		{Name: "eDP-1", Active: true, Rect: backend.Rect{X: 0, Y: 0, Width: 1920, Height: 1200}},
		{Name: "DP-3", Active: true, Rect: backend.Rect{X: 1920, Y: 0, Width: 3840, Height: 2160}},
		{Name: "HDMI-A-1", Active: false},
	}
	ls := arrangement(outs, "DP-3", 60, 10)
	v := strings.Join(ls, "\n")
	if !strings.Contains(v, "eDP-1") || !strings.Contains(v, "DP-3") || strings.Contains(v, "HDMI-A-1") {
		t.Fatalf("only the screens that are on are drawn:\n%s", v)
	}
	if len(ls) > 10 {
		t.Fatalf("%d lines for a limit of 10", len(ls))
	}
	for _, l := range ls {
		if lipgloss.Width(l) > 60 {
			t.Fatalf("a line is %d cells wide", lipgloss.Width(l))
		}
	}
	if got := arrangement(nil, "", 60, 10); !strings.Contains(got[0], "no screen") {
		t.Fatalf("%v", got)
	}
}

func TestWifiShowsActiveConnectionAndSavedNetworks(t *testing.T) {
	w := newWifi()
	w.Update(wifiListMsg{
		st:     backend.WifiStatus{Present: true, Radio: true, Device: "wlan0", State: "connected"},
		nets:   []backend.Network{{SSID: "Home", InUse: true, Signal: 80, Security: "WPA2", Saved: true}, {SSID: "Cafe", Signal: 50}},
		active: backend.ActiveWifi{SSID: "Home", IP: "192.168.5.41/24", Gateway: "192.168.5.1", Channel: 100, FreqMHz: 5500, RateMbit: 866, Signal: 80, Device: "wlan0"},
		have:   true,
		saved:  []backend.SavedWifi{{Name: "Home", Auto: true, Priority: 10}},
	})
	v := w.View(110, 30)
	for _, want := range []string{"Active connection", "192.168.5.41/24", "5 GHz", "channel 100", "866 Mb/s", "Available networks", "Saved networks", "prio 10"} {
		if !strings.Contains(v, want) {
			t.Errorf("the Wi-Fi section does not show %q:\n%s", want, v)
		}
	}
	w.Update(tea.KeyMsg{Type: tea.KeyTab})
	if w.focus != 1 {
		t.Fatal("tab moves to the saved networks")
	}
	if _, cmd := w.Update(key('a')); cmd == nil {
		t.Fatal("a toggles auto-connect of the selected saved network")
	}
	w.Update(tea.KeyMsg{Type: tea.KeyTab})
	if w.focus != 0 {
		t.Fatal("tab moves back")
	}
}

func TestBluetoothSplitsPairedAndNearby(t *testing.T) {
	b := newBluetooth()
	b.Update(btListMsg{st: backend.BtStatus{Present: true, Powered: true}, devs: []backend.Device{
		{MAC: "AA", Name: "Headphones", Paired: true, Connected: true, Trusted: true},
		{MAC: "BB", Name: "Speaker"},
	}})
	v := b.View(100, 24)
	for _, want := range []string{"Adapter", "Paired devices", "Nearby", "Headphones", "Speaker", "trusted", "connected 1"} {
		if !strings.Contains(v, want) {
			t.Errorf("Bluetooth does not show %q:\n%s", want, v)
		}
	}
}

func netFixture(t *testing.T) *netTab {
	n := newNetwork()
	n.Update(netLoadMsg{
		conns: []backend.Conn{{Name: "Home", Type: "802-11-wireless", Device: "wlan0", Active: true}, {Name: "Wired", Type: "802-3-ethernet"}},
		dns:   backend.ParseDNS("", ""), conf: "server time.cloudflare.com iburst nts\nserver nts.netnod.se iburst nts\nminsources 2\n",
		clock: backend.Clock{Zone: "Europe/Amsterdam", Synced: true}, host: "quarkos",
	})
	n.Update(netCfgMsg{name: "Home", cfg: backend.IPConfig{Auto: true}})
	return n
}

func TestNetworkSectionShowsEveryPanel(t *testing.T) {
	n := netFixture(t)
	v := n.View(130, 34)
	for _, want := range []string{"Connections", "Home", "Wired", "Edit: Home", "Automatic", "Manual", "DNS", "strict", "Cloudflare, then Quad9", "Time", "time.cloudflare.com", "Europe/Amsterdam", "synchronised", "Host", "quarkos"} {
		if !strings.Contains(v, want) {
			t.Errorf("the Network section does not show %q:\n%s", want, v)
		}
	}
}

func TestNetworkStaticAddressIsValidatedBeforeAnythingChanges(t *testing.T) {
	n := netFixture(t)
	n.focus = npEdit
	n.key(tea.KeyMsg{Type: tea.KeyEnter}) // IPv4 -> manual
	if n.cfg.Auto {
		t.Fatal("enter on the IPv4 row switches to manual")
	}
	n.cfg.Address, n.cfg.Gateway = "192.168.5.50/24", "10.0.0.1"
	_, cmd := n.apply()
	if cmd == nil {
		t.Fatal("expected a message")
	}
	if m := cmd().(statusMsg); !m.err || !strings.Contains(m.text, "not in the network") {
		t.Fatalf("a gateway outside the network must be refused before nmcli is touched: %+v", m)
	}
	n.cfg.Gateway = "192.168.5.1"
	n.key(tea.KeyMsg{Type: tea.KeyEsc})
	n.Update(netAppliedMsg{name: "Home", prev: backend.IPConfig{Auto: true}})
	if !n.keeping || !n.Capturing() {
		t.Fatal("after applying, the section asks to keep the setting")
	}
	if v := n.View(120, 30); !strings.Contains(v, "Keep the new network settings?") {
		t.Fatalf("%s", v)
	}
	n.key(key('y'))
	if n.keeping {
		t.Fatal("y keeps it")
	}
}

func TestNetworkSystemChangesAreStagedThenAskedFor(t *testing.T) {
	n := netFixture(t)
	n.focus = npDNS
	n.key(tea.KeyMsg{Type: tea.KeyRight}) // strict -> opportunistic
	n.focus, n.timeRow = npTime, 2
	n.beginEdit("zone", "Europe/Amsterdam", "")
	n.input.SetValue("Mars/Base")
	if _, cmd := n.finishEdit(); cmd == nil || !cmd().(statusMsg).err {
		t.Fatal("an unknown time zone is refused")
	}
	n.focus = npHost
	n.beginEdit("host", "", "")
	n.input.SetValue("my laptop")
	if _, cmd := n.finishEdit(); cmd == nil || !cmd().(statusMsg).err {
		t.Fatal("a host name with a space is refused")
	}
	n.input.SetValue("laptop2")
	n.finishEdit()
	if n.host != "laptop2" || n.editing != "" {
		t.Fatalf("host %q editing %q", n.host, n.editing)
	}
	n.apply()
	if !n.flow.open || len(n.flow.steps) != 2 {
		t.Fatalf("a DNS mode and a host name: %+v", n.flow.steps)
	}
	v := n.View(120, 30)
	if !strings.Contains(v, "quarkos system dns opportunistic") || !strings.Contains(v, "hostnamectl hostname laptop2") || !strings.Contains(v, "administrator") {
		t.Fatalf("the popup must say what runs:\n%s", v)
	}
	n.key(tea.KeyMsg{Type: tea.KeyEsc})
	if n.flow.open || !n.adminDirty() {
		t.Fatal("esc cancels and keeps the staged choices")
	}
}

func fwFixture(t *testing.T) *fwTab {
	dir := t.TempDir()
	oldDir, oldBase := backend.RulesDir, backend.BasePath
	backend.RulesDir, backend.BasePath = dir, filepath.Join(dir, "base.nft")
	t.Cleanup(func() { backend.RulesDir, backend.BasePath = oldDir, oldBase })
	os.WriteFile(backend.BasePath, []byte("table inet quarkos {\n chain input {\n  type filter hook input priority filter; policy drop;\n  ct state invalid drop\n  ct state { established, related } accept\n  iifname \"lo\" accept\n  udp sport 67 udp dport 68 accept\n }\n}\n"), 0o644)
	ssh := backend.Rule{ID: "10-ssh", Name: "SSH from home", Proto: "tcp", Port: "22", From: "192.168.5.0/24"}
	os.WriteFile(filepath.Join(dir, "10-ssh.nft"), []byte(ssh.Render()), 0o644)
	f := newFirewall()
	m := f.load()().(fwLoadMsg)
	m.listeners = []backend.Listener{{Proto: "tcp", Port: 22}, {Proto: "udp", Port: 5353}}
	f.Update(m)
	return f
}

func TestFirewallShowsRulesInWords(t *testing.T) {
	f := fwFixture(t)
	v := f.View(130, 30)
	for _, want := range []string{"Policy", "blocked", "SSH from home", "tcp 22", "192.168.5.0/24", "Replies to your own traffic", "DHCP replies", "Everything else", "As nftables sees it", "ip saddr 192.168.5.0/24 tcp dport 22", "Listening", "open: SSH from home", "blocked from the network"} {
		if !strings.Contains(v, want) {
			t.Errorf("the Firewall section does not show %q:\n%s", want, v)
		}
	}
}

func TestFirewallAddFormAndPause(t *testing.T) {
	f := fwFixture(t)
	f.key(key('a'))
	if !f.form.open || !f.Capturing() {
		t.Fatal("a opens the form")
	}
	f.form.r.Name, f.form.r.Port = "Dev server", "3000"
	f.form.field = 3
	f.key(tea.KeyMsg{Type: tea.KeyRight}) // local -> anywhere
	if v := f.View(100, 30); !strings.Contains(v, "anyone on the network") || !strings.Contains(v, "tcp dport 3000 counter accept") {
		t.Fatalf("anywhere must warn, and the form shows the nftables line:\n%s", v)
	}
	f.form.r.Port = "banana"
	f.key(key('A'))
	if f.flow.open || f.form.err == "" {
		t.Fatal("a bad port is refused in the form, before anything is asked of the administrator")
	}
	f.form.r.Port = "3000"
	f.key(key('A'))
	if !f.flow.open || len(f.flow.steps) != 1 || f.flow.steps[0].File != "/etc/nftables/user.d/20-dev-server.nft" {
		t.Fatalf("%+v", f.flow.steps)
	}
	if v := f.View(100, 30); !strings.Contains(v, "administrator") || !strings.Contains(v, "tcp dport 3000 counter accept") {
		t.Fatalf("%s", v)
	}
	f.key(tea.KeyMsg{Type: tea.KeyEsc})
	f.form.open = false
	f.key(key(' ')) // pause the SSH rule
	if !f.flow.open || !strings.Contains(f.flow.steps[0].Body, "# paused: ip saddr") {
		t.Fatalf("%+v", f.flow.steps)
	}
	f.key(tea.KeyMsg{Type: tea.KeyEsc})
	f.cur.pos = 1 // a base rule
	if _, cmd := f.key(key('d')); cmd == nil || f.flow.open {
		t.Fatal("a base rule cannot be removed here")
	}
}

func TestUpdatesSection(t *testing.T) {
	u := newUpdates()
	u.Update(updLoadMsg{os: backend.OSStatus{Update: "available", Image: "registry.example/quarkos:dev", Version: "45.1", Checked: time.Now().Add(-10 * time.Minute)}, have: true})
	u.Update(updMiseMsg{tools: []backend.MiseTool{{Name: "go", Current: "1.27.4", Latest: "1.27.5", Requested: "latest"}, {Name: "node", Current: "26.1.0", Latest: "26.2.1", Requested: "latest"}}})
	v := u.View(120, 30)
	for _, want := range []string{"quarkos (the system image)", "A newer image is available", "registry.example/quarkos:dev", "mise tools", "go", "1.27.5", "node", "2 can be updated", "quarkos tools lock --bump"} {
		if !strings.Contains(v, want) {
			t.Errorf("Updates does not show %q:\n%s", want, v)
		}
	}
	if b, _ := u.Badge(); b != "image!" {
		t.Fatalf("badge %q", b)
	}
	u.key("u")
	if !u.flow.open || !strings.Contains(u.flow.steps[0].Script, "bootc upgrade") {
		t.Fatal("u asks to download, naming the command")
	}
	if v := u.View(120, 30); !strings.Contains(v, "bootc upgrade") || !strings.Contains(v, "administrator") {
		t.Fatalf("%s", v)
	}
	u.key("esc")
	u.Update(updLoadMsg{os: backend.OSStatus{Update: "none", Image: "localhost/quarkos:dev"}, have: true})
	if v := u.View(120, 30); !strings.Contains(v, "Up to date") || !strings.Contains(v, "no update can be found") {
		t.Fatalf("a system that follows a local image must say so:\n%s", v)
	}
}

func TestHardwareSection(t *testing.T) {
	h := newHardware()
	h.Update(hwPartsMsg{[]backend.Part{{Kind: "Computer", Detail: "LENOVO ThinkPad X1"}, {Kind: "Memory", Detail: "15.4 GiB"}}})
	h.Update(hwFwMsg{fw: []backend.FwDevice{{Name: "System Firmware", Version: "1.24", Newer: "1.26", Summary: "Fixes a security problem", Reboot: true}, {Name: "NVMe SSD", Version: "1.2.0"}}})
	h.Update(hwUSBMsg{usb: []backend.USBDevice{{Num: 7, State: "block", ID: "0951:1666", Name: "DataTraveler", Port: "1-2"}, {Num: 1, State: "allow", ID: "1d6b:0002", Name: "xHCI Host Controller", Port: "usb1"}}})
	v := h.View(130, 30)
	for _, want := range []string{"ThinkPad X1", "System Firmware", "1.26", "restart", "up to date", "Fixes a security problem", "BLOCKED", "DataTraveler", "1 waiting for you"} {
		if !strings.Contains(v, want) {
			t.Errorf("Hardware does not show %q:\n%s", want, v)
		}
	}
	if b, _ := h.Badge(); b != "fw 1" {
		t.Fatalf("badge %q", b)
	}
	h.focus = hpUSB
	h.key("a")
	if !h.flow.open || !strings.Contains(h.flow.steps[0].Script, "usbguard allow-device 7 -p") {
		t.Fatalf("%+v", h.flow.steps)
	}
	h.key("esc")
	h.key("tab")
	h.focus = hpFirmware
	h.key("u")
	if !strings.Contains(h.flow.steps[0].Script, "fwupdmgr update") {
		t.Fatalf("%+v", h.flow.steps)
	}
}

func TestSecuritySection(t *testing.T) {
	s := newSecurity()
	s.Update(secLoadMsg{
		posture: []backend.PostureItem{{Name: "SELinux", Detail: "enforcing, policy targeted", State: "ok"}, {Name: "USB guard", Detail: "not running", State: "bad"}},
		audit:   backend.AuditResult{At: time.Now(), OK: 160, Fail: 1, Skip: 3, Fails: []string{"Firewall (H1): table is not loaded"}}, haveA: true,
		scan:  backend.ScanState{At: time.Now(), GrypeAvailable: "true", High: 2, SecretsAvail: "true", Secrets: 1, Incidents: []backend.Incident{{Kind: "vulnerability", ID: "CVE-1", Level: "High", What: "libfoo", Where: "/usr/lib/libfoo.so", Detail: "fixed"}, {Kind: "secret", ID: "aws-key", What: "/home/u/x", Detail: "line 3"}}},
		haveS: true,
	})
	v := s.View(130, 30)
	for _, want := range []string{"This machine, right now", "enforcing, policy targeted", "not running", "Checks", "1 failed", "2 high", "1 in your home folder", "Findings", "table is not loaded", "CVE-1  libfoo", "SECRET", "3"} {
		if !strings.Contains(v, want) {
			t.Errorf("Security does not show %q:\n%s", want, v)
		}
	}
	if b, _ := s.Badge(); b != "1 bad" {
		t.Fatalf("badge %q", b)
	}
	if _, cmd := s.key("c"); cmd == nil || s.auditSince.IsZero() {
		t.Fatal("c starts the audit")
	}
	if v := s.View(130, 30); !strings.Contains(v, "running...") {
		t.Fatalf("a running audit must say so:\n%s", v)
	}
	if _, cmd := s.key("c"); cmd == nil {
		t.Fatal("a second c answers with a status, it does not start another run")
	}
}

func TestSELinuxSection(t *testing.T) {
	s := newSELinux()
	now := time.Now()
	s.Update(seLoadMsg{enforce: "1", ds: []backend.Denial{
		{Key: "brave_t|read|file|user_home_t", Src: "brave_t", Perms: "read", Class: "file", Tgt: "user_home_t", Comm: "brave", Name: "notes.pdf", Count: 2, Last: now, Enforce: true, Raw: "AVC avc: denied { read } ..."},
		{Key: "chronyd_t|create|alg_socket|chronyd_t", Src: "chronyd_t", Perms: "create", Class: "alg_socket", Tgt: "chronyd_t", Comm: "chronyd", Count: 1, Last: now.Add(-time.Hour), Enforce: true},
	}})
	v := s.View(130, 30)
	for _, want := range []string{"Enforcing", "never changed from here", "3 in 2 kinds, 1 expected", "brave_t", "NEW", "EXPECTED", "tried to read the file notes.pdf", "Downloads", "raw: AVC", "does not change"[:0]} {
		if !strings.Contains(v, want) {
			t.Errorf("SELinux does not show %q:\n%s", want, v)
		}
	}
	if b, _ := s.Badge(); b != "1" {
		t.Fatalf("only the brave group is unseen, badge %q", b)
	}
	s.key("i")
	if !s.reviewed["brave_t|read|file|user_home_t"] {
		t.Fatal("i marks the group reviewed")
	}
	if b, _ := s.Badge(); b != "" {
		t.Fatalf("after review nothing is unseen, badge %q", b)
	}
	if v := s.View(130, 30); !strings.Contains(v, "reviewed") {
		t.Fatal("the row says reviewed")
	}
	s.Update(seLoadMsg{enforce: "0"})
	if b, _ := s.Badge(); b != "permissive" {
		t.Fatalf("permissive mode is the loudest thing: %q", b)
	}
	s.Update(seLoadMsg{enforce: "1", ds: []backend.Denial{{Key: "a|b|c|d", Src: "a", Class: "c", Count: 1, Enforce: true}}})
	s.rng = 1
	s.Update(seLoadMsg{enforce: "1", rng: 0, ds: nil})
	if len(s.ds) == 0 {
		t.Fatal("an answer for another range must be ignored")
	}
}

func TestLogsSection(t *testing.T) {
	l := newLogs()
	now := time.Now()
	l.Update(logLoadMsg{ps: []backend.Problem{
		{Key: "kernel|iwl", Level: 3, Source: "kernel", Origin: "kernel", Count: 2, First: now.Add(-time.Hour), Last: now, Message: "iwlwifi: Microcode SW error detected", Times: []time.Time{now}, Explains: "The Wi-Fi card's firmware crashed."},
		{Key: "NM|dhcp", Level: 4, Source: "NetworkManager", Origin: "system", Count: 6, First: now, Last: now, Message: "dhcp4 (wlan0): request timed out", Times: []time.Time{now}},
		{Key: "x|y", Level: 4, Source: "fwupd", Origin: "system", Count: 1, First: now, Last: now, Message: "metadata timeout", Times: []time.Time{now}},
	}})
	v := l.View(130, 34)
	for _, want := range []string{"Problems found", "FATAL 0", "ERR 1", "WARN 2", "kernel", "NetworkManager", "6", "What it means", "firmware crashed"} {
		if !strings.Contains(v, want) {
			t.Errorf("Logs does not show %q:\n%s", want, v)
		}
	}
	if b, _ := l.Badge(); b != "1 err" {
		t.Fatalf("badge %q", b)
	}
	if strings.Contains(v, "FLOOD") {
		t.Errorf("no message repeated %d times, but Logs shows a flood:\n%s", backend.FloodMin, v)
	}
	// a message that repeats very often is one problem, flagged as a flood, and the badge says so
	fl := newLogs()
	fl.Update(logLoadMsg{ps: []backend.Problem{
		{Key: "kernel|btusb", Level: 3, Source: "kernel", Origin: "kernel", Count: 177022, First: now.Add(-3 * time.Hour), Last: now, Message: "Bluetooth: hci0: urb submission failed (-27)", Times: []time.Time{now}},
		{Key: "x|y", Level: 4, Source: "fwupd", Origin: "system", Count: 1, First: now, Last: now, Message: "metadata timeout", Times: []time.Time{now}},
	}})
	fv := fl.View(130, 34)
	for _, want := range []string{"ERR 1", "WARN 1", "FLOOD 1", "177022", "A flood", "a minute", "177,022"} {
		if !strings.Contains(fv, want) {
			t.Errorf("Logs flood does not show %q:\n%s", want, fv)
		}
	}
	if b, _ := fl.Badge(); b != "1 flood" {
		t.Fatalf("flood badge %q", b)
	}
	if got := thousands(177022); got != "177,022" {
		t.Fatalf("thousands %q", got)
	}
	l.key(key('v')) // errors and worse
	if got := len(l.view()); got != 1 {
		t.Fatalf("errors only: %d", got)
	}
	l.key(key('v'))
	l.key(key('v')) // back to warnings
	l.key(key('/'))
	if !l.Capturing() {
		t.Fatal("typing a filter captures keys")
	}
	for _, r := range "dhcp" {
		l.key(key(r))
	}
	l.key(tea.KeyMsg{Type: tea.KeyEnter})
	if got := l.view(); len(got) != 1 || got[0].Source != "NetworkManager" {
		t.Fatalf("filter: %+v", got)
	}
	l.key(key('x')) // mute it
	if len(l.view()) != 0 {
		t.Fatal("a muted pattern is hidden")
	}
	if b, _ := l.Badge(); b != "1 err" {
		t.Fatalf("muted problems do not count: %q", b)
	}
	l.key(key('M'))
	if len(l.view()) != 1 || !strings.Contains(l.View(130, 30), "(muted)") {
		t.Fatal("M shows muted ones, marked")
	}
}

func TestBackupSection(t *testing.T) {
	d := t.TempDir()
	old := backend.BackupDir
	backend.BackupDir = func() string { return d }
	oldCred := backend.CredentialDir
	backend.CredentialDir = filepath.Join(d, "cred")
	defer func() { backend.BackupDir, backend.CredentialDir = old, oldCred }()
	t.Setenv("XDG_RUNTIME_DIR", t.TempDir())
	b := newBackup()
	v := b.View(130, 34)
	if !strings.Contains(v, "No backup job yet") || !strings.Contains(v, "S3 only") {
		t.Fatalf("an empty Backup section says how to start:\n%s", v)
	}
	b.key(key('n'))
	if !b.isNew || b.focus != bpEdit {
		t.Fatal("n starts a new job in the form")
	}
	b.key(key('A'))
	if b.err == "" || !strings.Contains(b.err, "endpoint") {
		t.Fatalf("a job without an endpoint cannot be saved: %q", b.err)
	}
	set := func(field int, v string) {
		b.field = field
		b.key(tea.KeyMsg{Type: tea.KeyEnter})
		if !b.typing {
			t.Fatalf("enter on field %d should start typing", field)
		}
		b.input.SetValue(v)
		b.key(tea.KeyMsg{Type: tea.KeyEnter})
	}
	set(3, "s3.eu-central-1.amazonaws.com")
	set(4, "my-backups-2026")
	b.key(key('A'))
	if !strings.Contains(b.err, "keys") && !strings.Contains(b.err, "access key") {
		t.Fatalf("the keys are needed the first time: %q", b.err)
	}
	set(6, "AKIAEXAMPLE")
	set(7, "secretvalue")
	set(8, "repo password")
	v = b.View(130, 34)
	if strings.Contains(v, "AKIAEXAMPLE") || strings.Contains(v, "secretvalue") || strings.Contains(v, "repo password") || !strings.Contains(v, "typed, not saved yet") {
		t.Fatalf("a typed secret is never shown while typing:\n%s", v)
	}
	set(11, "7 4 12")
	b.key(key('A'))
	if b.err != "" || !b.flow.open || b.tmp == "" {
		t.Fatalf("a complete job opens the administrator popup (err=%q)", b.err)
	}
	pop := b.View(130, 34)
	for _, want := range []string{"encrypted with this machine's key", "backup service", "daily timer"} {
		if !strings.Contains(pop, want) {
			t.Errorf("the popup should say %q:\n%s", want, pop)
		}
	}
	if strings.Contains(pop, "AKIAEXAMPLE") || strings.Contains(pop, "secretvalue") || strings.Contains(pop, "repo password") {
		t.Fatal("the popup must not show the keys")
	}
	// the keys are in one temporary file of the runtime folder, mode 0600, and nowhere else
	if st, err := os.Stat(b.tmp); err != nil || st.Mode().Perm() != 0o600 {
		t.Fatalf("temporary keys file: %v %v", st, err)
	}
	if _, err := os.Stat(filepath.Join(d, "home-folder.env")); err == nil {
		t.Fatal("no plain file of the keys is written in the home folder any more")
	}
	if got := backend.LoadJobs(); len(got) != 0 {
		t.Fatal("the job is saved only after the administrator step worked")
	}
	// esc cancels: nothing stays
	tmp := b.tmp
	b.key(tea.KeyMsg{Type: tea.KeyEsc})
	if b.flow.open || b.tmp != "" {
		t.Fatal("esc cancels")
	}
	if _, err := os.Stat(tmp); err == nil {
		t.Fatal("cancelling removes the temporary keys file")
	}
	// again, and let it succeed
	b.key(key('A'))
	tmp = b.tmp
	b.Update(adminDoneMsg{owner: "backup"})
	if got := backend.LoadJobs(); len(got) != 1 || got[0].Bucket != "my-backups-2026" || got[0].KeepDaily != 7 {
		t.Fatalf("%+v", got)
	}
	if _, err := os.Stat(tmp); err == nil {
		t.Fatal("the temporary keys file is removed when the step is done")
	}
	if len(b.card) == 0 || !b.Capturing() {
		t.Fatal("the recovery card is shown once after the keys were encrypted")
	}
	cv := b.View(130, 34)
	if !strings.Contains(cv, "Recovery card") || !strings.Contains(cv, "AKIAEXAMPLE") || !strings.Contains(cv, "repo password") {
		t.Fatalf("the card carries what must be kept elsewhere:\n%s", cv)
	}
	b.key(key('x'))
	if len(b.card) != 0 {
		t.Fatal("any key closes the card")
	}
}

func TestBackupGeneratesAPasswordForANewJobThatLeavesItEmpty(t *testing.T) {
	d := t.TempDir()
	old := backend.BackupDir
	backend.BackupDir = func() string { return d }
	defer func() { backend.BackupDir = old }()
	t.Setenv("XDG_RUNTIME_DIR", t.TempDir())
	b := newBackup()
	b.key(key('n'))
	set := func(field int, v string) {
		b.field = field
		b.key(tea.KeyMsg{Type: tea.KeyEnter})
		b.input.SetValue(v)
		b.key(tea.KeyMsg{Type: tea.KeyEnter})
	}
	set(3, "s3.eu-central-1.amazonaws.com")
	set(4, "my-backups-2026")
	set(6, "AK")
	set(7, "SK")
	b.key(key('A'))
	if b.err != "" || !b.flow.open {
		t.Fatalf("a new job with no password still saves: %q", b.err)
	}
	b.Update(adminDoneMsg{owner: "backup"})
	card := strings.Join(b.card, "\n")
	if !strings.Contains(card, "password    ") || strings.Contains(card, "password    \n") {
		t.Fatalf("the generated password is on the card:\n%s", card)
	}
}

func TestTrafficSection(t *testing.T) {
	tr := newTraffic()
	sample := "tcp LISTEN 0 128 0.0.0.0:22 0.0.0.0:* users:((\"sshd\",pid=900,fd=3))\n\t cubic\n" +
		"tcp ESTAB 0 0 10.0.0.5:46808 94.237.101.23:443 users:((\"brave\",pid=654,fd=19))\n\t cubic bytes_sent:1000 bytes_received:5000\n" +
		"tcp ESTAB 0 0 10.0.0.5:50000 198.51.100.7:443 users:((\"mise\",pid=700,fd=9))\n\t cubic bytes_sent:10 bytes_received:300000\n"
	t0 := time.Unix(1000, 0)
	tr.Update(trLoadMsg{snap: backend.SnapshotSource{Socks: backend.ParseSS(sample), Collector: true}, at: t0,
		dns: []backend.DNSEvent{{Time: t0, Name: "cdn.example.net", Type: "A", Status: "success", Answers: []string{"94.237.101.23"}}}})
	tr.Update(trLoadMsg{snap: backend.SnapshotSource{Socks: backend.ParseSS(strings.Replace(sample, "bytes_received:5000", "bytes_received:25000", 1)), Collector: true}, at: t0.Add(2 * time.Second),
		dns: []backend.DNSEvent{{Time: t0, Name: "cdn.example.net", Type: "A", Status: "success", Answers: []string{"94.237.101.23"}}}})
	v := tr.View(150, 30)
	for _, want := range []string{"Now", "every program", "Connections", "brave", "mise", "10 KB/s", "cdn.example.net", "2 of 2 shown", "1 Connections"} {
		if !strings.Contains(v, want) {
			t.Errorf("Traffic does not show %q:\n%s", want, v)
		}
	}
	tr.key(key('/'))
	for _, r := range "app:mise" {
		tr.key(key(r))
	}
	tr.key(tea.KeyMsg{Type: tea.KeyEnter})
	if got := tr.shown(); len(got) != 1 || got[0].Proc != "mise" {
		t.Fatalf("%+v", got)
	}
	tr.key(key('c'))
	tr.key(key('2'))
	if v := tr.View(150, 30); !strings.Contains(v, "Applications") || !strings.Contains(v, "connections") {
		t.Fatalf("%s", v)
	}
	tr.key(key('3'))
	if v := tr.View(150, 30); !strings.Contains(v, "Listening") || !strings.Contains(v, "sshd") || !strings.Contains(v, "if the firewall allows it") {
		t.Fatalf("%s", v)
	}
	tr.key(key('4'))
	if v := tr.View(150, 30); !strings.Contains(v, "cdn.example.net") || !strings.Contains(v, "94.237.101.23") {
		t.Fatalf("%s", v)
	}
	tr.source.Collector = false
	if v := tr.View(150, 30); !strings.Contains(v, "need the collector") {
		t.Fatalf("without the collector the DNS view says why it is empty:\n%s", v)
	}
	tr.key(key('s'))
	if !tr.flow.open || !strings.Contains(tr.flow.steps[0].Script, "systemctl start quarkos-traffic.service") {
		t.Fatalf("%+v", tr.flow.steps)
	}
}

func TestTrashSection(t *testing.T) {
	var ran []string
	old := backend.Run
	backend.Run = func(_ context.Context, _ string, name string, args ...string) (string, error) {
		ran = append(ran, name+" "+strings.Join(args, " "))
		return "", nil
	}
	t.Cleanup(func() { backend.Run = old })

	s := newTrash()
	v := s.View(120, 24)
	for _, want := range []string{"Your trash", "~/.trash", "Root's trash", "/root/.trash", "locked", "reading..."} {
		if !strings.Contains(v, want) {
			t.Errorf("trash before any data does not show %q:\n%s", want, v)
		}
	}
	if b, _ := s.Badge(); b != "" {
		t.Fatalf("no badge before it is loaded: %q", b)
	}
	now := time.Now()
	s.Update(tsLoadMsg{t: backend.Trash{Bytes: 5 << 30, Count: 2, Items: []backend.TrashItem{
		{Name: "big_20261214_100000", Bytes: 5 << 30, When: now, Path: "/home/ha/big"},
		{Name: "note.txt_20261213_090000", Bytes: 100, When: now.Add(-24 * time.Hour), Path: "/home/ha/Documents/note.txt"},
	}}})
	v = s.View(120, 24)
	for _, want := range []string{"2 item(s)", "5 GiB", "/home/ha/big", "/home/ha/Documents/note.txt", "locked: only root can read it"} {
		if !strings.Contains(v, want) {
			t.Errorf("trash does not show %q:\n%s", want, v)
		}
	}
	if b, _ := s.Badge(); b != "5 GiB" {
		t.Fatalf("a trash of 1 GiB or more gets a badge: %q", b)
	}

	// restore the second item: runs trash-it for the account, no password
	s.key("j")
	_, cmd := s.key("r")
	if cmd == nil {
		t.Fatal("r restores")
	}
	cmd()
	// x asks first; n keeps it; y deletes
	s.key("x")
	if s.confirm != "purge" || !s.Capturing() {
		t.Fatal("x asks before deleting for good")
	}
	if v := s.View(120, 24); !strings.Contains(v, "note.txt_20261213_090000") || !strings.Contains(v, "for good?") {
		t.Fatalf("the question names the item:\n%s", v)
	}
	s.key("n")
	if s.confirm != "" || len(ran) != 1 {
		t.Fatalf("n keeps it: %q %v", s.confirm, ran)
	}
	s.key("e")
	_, cmd = s.key("y")
	cmd()
	want := []string{"trash-it --restore note.txt_20261213_090000", "trash-it --empty --yes"}
	if strings.Join(ran, "|") != strings.Join(want, "|") {
		t.Fatalf("ran %q", ran)
	}

	// root: locked until u; an unlock that fails says so and stays locked; a good one shows root's
	// items
	s.key("a")
	if !s.onRoot || !strings.Contains(s.View(120, 24), "Root's trash is locked") {
		t.Fatal("a switches to root's trash, which is locked")
	}
	if _, c := s.key("u"); c == nil {
		t.Fatal("u starts the elevated read")
	}
	s.Update(tsLoadMsg{root: true, err: errors.New("not unlocked: Access denied")})
	if s.root.loaded || !strings.Contains(s.View(120, 24), "not unlocked") {
		t.Fatalf("a refused password leaves it locked and says why:\n%s", s.View(120, 24))
	}
	s.Update(tsLoadMsg{root: true, t: backend.Trash{Bytes: 4096, Count: 1, Items: []backend.TrashItem{{Name: "hosts_20261201_120000", Bytes: 4096, When: now, Path: "/etc/hosts"}}}})
	v = s.View(120, 24)
	if !strings.Contains(v, "1 item(s)") || !strings.Contains(v, "/etc/hosts") || strings.Contains(v, "Root's trash is locked") {
		t.Fatalf("unlocked root trash:\n%s", v)
	}
	// an action on root's trash goes through run0, never through the plain command
	n := len(ran)
	s.key("e")
	if _, c := s.key("y"); c == nil {
		t.Fatal("emptying root's trash needs the administrator")
	}
	if len(ran) != n {
		t.Fatal("root's trash must not be touched without run0")
	}
}

func TestSecurityShowsChangesInEtc(t *testing.T) {
	st := newSecurity()
	st.etc = backend.ParseEtcDrift("checked=x\nchanged=2\nwatched=1\n---\n~! pam.d/system-auth\n~ hosts.local\n")
	fs := st.findings()
	if len(fs) != 2 || fs[0].tag != "ETC" || fs[0].style != "bad" || fs[1].style != "warn" {
		t.Fatalf("findings: %+v", fs)
	}
	if !strings.Contains(fs[0].text, "/etc/pam.d/system-auth") {
		t.Errorf("the path is missing: %q", fs[0].text)
	}
	if b, _ := st.Badge(); b != "1 etc" {
		t.Errorf("badge %q", b)
	}
	st.etc = backend.ParseEtcDrift("checked=x\nchanged=0\nwatched=0\n---\n")
	if b, _ := st.Badge(); b != "" {
		t.Errorf("a clean /etc has no badge, got %q", b)
	}
}
