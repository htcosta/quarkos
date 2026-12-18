package ui

import (
	"fmt"
	"strings"
	"time"

	tea "github.com/charmbracelet/bubbletea"
	"github.com/charmbracelet/lipgloss"

	"quarkos/control/internal/backend"
)

type (
	hwPartsMsg struct{ parts []backend.Part }
	hwFwMsg    struct {
		fw  []backend.FwDevice
		err error
	}
	hwUSBMsg struct {
		usb []backend.USBDevice
		err error
	}
	hwTickMsg struct{ gen int }
)

const (
	hpParts = iota
	hpFirmware
	hpUSB
)

type hwTab struct {
	parts    []backend.Part
	fw       []backend.FwDevice
	fwErr    string
	fwBusy   bool
	haveFw   bool
	usb      []backend.USBDevice
	usbErr   string
	focus    int
	pc, fc   listCursor
	uc       listCursor
	flow     adminFlow
	gen      int
	focused  bool
	loadedAt time.Time
}

func newHardware() *hwTab { return &hwTab{} }

func (t *hwTab) Title() string     { return "Hardware" }
func (t *hwTab) SelfPaneled() bool { return true }
func (t *hwTab) Panels() int       { return 3 }
func (t *hwTab) PanelIndex() int   { return t.focus }

// Crumb names the panel that has the focus.
func (t *hwTab) Crumb() string {
	return [...]string{"Hardware", "Firmware", "USB devices"}[min(max(t.focus, 0), 2)]
}
func (t *hwTab) Capturing() bool { return t.flow.open }
func (t *hwTab) Init() tea.Cmd   { return nil }

func (t *hwTab) updates() int {
	n := 0
	for _, f := range t.fw {
		if f.Newer != "" {
			n++
		}
	}
	return n
}

func (t *hwTab) blocked() int {
	n := 0
	for _, d := range t.usb {
		if d.State != "allow" {
			n++
		}
	}
	return n
}

// Summary is the short line the dashboard's Devices strip shows: what waits for you, or "ok".
func (t *hwTab) Summary() (string, bool) {
	switch {
	case t.updates() > 0:
		return fmt.Sprintf("%d firmware update(s)", t.updates()), true
	case t.blocked() > 0:
		return fmt.Sprintf("%d USB device(s) waiting", t.blocked()), true
	}
	return "ok", false
}

func (t *hwTab) Badge() (string, lipgloss.Style) {
	switch {
	case t.updates() > 0:
		return fmt.Sprintf("fw %d", t.updates()), styWarn
	case t.blocked() > 0:
		return fmt.Sprintf("usb %d", t.blocked()), styWarn
	}
	return "", styMuted
}

func (t *hwTab) loadAll() tea.Cmd {
	t.fwBusy = true
	return tea.Batch(
		func() tea.Msg { return hwPartsMsg{backend.ReadParts()} },
		func() tea.Msg { fw, err := backend.ReadFirmware(); return hwFwMsg{fw, err} },
		t.loadUSB(),
	)
}

func (t *hwTab) loadUSB() tea.Cmd {
	return func() tea.Msg { u, err := backend.ReadUSB(); return hwUSBMsg{u, err} }
}

func (t *hwTab) tick() tea.Cmd {
	gen := t.gen
	return tea.Tick(10*time.Second, func(time.Time) tea.Msg { return hwTickMsg{gen} })
}

func (t *hwTab) Update(msg tea.Msg) (tab, tea.Cmd) {
	switch m := msg.(type) {
	case focusMsg:
		t.focused, t.gen = true, m.gen
		if !t.haveFw && !t.fwBusy {
			return t, tea.Batch(t.loadAll(), t.tick())
		}
		return t, tea.Batch(t.loadUSB(), t.tick())
	case blurMsg:
		t.focused = false
	case hwTickMsg:
		if t.focused && m.gen == t.gen {
			return t, tea.Batch(t.loadUSB(), t.tick())
		}
	case hwPartsMsg:
		t.parts = m.parts
	case hwFwMsg:
		t.fwBusy, t.haveFw = false, true
		if m.err != nil {
			t.fwErr = m.err.Error()
			return t, nil
		}
		t.fwErr, t.fw = "", m.fw
		t.fc.clamp(len(t.fw), 6)
	case hwUSBMsg:
		if m.err != nil {
			t.usbErr = m.err.Error()
			return t, nil
		}
		t.usbErr, t.usb = "", m.usb
		t.uc.clamp(len(t.usb), 6)
	case adminDoneMsg:
		if m.owner != "hardware" {
			return t, nil
		}
		t.flow.close()
		cmds := []tea.Cmd{t.loadAll()}
		if m.err != nil {
			cmds = append(cmds, fail(fmt.Errorf("it did not finish: %v", m.err)))
		} else {
			cmds = append(cmds, status("Done."))
		}
		return t, tea.Batch(cmds...)
	case tea.KeyMsg:
		return t.key(m.String())
	}
	return t, nil
}

func (t *hwTab) key(k string) (tab, tea.Cmd) {
	if t.flow.open {
		return t, t.flow.key(k)
	}
	switch k {
	case "tab":
		t.focus = (t.focus + 1) % 3
		return t, nil
	case "shift+tab":
		t.focus = (t.focus + 2) % 3
		return t, nil
	case "r":
		return t, t.loadAll()
	}
	switch t.focus {
	case hpParts:
		switch {
		case isUp(k):
			t.pc.move(-1, len(t.parts), 8)
		case isDown(k):
			t.pc.move(1, len(t.parts), 8)
		}
	case hpFirmware:
		switch {
		case isUp(k):
			t.fc.move(-1, len(t.fw), 6)
		case isDown(k):
			t.fc.move(1, len(t.fw), 6)
		case k == "c":
			t.flow.ask("hardware", []backend.AdminStep{{Title: "Download the vendors' list of firmware updates (signed, from LVFS)", Body: "fwupdmgr refresh\n", Script: "fwupdmgr refresh --force\n"}})
		case k == "u" || k == "enter":
			if t.updates() == 0 {
				return t, status("No firmware update is waiting.")
			}
			t.flow.ask("hardware", []backend.AdminStep{{Title: "Install the firmware updates (the machine must stay plugged in; most finish at the next restart)", Body: "fwupdmgr update\n", Script: "fwupdmgr update\n"}})
		}
	case hpUSB:
		switch {
		case isUp(k):
			t.uc.move(-1, len(t.usb), 6)
		case isDown(k):
			t.uc.move(1, len(t.usb), 6)
		case k == "a" || k == "o":
			if t.uc.pos >= len(t.usb) {
				return t, nil
			}
			d := t.usb[t.uc.pos]
			if d.State == "allow" {
				return t, status(d.Name + " is already allowed.")
			}
			cmd, title := fmt.Sprintf("usbguard allow-device %d -p", d.Num), "Allow "+d.Name+" now and every time it is plugged in"
			if k == "o" {
				cmd, title = fmt.Sprintf("usbguard allow-device %d", d.Num), "Allow "+d.Name+" this time only"
			}
			t.flow.ask("hardware", []backend.AdminStep{{Title: title, Body: cmd + "\n", Script: cmd + "\n"}})
		}
	}
	return t, nil
}

func (t *hwTab) Help() string {
	if t.flow.open {
		return "enter ask for the password  ·  esc cancel"
	}
	switch t.focus {
	case hpFirmware:
		return "↑↓ select  ·  u install updates  ·  m more  ·  c refresh the vendors' list  ·  r refresh  ·  tab next panel"
	case hpUSB:
		return "↑↓ select  ·  a allow always  ·  o allow once  ·  m more  ·  r refresh  ·  tab next panel"
	}
	return "↑↓ scroll  ·  r refresh  ·  tab next panel"
}

func (t *hwTab) partsPanel(w, h int) string {
	var rows []string
	s, e := t.pc.window(len(t.parts), max(h-2, 1))
	for i := s; i < e; i++ {
		p := t.parts[i]
		rows = append(rows, fit(styMuted.Render(pad(p.Kind, 14))+p.Detail, w-4))
	}
	if len(rows) == 0 {
		rows = []string{styMuted.Render("reading...")}
	}
	return panel("Hardware", fmt.Sprint(len(t.parts)), strings.Join(rows, "\n"), w, h, t.focus == hpParts)
}

func (t *hwTab) fwPanel(w, h int) string {
	var rows []string
	switch {
	case t.fwBusy && !t.haveFw:
		rows = []string{styMuted.Render("asking fwupd... (a few seconds)")}
	case t.fwErr != "":
		rows = []string{styMuted.Render("fwupd is not answering: " + clip(t.fwErr, w-30)), styMuted.Render("(the service starts when asked; try r)")}
	case len(t.fw) == 0:
		rows = []string{styMuted.Render("No device with updatable firmware was found.")}
	default:
		rows = append(rows, styMuted.Render("   "+pad("device", 26)+pad("installed", 12)+"available"))
		s, e := t.fc.window(len(t.fw), max(h-2-1-4, 1))
		for i := s; i < e; i++ {
			f := t.fw[i]
			sel := i == t.fc.pos && t.focus == hpFirmware
			name := pad(f.Name, 26)
			if sel {
				name = styBold.Render(name)
			}
			avail := styGood.Render("up to date")
			if f.Newer != "" {
				avail = styWarn.Bold(true).Render(f.Newer)
				if f.Reboot {
					avail += styMuted.Render("  restart")
				}
			}
			rows = append(rows, marker(sel)+name+pad(f.Version, 12)+avail)
		}
		if t.fc.pos < len(t.fw) && t.fw[t.fc.pos].Summary != "" {
			rows = append(rows, "", styMuted.Render(clip(t.fw[t.fc.pos].Summary, w-6)))
		}
	}
	note := styMuted.Render("fwupd, vendor-signed")
	if n := t.updates(); n > 0 {
		note = styWarn.Render(fmt.Sprintf("%d update(s) waiting", n))
	}
	return panel("Firmware", note, strings.Join(rows, "\n"), w, h, t.focus == hpFirmware)
}

func (t *hwTab) usbPanel(w, h int) string {
	var rows []string
	if t.usbErr != "" {
		rows = []string{styMuted.Render("USBGuard did not answer: " + clip(t.usbErr, w-30))}
	} else {
		rows = append(rows, styMuted.Render("   "+pad("policy", 10)+pad("port", 8)+pad("id", 11)+"device"))
		s, e := t.uc.window(len(t.usb), max(h-2-1, 1))
		for i := s; i < e; i++ {
			d := t.usb[i]
			sel := i == t.uc.pos && t.focus == hpUSB
			st := styGood.Render(pad("allowed", 10))
			if d.State != "allow" {
				st = styWarn.Render(pad("BLOCKED", 10))
			}
			name := d.Name
			if sel {
				name = styBold.Render(name)
			}
			rows = append(rows, marker(sel)+st+pad(d.Port, 8)+pad(d.ID, 11)+name)
		}
	}
	return panel("USB devices", fmt.Sprintf("%d, %d waiting for you", len(t.usb), t.blocked()), strings.Join(rows, "\n"), w, h, t.focus == hpUSB)
}

func (t *hwTab) View(w, h int) string {
	if t.flow.open {
		return t.flow.view(w, h)
	}
	top := h * 55 / 100
	if h < 20 {
		top = h / 2
	}
	var up string
	if w >= 110 {
		lw := (w - 1) * 46 / 100
		up = joinH(1, t.partsPanel(lw, top), t.fwPanel(w-lw-1, top))
	} else if t.focus == hpFirmware {
		up = t.fwPanel(w, top)
	} else {
		up = t.partsPanel(w, top)
	}
	return up + "\n" + t.usbPanel(w, h-top)
}
