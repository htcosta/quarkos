package backend

import (
	"encoding/json"
	"fmt"
	"sort"
)

// VPNClient is one installed VPN client (NetBird, Twingate, Tailscale), as `quarkos recipes status
// --json` reports it. The client is installed and driven by quarkos recipes, so what the bar, the
// command line and quarkos-control show cannot disagree.
type VPNClient struct {
	Name        string `json:"name"`
	Title       string `json:"title"`
	Short       string `json:"short"`
	State       string `json:"state"`  // connected, connecting, attention, disconnected, stopped
	Detail      string `json:"detail"` // the service in words
	Version     string `json:"version"`
	Auto        bool   `json:"auto"`   // the daily timer updates it by itself
	Update      string `json:"update"` // a newer version, empty when there is none
	UpdateError string `json:"update_error"`
	Bar         bool   `json:"bar"` // true for the VPN clients
	Checked     string `json:"checked"`
	Level       string `json:"level"`
	Up          bool   `json:"up"`    // the recipe has a command to turn it on
	Login       string `json:"login"` // the command that logs in
	// Lookups is which names a connected client is asked for: LookupsAll, LookupsOwn, or empty
	Lookups string `json:"lookups"`
}

// The values of Lookups. With LookupsAll the client answers every name, so the encrypted DNS of the
// system is not used.
const (
	LookupsAll = "all"
	LookupsOwn = "own"
)

// Label is the name to show: the recipe's title, or its name.
func (c VPNClient) Label() string {
	if c.Title != "" {
		return c.Title
	}
	return c.Name
}

// StateWords says the state the way the bar does.
func (c VPNClient) StateWords() string {
	switch c.State {
	case "connected":
		return "connected"
	case "connecting":
		return "connecting"
	case "attention":
		return "needs a login"
	case "disconnected":
		return "not connected"
	case "stopped":
		return "service not running"
	}
	if c.Detail != "" {
		return c.Detail
	}
	return c.State
}

// ParseVPNClients keeps the VPN clients of the JSON list `quarkos recipes status --json` prints
// (the other installed recipes are not VPN clients), in name order.
func ParseVPNClients(out string) ([]VPNClient, error) {
	var rows []VPNClient
	if err := json.Unmarshal([]byte(out), &rows); err != nil {
		return nil, fmt.Errorf("quarkos recipes status: %v", err)
	}
	var vpn []VPNClient
	for _, r := range rows {
		if r.Bar {
			vpn = append(vpn, r)
		}
	}
	sort.SliceStable(vpn, func(i, j int) bool { return vpn[i].Name < vpn[j].Name })
	return vpn, nil
}

// VPNClients lists the installed VPN clients and what each one is doing. A client that is not
// installed is not in the list.
func VPNClients() ([]VPNClient, error) {
	out, err := run("quarkos", "recipes", "status", "--json")
	if err != nil {
		return nil, err
	}
	return ParseVPNClients(out)
}

// VPNConnectStep turns a client on or off (it needs root: the program is the one its recipe names).
func VPNConnectStep(c VPNClient, on bool) AdminStep {
	verb, title := "disconnect", "Turn off "+c.Label()
	if on {
		verb, title = "connect", "Turn on "+c.Label()
	}
	return vpnStep(title, verb, c.Name)
}

// VPNUpdateStep installs the newest release of one client, checked as the recipe says.
func VPNUpdateStep(c VPNClient) AdminStep {
	return vpnStep("Update "+c.Label(), "update", c.Name)
}

// VPNAutoStep lets the daily timer update a client by itself, or stops it.
func VPNAutoStep(c VPNClient, on bool) AdminStep {
	word, title := "off", "Stop updating "+c.Label()+" by itself"
	if on {
		word, title = "on", "Update "+c.Label()+" by itself every day"
	}
	return vpnStep(title, "auto", c.Name, word)
}

func vpnStep(title string, args ...string) AdminStep {
	cmd, script := "quarkos recipes", "quarkos recipes"
	for _, a := range args {
		cmd += " " + a
		script += " " + shq(a)
	}
	return AdminStep{Title: title, Body: cmd + "\n", Script: script + "\n"}
}
