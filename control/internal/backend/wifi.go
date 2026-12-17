package backend

import (
	"errors"
	"sort"
	"strconv"
	"strings"
)

// Network is one Wi-Fi network as the list shows it.
type Network struct {
	InUse    bool   `json:"in_use"`
	SSID     string `json:"ssid"`
	BSSID    string `json:"bssid"`
	Signal   int    `json:"signal"`
	Security string `json:"security"` // "", "WPA2", "WPA2 WPA3", "802.1X", ...
	Saved    bool   `json:"saved"`    // NetworkManager has a connection profile for it (so it needs no password)
}

func (n Network) Open() bool       { return n.Security == "" }
func (n Network) Enterprise() bool { return strings.Contains(n.Security, "802.1X") }

// WifiStatus is the radio and the adapter.
type WifiStatus struct {
	Present bool   `json:"present"`
	Radio   bool   `json:"radio"`
	Device  string `json:"device"`
	State   string `json:"state"` // connected, disconnected, unavailable, ...
}

// splitTerse splits one line of `nmcli -t` output on unescaped colons and removes the backslash
// escapes.
func splitTerse(line string) []string {
	var fields []string
	var cur strings.Builder
	for i := 0; i < len(line); i++ {
		c := line[i]
		switch {
		case c == '\\' && i+1 < len(line):
			i++
			cur.WriteByte(line[i])
		case c == ':':
			fields = append(fields, cur.String())
			cur.Reset()
		default:
			cur.WriteByte(c)
		}
	}
	return append(fields, cur.String())
}

// ParseWifiList parses `nmcli -t -f IN-USE,SSID,SIGNAL,SECURITY,BSSID dev wifi list`. Hidden
// networks (empty SSID) are dropped, and an SSID broadcast by several access points appears once,
// as its strongest one (or the one in use).
func ParseWifiList(out string, saved map[string]bool) []Network {
	best := map[string]Network{}
	for _, line := range strings.Split(out, "\n") {
		if strings.TrimSpace(line) == "" {
			continue
		}
		f := splitTerse(line)
		if len(f) < 5 || f[1] == "" {
			continue
		}
		sig, _ := strconv.Atoi(f[2])
		sec := strings.TrimSpace(f[3])
		if sec == "--" {
			sec = ""
		}
		n := Network{InUse: f[0] == "*", SSID: f[1], Signal: sig, Security: sec, BSSID: f[4], Saved: saved[f[1]]}
		if old, ok := best[n.SSID]; ok && !n.InUse && (old.InUse || old.Signal >= n.Signal) {
			continue
		}
		best[n.SSID] = n
	}
	nets := make([]Network, 0, len(best))
	for _, n := range best {
		nets = append(nets, n)
	}
	sort.Slice(nets, func(i, j int) bool {
		a, b := nets[i], nets[j]
		if a.InUse != b.InUse {
			return a.InUse
		}
		if a.Saved != b.Saved {
			return a.Saved
		}
		if a.Signal != b.Signal {
			return a.Signal > b.Signal
		}
		return a.SSID < b.SSID
	})
	return nets
}

// ParseSavedWifi returns the names of NetworkManager's Wi-Fi connection profiles from
// `nmcli -t -f NAME,TYPE connection show`. A profile's name is the SSID unless someone renamed it.
func ParseSavedWifi(out string) map[string]bool {
	saved := map[string]bool{}
	for _, line := range strings.Split(out, "\n") {
		f := splitTerse(line)
		if len(f) >= 2 && f[1] == "802-11-wireless" {
			saved[f[0]] = true
		}
	}
	return saved
}

func WifiStatusNow() WifiStatus {
	st := WifiStatus{}
	if out, err := run("nmcli", "-t", "-f", "DEVICE,TYPE,STATE", "device"); err == nil {
		for _, line := range strings.Split(out, "\n") {
			f := splitTerse(line)
			if len(f) >= 3 && f[1] == "wifi" {
				st.Present, st.Device, st.State = true, f[0], f[2]
				break
			}
		}
	}
	if out, err := run("nmcli", "-t", "radio", "wifi"); err == nil {
		st.Radio = strings.TrimSpace(out) == "enabled"
	}
	return st
}

// ScanWifi lists the networks in range. rescan asks the adapter to scan again first (a few
// seconds); without it NetworkManager's last scan is returned at once.
func ScanWifi(rescan bool) ([]Network, error) {
	savedOut, _ := run("nmcli", "-t", "-f", "NAME,TYPE", "connection", "show")
	flag := "no"
	if rescan {
		flag = "yes"
	}
	out, err := run("nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY,BSSID", "dev", "wifi", "list", "--rescan", flag)
	if err != nil {
		return nil, err
	}
	return ParseWifiList(out, ParseSavedWifi(savedOut)), nil
}

// ConnectWifi joins a network. A saved one is brought up with its stored secrets; a new one is
// created with the given password (empty for an open network) and NetworkManager keeps the profile,
// so next time it needs nothing.
func ConnectWifi(n Network, password string, hidden bool) error {
	if n.Enterprise() {
		return errors.New("802.1X (enterprise) networks need a profile made with nmcli or nmtui")
	}
	if n.Saved {
		_, err := run("nmcli", "--wait", "30", "connection", "up", "id", n.SSID)
		return err
	}
	args := []string{"--wait", "30", "device", "wifi", "connect", n.SSID}
	if password != "" {
		args = append(args, "password", password)
	}
	if hidden {
		args = append(args, "hidden", "yes")
	}
	_, err := run("nmcli", args...)
	return err
}

func DisconnectWifi(device string) error {
	if device == "" {
		return errors.New("no Wi-Fi adapter")
	}
	_, err := run("nmcli", "device", "disconnect", device)
	return err
}

// ForgetWifi deletes the saved profile.
func ForgetWifi(ssid string) error {
	_, err := run("nmcli", "connection", "delete", "id", ssid)
	return err
}

func SetWifiRadio(on bool) error {
	state := "off"
	if on {
		state = "on"
	}
	_, err := run("nmcli", "radio", "wifi", state)
	return err
}

// Bars renders a signal percentage as four bars, padded to a fixed width.
func Bars(signal int) string {
	n := 0
	switch {
	case signal >= 75:
		n = 4
	case signal >= 55:
		n = 3
	case signal >= 35:
		n = 2
	case signal > 0:
		n = 1
	}
	return string([]rune("▂▄▆█")[:n]) + strings.Repeat(" ", 4-n)
}
