package ui

import (
	"strings"
	"testing"

	tea "github.com/charmbracelet/bubbletea"

	"quarkos/control/internal/backend"
)

func vpnClients() []backend.VPNClient {
	return []backend.VPNClient{
		{Name: "netbird", Title: "NetBird", State: "connected", Detail: "active (netbird.service)", Version: "0.85.2", Update: "0.86.0",
			Checked: "signed index", Up: true, Login: "netbird up", Bar: true},
		{Name: "tailscale", Title: "Tailscale", State: "disconnected", Detail: "stopped", Version: "1.106.6", Auto: true, Up: true,
			Login: "tailscale up", Bar: true},
		{Name: "twingate", Title: "Twingate", State: "attention", Detail: "not logged in", Version: "2026.351.7407", Up: true,
			Login: "twingate setup", Bar: true},
	}
}

func vpnWith(cs []backend.VPNClient) *vpnTab {
	v := newVPN()
	v.Update(vpnLoadMsg{clients: cs})
	return v
}

func TestVPNViewShowsClientsStatesLegendAndDetails(t *testing.T) {
	v := vpnWith(vpnClients())
	out := v.View(154, 30)
	for _, want := range []string{"Clients", "3 installed", "NetBird", "Tailscale", "Twingate", "connected", "not connected", "needs a login",
		"0.85.2", "✓ connected  · off  ! needs a login  ✗ not running", "active (netbird.service)", "update available: 0.86.0",
		"signed index", "updates off", "netbird up", "quarkos recipes disconnect netbird"} {
		if !strings.Contains(out, want) {
			t.Errorf("the VPN section does not show %q:\n%s", want, out)
		}
	}
	v.Update(key('j'))
	if out := v.View(154, 30); !strings.Contains(out, "updates on") || !strings.Contains(out, "tailscale up") {
		t.Errorf("the details follow the selected client:\n%s", out)
	}
}

func TestVPNViewWithoutClientsSaysHowToInstallOne(t *testing.T) {
	out := vpnWith(nil).View(120, 30)
	for _, want := range []string{"No VPN client is installed", "quarkos recipes install netbird", "twingate", "tailscale"} {
		if !strings.Contains(out, want) {
			t.Errorf("the empty VPN section does not show %q:\n%s", want, out)
		}
	}
	if !strings.Contains(newVPN().View(120, 30), "reading") {
		t.Error("before the first answer the section says it is reading")
	}
}

func TestVPNNarrowWindowShowsTheListAndTheDetailsOnTab(t *testing.T) {
	a := sized("vpn", 70, 30)
	v := a.secs[a.find("vpn")].t.(*vpnTab)
	v.Update(vpnLoadMsg{clients: vpnClients()})
	if out := a.View(); !strings.Contains(out, "Clients") || strings.Contains(out, "update available") {
		t.Errorf("below 90 columns only the list shows:\n%s", out)
	}
	a.Update(keyType(tea.KeyTab))
	if out := a.View(); !strings.Contains(out, "update available") || strings.Contains(out, "Clients") {
		t.Errorf("tab shows the details of the selected client:\n%s", out)
	}
}

func TestVPNEnterConnectsOrDisconnectsByState(t *testing.T) {
	for _, tc := range []struct {
		pos  int
		want string
	}{
		{0, "quarkos recipes disconnect netbird"},
		{1, "quarkos recipes connect tailscale"},
		{2, "quarkos recipes connect twingate"},
	} {
		v := vpnWith(vpnClients())
		v.cur.pos = tc.pos
		v.key("enter")
		if !v.flow.open || v.flow.owner != "vpn" || len(v.flow.steps) != 1 || strings.TrimSpace(v.flow.steps[0].Body) != tc.want {
			t.Errorf("enter on client %d: want the popup for %q, got %+v", tc.pos, tc.want, v.flow)
		}
		if !v.Capturing() {
			t.Error("the popup has every key until it closes")
		}
		v.key("esc")
		if v.flow.open {
			t.Error("esc closes the popup")
		}
	}
}

func TestVPNEnterOnAClientThatCannotBeTurnedOn(t *testing.T) {
	cs := vpnClients()
	cs[1].State = "stopped"
	v := vpnWith(cs)
	v.cur.pos = 1
	if _, cmd := v.key("enter"); v.flow.open || cmd == nil {
		t.Error("a stopped service is explained, not connected")
	}
}

func TestVPNUpdateAndAutoUpdateAskForTheAdministrator(t *testing.T) {
	v := vpnWith(vpnClients())
	v.key("u")
	if !v.flow.open || strings.TrimSpace(v.flow.steps[0].Body) != "quarkos recipes update netbird" {
		t.Errorf("u updates the selected client: %+v", v.flow)
	}
	v.key("esc")
	v.key("a")
	if !v.flow.open || strings.TrimSpace(v.flow.steps[0].Body) != "quarkos recipes auto netbird on" {
		t.Errorf("a turns automatic updates on: %+v", v.flow)
	}
	v.key("esc")
	v.cur.pos = 1 // updates are on for Tailscale
	v.key("a")
	if !v.flow.open || strings.TrimSpace(v.flow.steps[0].Body) != "quarkos recipes auto tailscale off" {
		t.Errorf("a turns them off again: %+v", v.flow)
	}
}

func TestVPNLoginRunsInTheTerminalAndRefreshKeepsTheSelection(t *testing.T) {
	v := vpnWith(vpnClients())
	v.cur.pos = 2
	if _, cmd := v.key("l"); cmd == nil || v.flow.open {
		t.Error("l runs the login command in the terminal")
	}
	cs := vpnClients()
	cs[2].State = "connected"
	v.Update(vpnLoadMsg{clients: cs})
	if c, _ := v.selected(); c.Name != "twingate" || c.State != "connected" {
		t.Errorf("the selection stays on the same client after a refresh: %+v", c)
	}
	cs[2].Login = ""
	v.Update(vpnLoadMsg{clients: cs})
	if _, cmd := v.key("l"); cmd == nil {
		t.Error("a client without a login command says so")
	}
}

func TestVPNAdminResultIsOnlyForThisSection(t *testing.T) {
	v := vpnWith(vpnClients())
	v.key("enter")
	v.Update(adminDoneMsg{owner: "power"})
	if !v.flow.open {
		t.Error("the answer of another section does not close the popup")
	}
	v.Update(adminDoneMsg{owner: "vpn"})
	if v.flow.open {
		t.Error("its own answer closes the popup")
	}
}

func TestVPNActionsListHasTheKeys(t *testing.T) {
	v := vpnWith(vpnClients())
	m := v.Actions()
	for _, k := range []string{"enter", "l", "u", "a", "r"} {
		if !m.has(k) {
			t.Errorf("the actions list lacks %q", k)
		}
	}
	if m.items[0].label != "Turn off" {
		t.Errorf("a connected client is turned off: %q", m.items[0].label)
	}
	if vpnWith(nil).Actions() != nil {
		t.Error("nothing to choose from without a client")
	}
}

func TestVPNIsOpenedByNameAndListedAfterNetwork(t *testing.T) {
	a := New("vpn")
	if a.secs[a.active].name != "vpn" || a.secs[a.find("network")+1].name != "vpn" {
		t.Errorf("the VPN section comes after Network: %s", a.secs[a.active].name)
	}
	if a.find("netbird") != a.active {
		t.Error("the names of the clients are aliases")
	}
}

func TestDashboardVPNTileShowsTheClientsAndOpensTheSection(t *testing.T) {
	a := sized("", 154, 41)
	d := a.secs[0].t.(*dashboard)
	if strings.Contains(a.View(), " VPN ") {
		t.Error("without a VPN client the tile is not drawn")
	}
	a.Update(dashVPNMsg{vpnClients()})
	v := a.View()
	for _, want := range []string{" VPN ", "1 of 3", "NetBird", "connected", "off", "needs a login"} {
		if !strings.Contains(v, want) {
			t.Errorf("the VPN tile does not show %q:\n%s", want, v)
		}
	}
	d.selectSection("vpn")
	if d.tiles()[d.focus].title != "VPN" {
		t.Fatalf("the focus is on %q", d.tiles()[d.focus].title)
	}
	_, cmd := a.Update(keyType(tea.KeyEnter))
	if g, ok := cmd().(gotoMsg); !ok || g.name != "vpn" {
		t.Fatalf("enter on the VPN tile opens the VPN section, got %#v", cmd())
	}
	a.Update(dashVPNMsg{})
	if strings.Contains(a.View(), " VPN ") || d.tiles()[min(d.focus, len(d.tiles())-1)].title == "VPN" {
		t.Error("the tile goes away when the last client is removed")
	}
}

func TestVPNOpenLockMarksTheClientThatTakesEveryName(t *testing.T) {
	cs := vpnClients()
	cs[0].Lookups = backend.LookupsOwn
	out := vpnWith(cs).View(154, 30)
	if !strings.Contains(out, "only NetBird's own names") || strings.Count(out, glyphLockOpen) != 1 {
		t.Errorf("only the legend has the lock while each client keeps to its own names:\n%s", out)
	}
	cs[0].Lookups = backend.LookupsAll
	for _, w := range []int{90, 154} {
		out := vpnWith(cs).View(w, 30)
		for _, want := range []string{"takes every name", "every name, not", "encrypted", "DNS", "turn off"} {
			if !strings.Contains(out, want) {
				t.Errorf("width %d does not show %q:\n%s", w, want, out)
			}
		}
		if strings.Count(out, glyphLockOpen) != 2 {
			t.Errorf("width %d: want the lock on the client's row and in the legend:\n%s", w, out)
		}
	}
}

func TestDashboardVPNTileHasTheOpenLock(t *testing.T) {
	a := sized("", 154, 41)
	cs := vpnClients()
	a.Update(dashVPNMsg{cs})
	if strings.Contains(a.View(), glyphLockOpen) {
		t.Error("no lock while no client takes every name")
	}
	cs[0].Lookups = backend.LookupsAll
	a.Update(dashVPNMsg{cs})
	if v := a.View(); !strings.Contains(v, glyphLockOpen) {
		t.Errorf("the VPN tile does not mark the client:\n%s", v)
	}
}
