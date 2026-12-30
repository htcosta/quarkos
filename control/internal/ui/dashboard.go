package ui

import (
	"fmt"
	"strings"
	"time"

	tea "github.com/charmbracelet/bubbletea"
	"github.com/charmbracelet/lipgloss"
	"github.com/charmbracelet/x/ansi"

	"quarkos/control/internal/backend"
)

// The dashboard: one tile per area with the one thing worth a glance. The fast numbers (processor,
// memory, network rates, battery) are read from /proc and /sys every second while the dashboard is
// the visible section; the slow ones (they ask nmcli, bluetoothctl, wpctl, sway and
// power-profiles-daemon) every ten seconds.

type (
	dashFastMsg struct {
		cpu     backend.CPUTimes
		cpuOK   bool
		mem     backend.Mem
		load    [3]float64
		temp    float64
		disks   []backend.Disk
		bat     backend.Battery
		rx, tx  uint64
		at      time.Time
		threads int
		trashB  uint64 // your trash, from the two numbers trash-it keeps (no walking)
		trashN  int
	}
	dashSlowMsg struct {
		wifi     backend.WifiStatus
		ssid     string
		signal   int
		btOn     bool
		btCount  int
		sink     backend.AudioNode
		haveSink bool
		profile  string
		screens  int
		fwPolicy string
		fwBase   int
		fwYours  int
		fwPaused int
		os       backend.OSStatus
		haveOS   bool
		posture  []backend.PostureItem
		audit    backend.AuditResult
		haveA    bool
		scan     backend.ScanState
		haveS    bool
		journal  bool // the three numbers below were read this time
		errs     int  // different error messages (a message that repeats 90 000 times is one)
		warns    int  // different warning messages
		floods   int  // messages that repeated backend.FloodMin times or more
		worst    backend.Problem
		denials  int
		expected int // of the denials: the ones quarkos' own policy causes on purpose
		unseen   int
		jobs     int
		jobsBad  int
		lastBack time.Time
	}
	dashVPNMsg struct { // the installed VPN clients (none when quarkos recipes cannot say)
		clients []backend.VPNClient
	}
	dashTickMsg     struct{ gen int }
	dashSlowTickMsg struct{ gen int }
	gotoMsg         struct{ name string } // open that section
)

const dashHistory = 60

type dashboard struct {
	// what the Hardware section found, for the Devices strip
	hardware                func() (string, bool)
	cpu                     backend.CPUUsage
	cpuHist, rxHist, txHist []float64
	prevCPU                 backend.CPUTimes
	havePrev                bool
	mem                     backend.Mem
	load                    [3]float64
	temp                    float64
	threads                 int
	disks                   []backend.Disk
	trashB                  uint64
	trashN                  int
	bat                     backend.Battery
	rx, tx                  float64
	totalRx, totalTx        uint64
	prevRx, prevTx          uint64
	prevAt                  time.Time
	slow                    dashSlowMsg
	haveSlow                bool
	vpn                     []backend.VPNClient
	focus                   int
	slowRuns                int
	journal                 dashSlowMsg
	gen                     int
	focused                 bool
	cols                    int // tiles per row in the last view: Up and Down move by one row
}

func newDashboard() *dashboard { return &dashboard{cols: 3} }

type dashTile struct{ title, goTo string }

// the tiles in reading order, and the section each one opens
var dashTiles = []dashTile{
	{"CPU", "dashboard"}, {"Memory", "dashboard"}, {"Disk", "dashboard"},
	{"Power", "power"}, {"Wi-Fi", "wifi"}, {"VPN", "vpn"}, {"Traffic", "traffic"},
	{"Firewall", "firewall"}, {"Updates", "updates"}, {"Security", "security"},
	{"SELinux", "selinux"}, {"Logs", "logs"}, {"Backup", "backup"},
}

// tiles are the tiles that are drawn: all of dashTiles, except that VPN is there only when a VPN
// client is installed (the grid closes up without it).
func (t *dashboard) tiles() []dashTile {
	if len(t.vpn) > 0 {
		return dashTiles
	}
	var out []dashTile
	for _, d := range dashTiles {
		if d.title != "VPN" {
			out = append(out, d)
		}
	}
	return out
}

func (t *dashboard) Title() string     { return "Dashboard" }
func (t *dashboard) Capturing() bool   { return false }
func (t *dashboard) SelfPaneled() bool { return true }
func (t *dashboard) Panels() int       { return len(t.tiles()) }

// selectSection puts the focus on the tile that opens the named section (nothing happens when no
// tile does).
func (t *dashboard) selectSection(name string) {
	for i, d := range t.tiles() {
		if d.goTo == name {
			t.focus = i
			return
		}
	}
}
func (t *dashboard) Help() string {
	return "←↑↓→ tile  ·  tab next tile  ·  enter open  ·  r refresh"
}
func (t *dashboard) Init() tea.Cmd                   { return nil }
func (t *dashboard) Badge() (string, lipgloss.Style) { return "", styMuted }

func (t *dashboard) fast() tea.Cmd {
	return func() tea.Msg {
		c, ok := backend.ReadCPUTimes()
		rx, tx := backend.ReadNetBytes()
		tb, tn, _ := backend.TrashStat()
		return dashFastMsg{cpu: c, cpuOK: ok, mem: backend.ReadMem(), load: backend.ReadLoad(), temp: backend.ReadTemp(),
			disks: backend.ReadDisks(), bat: backend.ReadBattery(), rx: rx, tx: tx, at: time.Now(), threads: backend.Threads(), trashB: tb, trashN: tn}
	}
}

func (t *dashboard) slowLoad() tea.Cmd {
	// the journal (counts over 24 hours) is asked once at the start and then every five minutes, the
	// rest every ten seconds
	withJournal := t.slowRuns%30 == 0
	t.slowRuns++
	return func() tea.Msg {
		var m dashSlowMsg
		m.wifi = backend.WifiStatusNow()
		if m.wifi.Present && m.wifi.Radio {
			if nets, err := backend.ScanWifi(false); err == nil {
				for _, n := range nets {
					if n.InUse {
						m.ssid, m.signal = n.SSID, n.Signal
					}
				}
			}
		}
		if st := backend.BtStatusNow(); st.Present {
			m.btOn = st.Powered
			if devs, err := backend.ListDevices(); err == nil {
				for _, d := range devs {
					if d.Connected {
						m.btCount++
					}
				}
			}
		}
		if a, err := backend.ReadAudio(); err == nil {
			for _, s := range a.Sinks {
				if s.Default {
					m.sink, m.haveSink = s, true
				}
			}
		}
		if ps, err := backend.ListProfiles(); err == nil {
			for _, p := range ps {
				if p.Active {
					m.profile = p.Name
				}
			}
		}
		if outs, err := backend.ListOutputs(); err == nil {
			m.screens = len(outs)
		}
		pol, base := backend.ReadBase()
		m.fwPolicy, m.fwBase = pol, len(base)
		rules, _ := backend.ListRules()
		m.fwYours = len(rules)
		for _, r := range rules {
			if r.Paused {
				m.fwPaused++
			}
		}
		m.os, m.haveOS = backend.ReadOSStatus()
		m.posture = backend.ReadPosture()
		m.audit, m.haveA = backend.LoadAudit()
		m.scan, m.haveS = backend.LoadScanState()
		for _, j := range backend.LoadJobs() {
			m.jobs++
			sc := backend.ReadSchedule(j)
			if sc.Result != "" && sc.Result != "success" {
				m.jobsBad++
			}
			if sc.Last.After(m.lastBack) {
				m.lastBack = sc.Last
			}
		}
		if withJournal {
			m.journal = true
			st := backend.LoadState()
			muted := map[string]bool{}
			for _, k := range st.Muted {
				muted[k] = true
			}
			if ps, err := backend.ReadProblems("-24h", muted); err == nil {
				for _, p := range ps {
					if p.Muted {
						continue
					}
					if p.Level <= 3 {
						m.errs++
					} else {
						m.warns++
					}
					if p.Flood() {
						m.floods++
						if p.Count > m.worst.Count {
							m.worst = p
						}
					}
				}
			}
			if ds, err := backend.ReadDenials("-24h"); err == nil {
				for _, d := range ds {
					m.denials += d.Count
					if _, exp := d.Expected(); exp {
						m.expected += d.Count
					} else if !st.Reviewed[d.Key] {
						m.unseen++
					}
				}
			}
		}
		return m
	}
}

// loadVPN asks quarkos recipes which VPN clients are installed. It has its own command because the
// answer takes longer than the other slow ones (the recipe asks each client's own program).
func (t *dashboard) loadVPN() tea.Cmd {
	return func() tea.Msg {
		cs, _ := backend.VPNClients()
		return dashVPNMsg{cs}
	}
}

func (t *dashboard) tick() tea.Cmd {
	gen := t.gen
	return tea.Tick(time.Second, func(time.Time) tea.Msg { return dashTickMsg{gen} })
}

func (t *dashboard) slowTick() tea.Cmd {
	gen := t.gen
	return tea.Tick(10*time.Second, func(time.Time) tea.Msg { return dashSlowTickMsg{gen} })
}

func push(h []float64, v float64) []float64 {
	h = append(h, v)
	if len(h) > dashHistory {
		h = h[len(h)-dashHistory:]
	}
	return h
}

func (t *dashboard) Update(msg tea.Msg) (tab, tea.Cmd) {
	switch m := msg.(type) {
	case focusMsg:
		t.focused, t.gen = true, m.gen
		return t, tea.Batch(t.fast(), t.slowLoad(), t.loadVPN(), t.tick(), t.slowTick())
	case blurMsg:
		t.focused = false
	case dashTickMsg:
		if t.focused && m.gen == t.gen {
			return t, tea.Batch(t.fast(), t.tick())
		}
	case dashSlowTickMsg:
		if t.focused && m.gen == t.gen {
			return t, tea.Batch(t.slowLoad(), t.loadVPN(), t.slowTick())
		}
	case dashVPNMsg:
		t.vpn = m.clients
	case dashSlowMsg:
		if m.journal {
			t.journal = m
		} else { // keep the journal numbers of the last full read
			m.errs, m.warns, m.floods, m.worst, m.denials, m.expected, m.unseen, m.journal = t.journal.errs, t.journal.warns, t.journal.floods, t.journal.worst, t.journal.denials, t.journal.expected, t.journal.unseen, t.journal.journal
		}
		t.slow, t.haveSlow = m, true
	case dashFastMsg:
		if m.cpuOK {
			if t.havePrev {
				t.cpu = backend.CPUBetween(t.prevCPU, m.cpu)
				t.cpuHist = push(t.cpuHist, t.cpu.Busy)
			}
			t.prevCPU, t.havePrev = m.cpu, true
		}
		t.mem, t.load, t.temp, t.disks, t.bat, t.threads = m.mem, m.load, m.temp, m.disks, m.bat, m.threads
		t.trashB, t.trashN = m.trashB, m.trashN
		if !t.prevAt.IsZero() {
			if dt := m.at.Sub(t.prevAt).Seconds(); dt > 0 && m.rx >= t.prevRx && m.tx >= t.prevTx {
				t.rx, t.tx = float64(m.rx-t.prevRx)/dt, float64(m.tx-t.prevTx)/dt
				t.rxHist, t.txHist = push(t.rxHist, t.rx), push(t.txHist, t.tx)
			}
		}
		t.prevRx, t.prevTx, t.prevAt = m.rx, m.tx, m.at
		t.totalRx, t.totalTx = m.rx, m.tx
	case tea.KeyMsg:
		tiles := t.tiles()
		t.focus = min(t.focus, len(tiles)-1) // the VPN tile can go away
		switch m.String() {
		case "tab", "right", "l":
			t.focus = (t.focus + 1) % len(tiles)
		case "shift+tab", "left", "h":
			t.focus = (t.focus + len(tiles) - 1) % len(tiles)
		case "down", "j":
			t.focus = min(t.focus+max(t.cols, 1), len(tiles)-1)
		case "up", "k":
			t.focus = max(t.focus-max(t.cols, 1), 0)
		case "r":
			return t, tea.Batch(t.fast(), t.slowLoad(), t.loadVPN())
		case "enter":
			if g := tiles[t.focus].goTo; g != "dashboard" {
				return t, func() tea.Msg { return gotoMsg{g} }
			}
		}
	}
	return t, nil
}

func dash(v string) string {
	if v == "" {
		return "-"
	}
	return v
}

func (t *dashboard) tile(name string, w int) (title, note string, lines []string) {
	in := w - 4
	bar := min(in-6, 28)
	switch name {
	case "CPU":
		title = "CPU"
		lines = []string{
			fmt.Sprintf("%s  %s", styBold.Render(fmt.Sprintf("%3.0f%%", t.cpu.Busy)), spark(t.cpuHist, 100, min(in-6, 30), styAccent)),
			meter(t.cpu.Busy, bar),
			kv("user", fmt.Sprintf("%.0f%%", t.cpu.User)) + "  " + kv("system", fmt.Sprintf("%.0f%%", t.cpu.System)) + "  " + kv("iowait", fmt.Sprintf("%.0f%%", t.cpu.IOWait)),
			kv("load", fmt.Sprintf("%.2f %.2f %.2f", t.load[0], t.load[1], t.load[2])),
		}
		l := kv("threads", fmt.Sprint(t.threads))
		if t.temp > 0 {
			l += "   " + kv("temp", fmt.Sprintf("%.0f°C", t.temp))
		}
		lines = append(lines, l)
	case "Memory":
		title = "Memory"
		used, total := t.mem.Used(), t.mem.Total
		pct := 0.0
		if total > 0 {
			pct = float64(used) * 100 / float64(total)
		}
		lines = []string{
			styBold.Render(humanBytes(used)) + " / " + humanBytes(total) + "   " + styBold.Render(fmt.Sprintf("%.0f%%", pct)),
			meter(pct, bar),
			kv("cache", humanBytes(t.mem.Cached)) + "   " + kv("free", humanBytes(t.mem.Available)),
		}
		if t.mem.SwapTotal > 0 {
			lines = append(lines, kv("swap", humanBytes(t.mem.SwapTotal-t.mem.SwapFree)+" / "+humanBytes(t.mem.SwapTotal)))
		}
	case "Disk":
		title = "Disk"
		for _, d := range t.disks {
			pct := float64(d.Used) * 100 / float64(d.Total)
			lines = append(lines, styMuted.Render(pad(d.Mount, 11))+styBold.Render(humanBytes(d.Used))+" / "+humanBytes(d.Total)+"  "+fmt.Sprintf("%.0f%%", pct))
			lines = append(lines, meter(pct, bar))
		}
		if t.trashN > 0 {
			lines = append(lines, kv("trash", fmt.Sprintf("%d item(s) · %s", t.trashN, humanBytes(t.trashB))))
		}
	case "Power":
		title, note = "Power", ""
		b := t.bat
		if !b.Present {
			lines = []string{styMuted.Render("no battery"), kv("profile", dash(t.slow.profile))}
			break
		}
		state := styWarn.Render(strings.ToLower(b.Status))
		if b.AC && b.Status != "Charging" {
			state = styGood.Render(strings.ToLower(b.Status))
		}
		l := styBold.Render(fmt.Sprintf("%d%%", b.Percent)) + " " + state
		if r := b.Remaining(); r > 0 {
			l += "   " + fmt.Sprintf("%d h %02d min", int(r.Hours()), int(r.Minutes())%60)
		}
		lines = []string{l, meter(float64(100-b.Percent), bar)} // placeholder replaced below
		lines[1] = meterStyled(float64(b.Percent), bar, batteryStyle(b))
		if b.PowerW > 0 {
			lines[1] += fmt.Sprintf("  %.1f W", b.PowerW)
		}
		l3 := kv("profile", dash(t.slow.profile))
		if h := b.Health(); h > 0 {
			l3 += "   " + kv("health", fmt.Sprintf("%d%%", h))
		}
		lines = append(lines, l3)
		if b.StopLimit >= 0 {
			lines = append(lines, kv("charge limit", fmt.Sprintf("stops at %d%%", b.StopLimit)))
		}
	case "Wi-Fi":
		title, note = "Wi-Fi", ""
		switch {
		case !t.haveSlow:
			lines = []string{styMuted.Render("reading...")}
		case !t.slow.wifi.Present:
			lines = []string{styMuted.Render("no Wi-Fi adapter")}
		case !t.slow.wifi.Radio:
			lines = []string{styWarn.Render(glyphWarn + " Wi-Fi radio is off")}
		case t.slow.ssid == "":
			lines = []string{styMuted.Render(glyphNote + " not connected")}
		default:
			lines = []string{styGood.Render(glyphOK) + " " + styBold.Render(t.slow.ssid), meter(float64(t.slow.signal), min(bar, 16)) + "  " + fmt.Sprintf("%d%%", t.slow.signal)}
		}
	case "VPN":
		title = "VPN"
		up := 0
		nw := 0
		for _, c := range t.vpn {
			nw = max(nw, lipgloss.Width(c.Label()))
		}
		for _, c := range t.vpn {
			if c.State == "connected" {
				up++
			}
			lines = append(lines, vpnDot(c.State)+" "+pad(c.Label(), nw+2)+vpnStyle(c.State).Render(vpnShortWords(c))+vpnLock(c))
		}
		note = fmt.Sprintf("%d of %d", up, len(t.vpn))
	case "Traffic":
		title = "Traffic"
		g := min(in-14, 24)
		lines = []string{
			styAccent.Render("↓") + " " + styBold.Render(pad(humanRate(t.rx), 10)) + " " + spark(t.rxHist, 0, g, styAccent),
			lipgloss.NewStyle().Foreground(lipgloss.Color("5")).Render("↑") + " " + styBold.Render(pad(humanRate(t.tx), 10)) + " " + spark(t.txHist, 0, g, lipgloss.NewStyle().Foreground(lipgloss.Color("5"))),
			kv("since boot", "↓ "+humanBytes(t.totalRx)+"  ↑ "+humanBytes(t.totalTx)),
		}
	case "Firewall":
		title, note = "Firewall", ""
		switch {
		case !t.haveSlow:
			lines = []string{styMuted.Render("reading...")}
		case t.slow.fwPolicy == "":
			lines = []string{styWarn.Render(glyphWarn + " no firewall file found")}
		default:
			in := styGood.Render("blocked") + " unless allowed"
			if t.slow.fwPolicy != "drop" {
				in = styBad.Render("not blocking")
			}
			lines = []string{styGood.Render(glyphOK) + " active", kv("incoming", in), kv("rules   ", fmt.Sprintf("%d built in, %d yours", t.slow.fwBase, t.slow.fwYours))}
			if t.slow.fwPaused > 0 {
				lines = append(lines, styWarn.Render(fmt.Sprintf(glyphWarn+" %d of yours paused", t.slow.fwPaused)))
			}
		}
	case "Updates":
		title, note = "Updates", ""
		switch {
		case !t.haveSlow:
			lines = []string{styMuted.Render("reading...")}
		case !t.slow.haveOS:
			lines = []string{styMuted.Render(glyphNote + " the image was never checked"), styMuted.Render("open Updates and press c")}
		default:
			state := map[string]string{"none": styGood.Render("✓ up to date"), "available": styWarn.Render(glyphWarn + " newer image available"), "staged": styWarn.Render(glyphWarn + " restart to use the new image"), "stale": styMuted.Render(glyphNote + " not checked since this start")}[t.slow.os.Update]
			if state == "" {
				state = styWarn.Render(glyphWarn + " last check had no answer")
			}
			lines = []string{kv("quarkos", state), kv("version ", dash(t.slow.os.Version)), kv("checked ", backend.Ago(t.slow.os.Checked, time.Now()))}
		}
	case "Security":
		title, note = "Security", ""
		if !t.haveSlow {
			lines = []string{styMuted.Render("reading...")}
			break
		}
		for _, p := range t.slow.posture {
			if p.State == "ok" {
				continue
			}
			lines = append(lines, stateGlyph(p.State)+" "+p.Name+styMuted.Render(" "+clip(p.Detail, max(w-18, 8))))
		}
		if len(lines) == 0 {
			lines = append(lines, styGood.Render("✓")+" boot, SELinux, disk, firewall, USB")
		}
		if t.slow.haveA {
			l := styGood.Render("✓") + fmt.Sprintf(" audit %d ok, 0 fail", t.slow.audit.OK)
			if t.slow.audit.Fail > 0 {
				l = styBad.Render("✗") + fmt.Sprintf(" audit %d failed", t.slow.audit.Fail)
			}
			lines = append(lines, l)
		}
		if t.slow.haveS {
			g := styGood.Render("✓") + " grype 0 critical, 0 high"
			if t.slow.scan.Critical+t.slow.scan.High > 0 {
				g = styWarn.Render(glyphWarn) + fmt.Sprintf(" grype %d critical, %d high", t.slow.scan.Critical, t.slow.scan.High)
			}
			lines = append(lines, g)
		}
	case "SELinux":
		title, note = "SELinux", ""
		switch {
		case !t.haveSlow || !t.slow.journal:
			lines = []string{styMuted.Render("reading the journal...")}
		default:
			mode := styGood.Render("✓ enforcing")
			for _, p := range t.slow.posture {
				if p.Name == "SELinux" && p.State != "ok" {
					mode = styBad.Render("✗ " + p.Detail)
				}
			}
			lines = []string{mode, kv(pad("24 hours", 12), denialsText(t.slow.denials, t.slow.expected)), kv("not reviewed", fmt.Sprint(t.slow.unseen))}
		}
	case "Logs":
		title, note = "Logs", ""
		if !t.haveSlow || !t.slow.journal {
			lines = []string{styMuted.Render("reading the journal...")}
			break
		}
		lines = []string{kv("24 hours", styBad.Render(fmt.Sprintf("✗ %d errors", t.slow.errs))+"  "+styWarn.Render(fmt.Sprintf(glyphWarn+" %d warnings", t.slow.warns)))}
		if t.slow.floods > 0 {
			lines = append(lines, floodText(t.slow.floods, t.slow.worst))
		}
		if t.slow.errs+t.slow.warns == 0 {
			lines = []string{styGood.Render("✓ no warnings or errors in 24 hours")}
		}
	case "Backup":
		title, note = "Backup", ""
		switch {
		case !t.haveSlow:
			lines = []string{styMuted.Render("reading...")}
		case t.slow.jobs == 0:
			lines = []string{styMuted.Render(glyphNote + " no backup job"), styMuted.Render("open Backup and press n")}
		default:
			l := styGood.Render("✓") + fmt.Sprintf(" %d job(s)", t.slow.jobs)
			if t.slow.jobsBad > 0 {
				l = styBad.Render("✗") + fmt.Sprintf(" %d of %d failed last time", t.slow.jobsBad, t.slow.jobs)
			}
			last := "never"
			if !t.slow.lastBack.IsZero() {
				last = backend.Ago(t.slow.lastBack, time.Now())
			}
			lines = []string{l, kv("last run", last)}
		}
	}
	return
}

func batteryStyle(b backend.Battery) lipgloss.Style {
	switch {
	case b.Status == "Charging" || b.AC:
		return styGood
	case b.Percent <= 10:
		return styBad
	case b.Percent <= 25:
		return styWarn
	}
	return styGood
}

// hardwareText is what the Hardware section has found (set by the program, which owns both):
// firmware updates or USB devices that wait for you.
func (t *dashboard) hardwareText() string {
	if t.hardware == nil {
		return styMuted.Render("-")
	}
	txt, warn := t.hardware()
	if warn {
		return styWarn.Render(txt)
	}
	return styGood.Render(txt)
}

func (t *dashboard) devices() string {
	s := t.slow
	if !t.haveSlow {
		return styMuted.Render("reading...")
	}
	bt := styMuted.Render(glyphNote + " off")
	if s.btOn {
		bt = styGood.Render(glyphOK) + fmt.Sprintf(" %d connected", s.btCount)
	}
	sound := styMuted.Render("-")
	if s.haveSink {
		sound = fmt.Sprintf("%.0f%%", s.sink.Volume*100)
		if s.sink.Muted {
			sound = styWarn.Render("muted")
		}
	}
	parts := []string{
		styBold.Render("Bluetooth") + " " + bt,
		styBold.Render("Sound") + " " + sound,
		styBold.Render("Displays") + " " + fmt.Sprint(s.screens),
		styBold.Render("Profile") + " " + dash(s.profile),
		styBold.Render("Hardware") + " " + t.hardwareText(),
		styBold.Render("Trash") + " " + fmt.Sprintf("%d items", t.trashN),
	}
	return strings.Join(parts, "     ")
}

// compactLine is the one line a tile shows when the window is too small for the full tile.
func (t *dashboard) compactLine(name string, w int) string {
	dot := styMuted.Render(" · ")
	switch name {
	case "CPU":
		l := styBold.Render(fmt.Sprintf("%.0f%%", t.cpu.Busy))
		if t.temp > 0 {
			l += dot + fmt.Sprintf("%.0f°C", t.temp)
		}
		return l + dot + fmt.Sprintf("load %.2f", t.load[0])
	case "Memory":
		pct := 0.0
		if t.mem.Total > 0 {
			pct = float64(t.mem.Used()) * 100 / float64(t.mem.Total)
		}
		return humanBytes(t.mem.Used()) + " / " + humanBytes(t.mem.Total) + dot + styBold.Render(fmt.Sprintf("%.0f%%", pct))
	case "Disk":
		if len(t.disks) == 0 {
			return styMuted.Render("reading...")
		}
		d := t.disks[0]
		l := humanBytes(d.Used) + " / " + humanBytes(d.Total) + dot + styBold.Render(fmt.Sprintf("%.0f%%", float64(d.Used)*100/float64(d.Total)))
		if t.trashN > 0 {
			l += dot + fmt.Sprintf("trash %s", humanBytes(t.trashB))
		}
		return l
	case "Power":
		b := t.bat
		if !b.Present {
			return styMuted.Render("no battery") + dot + kv("profile", dash(t.slow.profile))
		}
		l := styBold.Render(fmt.Sprintf("%d%%", b.Percent)) + " " + strings.ToLower(b.Status)
		if b.PowerW > 0 {
			l += dot + fmt.Sprintf("%.1f W", b.PowerW)
		}
		return l
	case "Traffic":
		return styAccent.Render("↓") + " " + styBold.Render(humanRate(t.rx)) + "  " + lipgloss.NewStyle().Foreground(lipgloss.Color("5")).Render("↑") + " " + styBold.Render(humanRate(t.tx))
	}
	// the others: the first two lines of the full tile that are not a meter
	_, _, lines := t.tile(name, w)
	var keep []string
	for _, l := range lines {
		if strings.Contains(l, "█") || strings.Contains(l, "░") || strings.TrimSpace(l) == "" {
			continue
		}
		// the label column of the full tile is no column on one line
		keep = append(keep, strings.Replace(l, pad("24 hours", 12), "24 hours", 1))
		if len(keep) == 2 {
			break
		}
	}
	// a note already starts with the dot
	if len(keep) == 2 && strings.HasPrefix(ansi.Strip(keep[1]), glyphNote) {
		return keep[0] + " " + keep[1]
	}
	return strings.Join(keep, dot)
}

// layout: how many tiles side by side, how tall each one is, and whether they are the one-line
// compact kind. Tiles are full when all of them fit; compact when they fit that way; and when even
// that is too much the page scrolls (the focused tile stays in view).
func (t *dashboard) layout(w, h int) (cols, th int, compact bool) {
	switch {
	case w < 70:
		cols = 1
	case w < 110:
		cols = 2
	case w < 170:
		cols = 3
	default:
		cols = 4
	}
	rowsN := (len(t.tiles()) + cols - 1) / cols
	if per := (h - 3) / rowsN; per >= 7 {
		return cols, min(per, 11), false // taller windows get taller tiles
	}
	return cols, 3, true
}

func (t *dashboard) View(w, h int) string {
	cols, th, compact := t.layout(w, h)
	t.cols = cols
	gap := 1
	// the tiles share the whole width: the cells left over from the division go to the first
	// columns, one each, so the last tile ends where the Devices strip and the key line end
	space := w - gap*(cols-1)
	twOf := func(c int) int {
		if c < space%cols {
			return space/cols + 1
		}
		return space / cols
	}
	tiles := t.tiles()
	t.focus = min(t.focus, len(tiles)-1)
	rowsN := (len(tiles) + cols - 1) / cols
	showDevices := rowsN*th+3 <= h
	visible := rowsN // how many rows of tiles the window shows
	first := 0
	if !showDevices {
		visible = max(h/th, 1)
		// scroll: the focused tile's row stays in view; one line under the tiles says so
		if visible < rowsN {
			visible = max((h-1)/th, 1)
			fr := t.focus / cols
			first = max(0, min(fr-visible+1, rowsN-visible))
			if fr < first {
				first = fr
			}
		}
	}
	var rows []string
	for r := first; r < rowsN && r < first+visible; r++ {
		var blocks []string
		for c := 0; c < cols && r*cols+c < len(tiles); c++ {
			i, tw := r*cols+c, twOf(c)
			title, note, lines := t.tile(tiles[i].title, tw)
			if compact {
				lines = []string{t.compactLine(tiles[i].title, tw)}
			}
			blocks = append(blocks, panel(title, note, strings.Join(lines, "\n"), tw, th, i == t.focus))
		}
		rows = append(rows, joinH(gap, blocks...))
	}
	out := strings.Join(rows, "\n")
	if showDevices {
		out += "\n" + panel("Devices", "", t.devices(), w, 3, false)
	} else if visible < rowsN {
		out += "\n" + styMuted.Render(fmt.Sprintf("  rows %d to %d of %d: the arrow keys scroll", first+1, min(first+visible, rowsN), rowsN))
	}
	ls := strings.Split(out, "\n")
	if len(ls) > h {
		ls = ls[:h]
	}
	return strings.Join(ls, "\n")
}

// denialsText says how many SELinux denials there were and how many of them quarkos' own policy
// causes on purpose (a sandbox asking for a user namespace).
func denialsText(total, expected int) string {
	return fmt.Sprintf("%d denials", total) + expectedText(expected)
}

func expectedText(expected int) string {
	if expected <= 0 {
		return ""
	}
	return fmt.Sprintf(", %d expected", expected)
}

// floodText is the line of the Logs tile that names a flood: one message that repeated so often
// that the plain counts would hide everything else.
func floodText(n int, worst backend.Problem) string {
	l := styBad.Render(glyphBad+" flood") + " " + clip(worst.Source, 16) + " " + styBold.Render(thousands(worst.Count)+"×")
	if n > 1 {
		l += styMuted.Render(fmt.Sprintf(" +%d more", n-1))
	}
	return l
}

// thousands writes 177022 as 177,022.
func thousands(n int) string {
	s := fmt.Sprint(n)
	for i := len(s) - 3; i > 0; i -= 3 {
		s = s[:i] + "," + s[i:]
	}
	return s
}
