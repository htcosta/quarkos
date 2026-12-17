package backend

import (
	"sort"
	"strconv"
	"strings"
	"time"
)

// What the Wi-Fi section shows beyond the list of networks: the connection in use (address,
// gateway, DNS, channel, speed) and the saved profiles with their auto-connect setting and
// priority.

// ActiveWifi is the network the adapter is connected to.
type ActiveWifi struct {
	SSID       string `json:"ssid"`
	Connection string `json:"connection"` // NetworkManager profile name
	Device     string `json:"device"`
	IP         string `json:"ip"` // with prefix length
	Gateway    string `json:"gateway"`
	DNS        string `json:"dns"`
	Security   string `json:"security"`
	Signal     int    `json:"signal"`
	Channel    int    `json:"channel"`
	FreqMHz    int    `json:"freq_mhz"`
	RateMbit   int    `json:"rate_mbit"`
}

// Band is "5 GHz", "2.4 GHz" or "6 GHz".
func (a ActiveWifi) Band() string {
	switch {
	case a.FreqMHz >= 5925:
		return "6 GHz"
	case a.FreqMHz >= 4900:
		return "5 GHz"
	case a.FreqMHz > 0:
		return "2.4 GHz"
	}
	return ""
}

func leadingInt(s string) int {
	f := strings.Fields(s)
	if len(f) == 0 {
		return 0
	}
	n, _ := strconv.Atoi(f[0])
	return n
}

// ParseWifiActive reads `nmcli -t -f IN-USE,CHAN,FREQ,RATE,SIGNAL,SECURITY,SSID dev wifi list` and
// returns the row in use.
func ParseWifiActive(out string) (ActiveWifi, bool) {
	for _, line := range strings.Split(out, "\n") {
		f := splitTerse(line)
		if len(f) < 7 || f[0] != "*" {
			continue
		}
		sec := strings.TrimSpace(f[5])
		if sec == "--" {
			sec = ""
		}
		return ActiveWifi{Channel: leadingInt(f[1]), FreqMHz: leadingInt(f[2]), RateMbit: leadingInt(f[3]), Signal: leadingInt(f[4]), Security: sec, SSID: f[6]}, true
	}
	return ActiveWifi{}, false
}

// ParseDeviceShow reads `nmcli -t -f GENERAL.CONNECTION,IP4.ADDRESS,IP4.GATEWAY,IP4.DNS device show
// DEV` (first address and first DNS).
func ParseDeviceShow(out string) (conn, ip, gw, dns string) {
	for _, line := range strings.Split(out, "\n") {
		k, v, ok := strings.Cut(line, ":")
		if !ok {
			continue
		}
		v = strings.ReplaceAll(v, `\:`, ":")
		switch {
		case k == "GENERAL.CONNECTION":
			conn = v
		case strings.HasPrefix(k, "IP4.ADDRESS") && ip == "":
			ip = v
		case k == "IP4.GATEWAY":
			gw = v
		case strings.HasPrefix(k, "IP4.DNS") && dns == "":
			dns = v
		}
	}
	return
}

func ReadActiveWifi(dev string) (ActiveWifi, bool) {
	out, err := run("nmcli", "-t", "-f", "IN-USE,CHAN,FREQ,RATE,SIGNAL,SECURITY,SSID", "dev", "wifi", "list", "--rescan", "no")
	if err != nil {
		return ActiveWifi{}, false
	}
	a, ok := ParseWifiActive(out)
	if !ok {
		return a, false
	}
	a.Device = dev
	if out, err := run("nmcli", "-t", "-f", "GENERAL.CONNECTION,IP4.ADDRESS,IP4.GATEWAY,IP4.DNS", "device", "show", dev); err == nil {
		a.Connection, a.IP, a.Gateway, a.DNS = ParseDeviceShow(out)
	}
	return a, true
}

// SavedWifi is one saved Wi-Fi profile.
type SavedWifi struct {
	Name     string    `json:"name"`
	Auto     bool      `json:"auto"`
	Priority int       `json:"priority"`
	LastUsed time.Time `json:"last_used"` // zero when never
}

// ParseSavedDetails reads `nmcli -t -f NAME,TYPE,AUTOCONNECT,AUTOCONNECT-PRIORITY,TIMESTAMP
// connection show`: the Wi-Fi profiles, those used most recently first.
func ParseSavedDetails(out string) []SavedWifi {
	var s []SavedWifi
	for _, line := range strings.Split(out, "\n") {
		f := splitTerse(line)
		if len(f) < 5 || f[1] != "802-11-wireless" {
			continue
		}
		p, _ := strconv.Atoi(f[3])
		ts, _ := strconv.ParseInt(f[4], 10, 64)
		w := SavedWifi{Name: f[0], Auto: f[2] == "yes", Priority: p}
		if ts > 0 {
			w.LastUsed = time.Unix(ts, 0)
		}
		s = append(s, w)
	}
	sort.SliceStable(s, func(i, j int) bool { return s[i].LastUsed.After(s[j].LastUsed) })
	return s
}

func ListSavedWifi() []SavedWifi {
	out, err := run("nmcli", "-t", "-f", "NAME,TYPE,AUTOCONNECT,AUTOCONNECT-PRIORITY,TIMESTAMP", "connection", "show")
	if err != nil {
		return nil
	}
	return ParseSavedDetails(out)
}

func SetWifiAuto(name string, on bool) error {
	v := "no"
	if on {
		v = "yes"
	}
	_, err := run("nmcli", "connection", "modify", "id", name, "connection.autoconnect", v)
	return err
}

func SetWifiPriority(name string, p int) error {
	_, err := run("nmcli", "connection", "modify", "id", name, "connection.autoconnect-priority", strconv.Itoa(p))
	return err
}

// Ago says how long ago t was, in a few words.
func Ago(t time.Time, now time.Time) string {
	if t.IsZero() {
		return "never"
	}
	d := now.Sub(t)
	switch {
	case d < 2*time.Minute:
		return "now"
	case d < 2*time.Hour:
		return strconv.Itoa(int(d.Minutes())) + " min ago"
	case d < 48*time.Hour:
		return strconv.Itoa(int(d.Hours())) + " h ago"
	}
	return strconv.Itoa(int(d.Hours()/24)) + " d ago"
}
