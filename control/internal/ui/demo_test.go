package ui

import (
	"fmt"
	"os"
	"testing"
	"time"

	tea "github.com/charmbracelet/bubbletea"
	"github.com/charmbracelet/lipgloss"
	"github.com/muesli/termenv"

	"quarkos/control/internal/backend"
)

// TestRenderDemoDashboard writes the dashboard of a healthy laptop as the terminal sees it (colour
// codes included) to $QUARKOS_DEMO_OUT, for the picture on the documentation's landing page
// (design/gen-cli-shots.py). The numbers are made up; the layout and the colours are the program's.
// $QUARKOS_DEMO_MODE is dark or light, $QUARKOS_DEMO_SIZE is COLSxROWS. Without the variable the
// test does nothing.
func TestRenderDemoDashboard(t *testing.T) {
	out := os.Getenv("QUARKOS_DEMO_OUT")
	if out == "" {
		t.Skip("QUARKOS_DEMO_OUT is not set")
	}
	lipgloss.SetColorProfile(termenv.TrueColor)
	applyMode(os.Getenv("QUARKOS_DEMO_MODE"))
	w, h := 154, 41
	if sz := os.Getenv("QUARKOS_DEMO_SIZE"); sz != "" {
		if _, err := fmt.Sscanf(sz, "%dx%d", &w, &h); err != nil {
			t.Fatal(err)
		}
	}
	a := sized("", w, h)
	a.host = backend.Host{Name: "quarkos", User: "iris", Uptime: 3*time.Hour + 12*time.Minute}
	d := a.secs[0].t.(*dashboard)
	d.hardware = func() (string, bool) { return styGood.Render("ok"), false }
	now := time.Now()
	cpu := func(busy uint64) backend.CPUTimes {
		return backend.CPUTimes{User: busy * 6, System: busy * 2, IOWait: busy / 2, Idle: 1000 - busy*8 - busy/2}
	}
	var c backend.CPUTimes
	for i, busy := range []uint64{8, 14, 9, 31, 22, 12, 40, 18, 11, 25, 16, 9, 13} {
		s := cpu(busy)
		c = backend.CPUTimes{User: c.User + s.User, System: c.System + s.System, IOWait: c.IOWait + s.IOWait, Idle: c.Idle + s.Idle}
		d.Update(dashFastMsg{
			cpu: c, cpuOK: true, at: now.Add(time.Duration(i) * time.Second),
			mem:   backend.Mem{Total: 15 << 30, Available: 11<<30 + 300<<20, Cached: 4<<30 + 100<<20, SwapTotal: 4 << 30, SwapFree: 4<<30 - 120<<20},
			load:  [3]float64{0.62, 0.48, 0.41},
			disks: []backend.Disk{{Mount: "system", Total: 232 << 30, Used: 27 << 30}, {Mount: "/boot", Total: 973 << 20, Used: 144 << 20}},
			bat:   backend.Battery{Present: true, Percent: 82, Status: "Discharging", PowerW: 7.4, NowWh: 33, FullWh: 40, DesignWh: 47, StopLimit: -1, StartLimit: -1},
			rx:    uint64(i) * 180_000, tx: uint64(i) * 24_000, threads: 4, temp: 47,
		})
	}
	d.vpn = []backend.VPNClient{
		{Name: "netbird", Title: "NetBird", State: "connected", Bar: true},
		{Name: "twingate", Title: "Twingate", State: "connected", Bar: true},
	}
	d.totalRx, d.totalTx = 3<<30+420<<20, 310<<20
	d.slow, d.haveSlow = dashSlowMsg{
		wifi: backend.WifiStatus{Present: true, Radio: true, Device: "wlan0", State: "connected"}, ssid: "Home", signal: 78,
		btOn: true, btCount: 1, sink: backend.AudioNode{Volume: 0.4}, haveSink: true, profile: "balanced", screens: 1,
		fwPolicy: "drop", fwBase: 9, fwYours: 2,
		os:     backend.OSStatus{Update: "none", Version: "45.20261218.0", Checked: now.Add(-2 * time.Hour)},
		haveOS: true,
		audit:  backend.AuditResult{OK: 271}, haveA: true,
		scan: backend.ScanState{GrypeAvailable: "true"}, haveS: true,
		journal: true, errs: 0, warns: 3, denials: 0, jobs: 2, lastBack: now.Add(-6 * time.Hour),
	}, true
	a.Update(tea.WindowSizeMsg{Width: w, Height: h})
	if err := os.WriteFile(out, []byte(a.View()), 0o644); err != nil {
		t.Fatal(err)
	}
}
