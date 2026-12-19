package ui

import (
	"strings"
	"testing"

	tea "github.com/charmbracelet/bubbletea"
	"github.com/charmbracelet/lipgloss"

	"quarkos/control/internal/backend"
)

func keyType(t tea.KeyType) tea.KeyMsg { return tea.KeyMsg{Type: t} }

func sized(name string, w, h int) *App {
	a := New(name)
	a.Update(tea.WindowSizeMsg{Width: w, Height: h})
	return a
}

// Option C: there is no list of sections. The dashboard is home, Enter on a tile opens a section,
// Esc comes back to the same tile.
func TestEscGoesHomeToTheSameTile(t *testing.T) {
	a := sized("", 120, 30)
	d := a.secs[0].t.(*dashboard)
	d.focus = 10 // Logs
	_, cmd := a.Update(keyType(tea.KeyEnter))
	if g, ok := cmd().(gotoMsg); !ok || g.name != "logs" {
		t.Fatalf("Enter on the Logs tile must go to logs, got %#v", cmd())
	}
	a.Update(gotoMsg{"logs"})
	if a.secs[a.active].name != "logs" {
		t.Fatalf("went to %s", a.secs[a.active].name)
	}
	d.focus = 0 // somewhere else, as if the dashboard had been left for a while
	a.Update(keyType(tea.KeyEsc))
	if a.active != 0 {
		t.Fatal("Esc from a page goes to the dashboard")
	}
	if d.focus != 10 {
		t.Fatalf("the Logs tile should be selected again, the focus is on tile %d", d.focus)
	}
	a.Update(keyType(tea.KeyEsc))
	if a.active != 0 {
		t.Fatal("Esc on the dashboard does nothing")
	}
}

func TestTabNeverChangesSection(t *testing.T) {
	a := sized("selinux", 120, 30) // one panel
	before := a.active
	a.Update(keyType(tea.KeyTab))
	a.Update(keyType(tea.KeyShiftTab))
	if a.active != before {
		t.Fatal("Tab on a page must not move to another section")
	}
}

func TestArrowsMoveBetweenPanels(t *testing.T) {
	a := sized("wifi", 120, 30)
	w := a.secs[1].t.(*wifiTab)
	if w.focus != 0 {
		t.Fatalf("starts on the networks, got %d", w.focus)
	}
	a.Update(keyType(tea.KeyLeft))
	if w.focus != 0 || a.active != 1 {
		t.Fatal("Left from the left-most panel does nothing: there is no list to the left any more")
	}
	a.Update(keyType(tea.KeyRight))
	if w.focus != 1 {
		t.Fatal("Right goes to the next panel")
	}
	a.Update(keyType(tea.KeyRight))
	if w.focus != 1 {
		t.Fatal("Right from the right-most panel does nothing")
	}
	a.Update(keyType(tea.KeyLeft))
	if w.focus != 0 {
		t.Fatal("Left comes back")
	}
}

func TestPagesThatNeedTheArrowsKeepThem(t *testing.T) {
	a := sized("sound", 120, 30)
	a.Update(keyType(tea.KeyLeft))
	if a.active != a.find("sound") {
		t.Fatal("Left on Sound is the volume, not a way out")
	}
	if f := a.View(); !strings.Contains(f, "esc") || !strings.Contains(f, "dashboard") {
		t.Fatalf("the footer says where Esc goes:\n%s", f)
	}
}

func TestTopLineHasTheProgramAndLiveOnTheRight(t *testing.T) {
	v := sized("", 120, 30).View()
	first := strings.Split(v, "\n")[0]
	if !strings.HasPrefix(first, "Dashboard") {
		t.Errorf("the dashboard's top line starts with the page: %q", first)
	}
	if !strings.HasSuffix(strings.TrimRight(first, " "), "live  quarkos-control") {
		t.Errorf("the top line ends with the live status and the program: %q", first)
	}
	p := sized("backup", 120, 30).View()
	l := strings.Split(p, "\n")[0]
	if !strings.HasPrefix(l, "Dashboard › Backup") {
		t.Errorf("a page's top line is the way here: %q", l)
	}
}

func TestTopLineShowsWhatNeedsLookingAtInOtherSections(t *testing.T) {
	a := sized("backup", 140, 30)
	logs := a.secs[a.find("logs")].t.(*logTab)
	logs.Update(logLoadMsg{ps: []backend.Problem{{Key: "a", Level: 0, Source: "kernel", Count: 1, Message: "watchdog did not stop"}, {Key: "b", Level: 0, Source: "kernel", Count: 1, Message: "another fatal"}}})
	l := strings.Split(a.View(), "\n")[0]
	if !strings.Contains(l, "Logs 2 fatal") {
		t.Errorf("the strip names Logs:\n%s", l)
	}
	a.Update(gotoMsg{"logs"})
	l = strings.Split(a.View(), "\n")[0]
	if strings.Contains(l, "Logs 2 fatal") {
		t.Errorf("a page does not repeat its own count:\n%s", l)
	}
	// ! goes to the next section that has something to look at
	a.Update(gotoMsg{"backup"})
	a.Update(key('!'))
	if a.secs[a.active].name != "logs" {
		t.Errorf("! went to %s", a.secs[a.active].name)
	}
}

func TestPaletteListsEverySectionWithItsCount(t *testing.T) {
	a := sized("", 120, 40)
	a.secs[a.find("logs")].t.(*logTab).Update(logLoadMsg{ps: []backend.Problem{{Key: "a", Level: 0, Source: "kernel", Count: 1, Message: "x"}, {Key: "b", Level: 0, Source: "kernel", Count: 1, Message: "y"}}})
	a.Update(key(':'))
	v := a.View()
	for _, want := range []string{"go to", "CONNECT", "SECURITY", "SYSTEM", "Logs", "2 fatal", "Backup", "Trash"} {
		if !strings.Contains(v, want) {
			t.Errorf("the palette lacks %q:\n%s", want, v)
		}
	}
	for _, r := range "lo" {
		a.Update(key(r))
	}
	a.Update(keyType(tea.KeyEnter))
	if a.secs[a.active].name != "logs" {
		t.Errorf("': lo' + Enter went to %s", a.secs[a.active].name)
	}
}

func TestQuestionMarkListsTheKeysOfThePage(t *testing.T) {
	a := sized("backup", 120, 40)
	a.Update(key('?'))
	v := a.View()
	for _, want := range []string{"Keys: Backup", "This page", "Everywhere", "back up now", "up one level"} {
		if !strings.Contains(v, want) {
			t.Errorf("the key list lacks %q:\n%s", want, v)
		}
	}
	a.Update(key('x')) // any key closes it
	if a.help {
		t.Error("any key closes the list")
	}
}

func TestFooterEndsWithMoreInsteadOfBeingCut(t *testing.T) {
	a := sized("backup", 70, 20)
	f := strings.Split(a.View(), "\n")[19]
	if !strings.Contains(f, "? more") || !strings.Contains(f, "esc dashboard") {
		t.Errorf("a narrow footer drops the last keys and says '? more':\n%s", f)
	}
	if lipgloss.Width(f) > 70 {
		t.Errorf("the footer is %d cells wide", lipgloss.Width(f))
	}
}

func TestBackupFormIsOnlyThereWhileEditing(t *testing.T) {
	a := sized("backup", 120, 40)
	b := a.secs[a.find("backup")].t.(*bkTab)
	b.jobs = append(b.jobs, backend.DefaultJob())
	b.draft = b.jobs[0]
	v := a.View()
	if strings.Contains(v, "Edit: ") {
		t.Fatalf("the form is not on the page until you ask for it:\n%s", v)
	}
	a.Update(key('e'))
	if b.focus != bpEdit || !strings.Contains(a.View(), "Edit: ") {
		t.Fatal("e opens the form")
	}
	// the form takes every key: q is a character there, not quit
	if _, cmd := a.Update(key('q')); cmd != nil {
		if _, quit := cmd().(tea.QuitMsg); quit {
			t.Fatal("q must not quit while the form is open")
		}
	}
	a.Update(keyType(tea.KeyEsc))
	if b.focus != bpJobs || strings.Contains(a.View(), "Edit: ") {
		t.Fatal("Esc closes the form and the focus is on the list of jobs")
	}
	if a.active != a.find("backup") {
		t.Fatal("the first Esc closes the form, it does not leave the page")
	}
}

func TestNoBigHeaderAndNoLogo(t *testing.T) {
	for _, sz := range [][2]int{{108, 29}, {150, 42}, {220, 60}} {
		v := sized("", sz[0], sz[1]).View()
		first := strings.Split(v, "\n")[0]
		if !strings.HasPrefix(first, "Dashboard") || !strings.Contains(first, "live") || !strings.Contains(first, "quarkos-control") {
			t.Errorf("%dx%d: the first line is the page, the host, live and the program: %q", sz[0], sz[1], first)
		}
		if strings.Contains(v, "control\n") && strings.Contains(v, "●\n") {
			t.Errorf("%dx%d: the logo is back", sz[0], sz[1])
		}
		if strings.Count(v, "tab next tile") != 1 {
			t.Errorf("%dx%d: the key hints must appear once, in the footer", sz[0], sz[1])
		}
	}
}

// On a small window every tile is still visible: they turn compact (one line each) instead of being
// cut off.
func TestDashboardShowsEveryTileInASmallWindow(t *testing.T) {
	v := sized("", 108, 29).View()
	for _, name := range []string{"CPU", "Memory", "Disk", "Power", "Wi-Fi", "Traffic", "Firewall", "Updates", "Security", "SELinux", "Logs", "Backup", "Devices"} {
		if !strings.Contains(v, " "+name+" ") {
			t.Errorf("108x29: the %s tile is missing", name)
		}
	}
}

func TestDashboardColumnsFollowTheWidthAndTilesGrowWithTheHeight(t *testing.T) {
	d := newDashboard()
	for _, c := range []struct{ w, h, cols int }{{60, 40, 1}, {81, 27, 2}, {123, 40, 3}, {193, 58, 4}} {
		cols, _, _ := d.layout(c.w, c.h)
		if cols != c.cols {
			t.Errorf("width %d: %d columns, want %d", c.w, cols, c.cols)
		}
	}
	if _, th, compact := d.layout(123, 40); compact || th < 7 {
		t.Errorf("123x40 has room for full tiles: th=%d compact=%v", th, compact)
	}
	if _, th, compact := d.layout(81, 27); !compact || th != 3 {
		t.Errorf("81x27 needs compact tiles: th=%d compact=%v", th, compact)
	}
}

// The tiles share the whole width, whatever the remainder of the division by the number of columns:
// every line of the dashboard body is as wide as the window, so the last tile ends where the
// Devices strip does.
func TestDashboardTilesUseTheFullWidth(t *testing.T) {
	for _, w := range []int{81, 100, 123, 153, 154, 155, 193, 196} {
		for _, l := range strings.Split(sized("", w, 40).secs[0].t.View(w, 34), "\n") {
			if got := lipgloss.Width(l); got != w {
				t.Errorf("width %d: a line is %d cells wide: %q", w, got, l)
				break
			}
		}
	}
}

// Even smaller: the page scrolls and the focused tile stays in view.
func TestDashboardScrollsWhenEvenCompactTilesDoNotFit(t *testing.T) {
	a := sized("", 100, 14)
	v := a.View()
	if !strings.Contains(v, "arrow keys scroll") {
		t.Fatalf("a window that cannot show every tile says so:\n%s", v)
	}
	for i := 0; i < 11; i++ {
		a.Update(keyType(tea.KeyDown))
	}
	d := a.secs[0].t.(*dashboard)
	d.focus = len(dashTiles) - 1
	v = a.View()
	if !strings.Contains(v, " Backup ") {
		t.Fatalf("the focused (last) tile must be in view:\n%s", v)
	}
	for n, l := range strings.Split(v, "\n") {
		if w := lipgloss.Width(l); w > 100 {
			t.Errorf("line %d is %d cells wide", n, w)
		}
	}
	if lines := strings.Count(v, "\n") + 1; lines != 14 {
		t.Errorf("%d lines, want the window height 14", lines)
	}
}

func TestWifiActionsListShowsTheLettersAndRunsThem(t *testing.T) {
	a := sized("wifi", 120, 40)
	w := a.secs[a.find("wifi")].t.(*wifiTab)
	w.st.Present, w.st.Radio, w.st.Device = true, true, "wlan0"
	w.nets = append(w.nets, backend.Network{SSID: "jsh", InUse: true, Saved: true, Signal: 84})
	a.Update(key('m'))
	if a.menu == nil {
		t.Fatal("m opens the list of actions")
	}
	v := a.View()
	for _, want := range []string{"jsh", "Disconnect", "Forget this network", "Connect to a hidden network", "Scan again"} {
		if !strings.Contains(v, want) {
			t.Errorf("the list lacks %q:\n%s", want, v)
		}
	}
	// every key goes to the list until it closes: q must not quit
	if _, cmd := a.Update(key('q')); cmd != nil {
		if _, quit := cmd().(tea.QuitMsg); quit {
			t.Fatal("q quit while the list was open")
		}
	}
	a.Update(keyType(tea.KeyEsc))
	if a.menu != nil || a.active != a.find("wifi") {
		t.Fatal("the first Esc only closes the list")
	}
	// choosing the letter runs the action: f asks to forget
	a.Update(key('m'))
	a.Update(key('f'))
	if a.menu != nil || w.mode != wifiConfirmForget {
		t.Fatalf("f in the list is f on the page: menu=%v mode=%v", a.menu != nil, w.mode)
	}
}

func menuKeys(m *actionMenu) string {
	var ks []string
	for _, it := range m.items {
		ks = append(ks, it.key)
	}
	return strings.Join(ks, " ")
}

func TestEveryPageWithRowsHasAnActionsList(t *testing.T) {
	a := sized("", 130, 40)
	// Firewall: a rule of yours
	fw := a.secs[a.find("firewall")].t.(*fwTab)
	fw.rules = []backend.Rule{{ID: "ssh", Name: "ssh", Port: "22", Proto: "tcp", From: "local"}}
	if k := menuKeys(fw.Actions()); !strings.Contains(k, "e space d") {
		t.Errorf("firewall rule: %s", k)
	}
	// Backup: a job, then a snapshot
	bk := a.secs[a.find("backup")].t.(*bkTab)
	bk.jobs = []backend.BackupJob{backend.DefaultJob()}
	bk.draft = bk.jobs[0]
	if k := menuKeys(bk.Actions()); !strings.HasPrefix(k, "R e space c") || !strings.Contains(k, " d") {
		t.Errorf("backup job: %s", k)
	}
	bk.focus = bpSnaps
	bk.snaps = []backend.Snapshot{{ID: "a1b2c3d4"}}
	if k := menuKeys(bk.Actions()); k != "enter R d" {
		t.Errorf("backup snapshot: %s", k)
	}
	// Trash, Security, Traffic, Updates, Hardware
	for name, want := range map[string]string{"security": "c s a r", "traffic": "1 2 3 4", "updates": "c u R B", "hardware": "r", "trash": "a"} {
		m := a.secs[a.find(name)].t.(actioner).Actions()
		if m == nil || !strings.HasPrefix(menuKeys(m), want) {
			t.Errorf("%s: %v", name, m)
		}
	}
	hw := a.secs[a.find("hardware")].t.(*hwTab)
	hw.focus = hpFirmware
	if k := menuKeys(hw.Actions()); !strings.HasPrefix(k, "u c") {
		t.Errorf("hardware firmware: %s", k)
	}
}

func TestPagesThatUseMKeepIt(t *testing.T) {
	// Sound: m is mute, so it is not intercepted
	a := sized("sound", 120, 30)
	a.Update(key('m'))
	if a.menu != nil {
		t.Fatal("m on Sound is mute, not a list")
	}
	// Displays: its list opens with Enter, because m is the resolution
	a = sized("displays", 130, 40)
	s := twoScreens()
	a.secs[a.find("displays")].t = s
	a.Update(key('m'))
	if a.menu != nil || s.mode != scrModePick {
		t.Fatalf("m on Displays is the resolution list: menu=%v mode=%v", a.menu != nil, s.mode)
	}
	s.mode = scrList
	a.Update(keyType(tea.KeyEnter))
	if a.menu == nil {
		t.Fatal("Enter opens the actions of the screen")
	}
	if k := menuKeys(a.menu); !strings.Contains(k, "e m s l t + -") {
		t.Errorf("displays list: %s", k)
	}
	// choosing m in the list is the resolution too
	a.Update(key('m'))
	if a.menu != nil || s.mode != scrModePick {
		t.Fatalf("m in the Displays list: menu=%v mode=%v", a.menu != nil, s.mode)
	}
}

func TestDashboardDevicesStripShowsHardware(t *testing.T) {
	a := sized("", 130, 40)
	hw := a.secs[a.find("hardware")].t.(*hwTab)
	hw.fw = []backend.FwDevice{{Name: "ThinkPad BIOS", Newer: "2.0"}}
	d := a.secs[0].t.(*dashboard)
	if txt, warn := d.hardware(); !warn || !strings.Contains(txt, "firmware update") {
		t.Fatalf("%q %v", txt, warn)
	}
	if h := d.hardwareText(); !strings.Contains(h, "firmware update") {
		t.Fatalf("%q", h)
	}
}
