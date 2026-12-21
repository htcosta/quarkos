package backend

import (
	"errors"
	"fmt"
	"net/netip"
	"os"
	"path/filepath"
	"regexp"
	"strings"
)

// The Network section: the connections NetworkManager has (cable and Wi-Fi), how each gets its
// address, and the three system-wide things next to them: DNS, time servers and the host name.
// Connection changes need no administrator (NetworkManager lets the person at the keyboard change
// them); the others write system files through run0 (see AdminStep).

// Conn is one NetworkManager connection profile of a kind the section edits.
type Conn struct {
	Name   string `json:"name"`
	Type   string `json:"type"` // 802-3-ethernet or 802-11-wireless
	Device string `json:"device"`
	Active bool   `json:"active"`
}

func (c Conn) Kind() string {
	if c.Type == "802-11-wireless" {
		return "Wi-Fi"
	}
	return "cable"
}

// ParseConns reads `nmcli -t -f NAME,TYPE,DEVICE,ACTIVE connection show`.
func ParseConns(out string) []Conn {
	var cs []Conn
	for _, l := range strings.Split(out, "\n") {
		f := splitTerse(l)
		if len(f) < 4 || (f[1] != "802-3-ethernet" && f[1] != "802-11-wireless") {
			continue
		}
		cs = append(cs, Conn{Name: f[0], Type: f[1], Device: f[2], Active: f[3] == "yes"})
	}
	return cs
}

func ListConns() ([]Conn, error) {
	out, err := run("nmcli", "-t", "-f", "NAME,TYPE,DEVICE,ACTIVE", "connection", "show")
	if err != nil {
		return nil, err
	}
	return ParseConns(out), nil
}

// IPConfig is what the section lets you set on a connection.
type IPConfig struct {
	Auto    bool   `json:"auto"`    // IPv4 from DHCP
	Address string `json:"address"` // 192.168.5.50/24, used when not Auto
	Gateway string `json:"gateway"`
	IPv6Off bool   `json:"ipv6_off"`
}

// ParseIPConfig reads `nmcli -t -f ipv4.method,ipv4.addresses,ipv4.gateway,ipv6.method connection
// show id NAME`.
func ParseIPConfig(out string) IPConfig {
	c := IPConfig{Auto: true}
	for _, l := range strings.Split(out, "\n") {
		k, v, ok := strings.Cut(l, ":")
		if !ok {
			continue
		}
		v = strings.TrimSpace(strings.ReplaceAll(v, `\:`, ":"))
		switch k {
		case "ipv4.method":
			c.Auto = v != "manual"
		case "ipv4.addresses":
			c.Address, _, _ = strings.Cut(v, ",")
		case "ipv4.gateway":
			if v != "--" {
				c.Gateway = v
			}
		case "ipv6.method":
			c.IPv6Off = v == "disabled" || v == "ignore"
		}
	}
	if c.Address == "--" {
		c.Address = ""
	}
	return c
}

func ReadIPConfig(name string) (IPConfig, error) {
	out, err := run("nmcli", "-t", "-f", "ipv4.method,ipv4.addresses,ipv4.gateway,ipv6.method", "connection", "show", "id", name)
	if err != nil {
		return IPConfig{}, err
	}
	return ParseIPConfig(out), nil
}

// Validate says what is wrong with the settings, in words, or returns nil.
func (c IPConfig) Validate() error {
	if c.Auto {
		return nil
	}
	p, err := netip.ParsePrefix(strings.TrimSpace(c.Address))
	if err != nil || !p.Addr().Is4() {
		return errors.New("the address must be an IPv4 address with its prefix length, like 192.168.5.50/24")
	}
	if p.Bits() < 8 || p.Bits() > 30 {
		return errors.New("the prefix length must be between 8 and 30")
	}
	if c.Gateway != "" {
		g, err := netip.ParseAddr(strings.TrimSpace(c.Gateway))
		if err != nil || !g.Is4() {
			return errors.New("the gateway must be an IPv4 address like 192.168.5.1")
		}
		if !p.Masked().Contains(g) {
			return fmt.Errorf("the gateway %s is not in the network %s: it could not be reached", g, p.Masked())
		}
		if g == p.Addr() {
			return errors.New("the gateway cannot be the address of this computer")
		}
	}
	return nil
}

// ApplyIPConfig changes the connection and, when up is true (it is the one in use), brings it up
// again with the new settings. A connection that is not in use is only changed: bringing it up
// would switch the computer to another network.
func ApplyIPConfig(name string, c IPConfig, up bool) error {
	if err := c.Validate(); err != nil {
		return err
	}
	args := []string{"connection", "modify", "id", name}
	if c.Auto {
		args = append(args, "ipv4.method", "auto", "ipv4.addresses", "", "ipv4.gateway", "")
	} else {
		args = append(args, "ipv4.method", "manual", "ipv4.addresses", strings.TrimSpace(c.Address), "ipv4.gateway", strings.TrimSpace(c.Gateway))
	}
	if c.IPv6Off {
		args = append(args, "ipv6.method", "disabled")
	} else {
		args = append(args, "ipv6.method", "auto")
	}
	if _, err := run("nmcli", args...); err != nil {
		return err
	}
	if !up {
		return nil
	}
	_, err := run("nmcli", "--wait", "20", "connection", "up", "id", name)
	return err
}

// DNS

const (
	DNSModeFile    = "/etc/systemd/resolved.conf.d/90-quarkos-mode.conf"
	DNSServersFile = "/etc/systemd/resolved.conf.d/91-quarkos-servers.conf"
)

// DNSPresets are the choices of the installer's DNS page, under the same names. "" is the image's
// own (Cloudflare's family servers, then Quad9).
var DNSPresets = []struct{ Key, Label string }{
	{"", "Cloudflare, then Quad9 (the default)"}, {"cloudflare", "Cloudflare"}, {"quad9", "Quad9"},
}

var dnsServers = map[string][]string{
	"cloudflare": {"1.1.1.1#cloudflare-dns.com", "1.0.0.1#cloudflare-dns.com", "2606:4700:4700::1111#cloudflare-dns.com", "2606:4700:4700::1001#cloudflare-dns.com"},
	"quad9":      {"9.9.9.9#dns.quad9.net", "149.112.112.112#dns.quad9.net", "2620:fe::fe#dns.quad9.net", "2620:fe::9#dns.quad9.net"},
}

// DNS is the resolver setup: the mode quarkos system dns knows (strict, opportunistic, off) and
// which servers.
type DNS struct {
	Mode    string   `json:"mode"`
	Preset  string   `json:"preset"`  // "", cloudflare, quad9, custom
	Servers []string `json:"servers"` // the servers in use, with their certificate names
}

// ParseDNS works out the setup from the contents of the two drop-in files ("" when a file does not
// exist) and the image's default servers.
func ParseDNS(mode, servers string) DNS {
	d := DNS{Mode: "strict"}
	switch {
	case strings.Contains(mode, "DNSOverTLS=opportunistic"):
		d.Mode = "opportunistic"
	case strings.Contains(mode, "DNSOverTLS=no"):
		d.Mode = "off"
	}
	d.Servers = []string{"1.1.1.3#family.cloudflare-dns.com", "1.0.0.3#family.cloudflare-dns.com", "2606:4700:4700::1113#family.cloudflare-dns.com", "2606:4700:4700::1003#family.cloudflare-dns.com", "9.9.9.9#dns.quad9.net", "149.112.112.112#dns.quad9.net", "2620:fe::fe#dns.quad9.net", "2620:fe::9#dns.quad9.net"}
	if servers == "" {
		return d
	}
	for _, l := range strings.Split(servers, "\n") {
		if v, ok := strings.CutPrefix(strings.TrimSpace(l), "DNS="); ok && strings.TrimSpace(v) != "" {
			d.Servers, d.Preset = strings.Fields(v), "custom"
		}
	}
	for k, list := range dnsServers {
		if strings.Join(list, " ") == strings.Join(d.Servers, " ") {
			d.Preset = k
		}
	}
	return d
}

func ReadDNS() DNS {
	m, _ := os.ReadFile(DNSModeFile)
	s, _ := os.ReadFile(DNSServersFile)
	return ParseDNS(string(m), string(s))
}

// DNSSteps are the administrator steps that turn the current setup into the wanted one; empty when
// nothing differs.
func DNSSteps(cur, want DNS) []AdminStep {
	var steps []AdminStep
	if want.Preset != cur.Preset {
		if list, ok := dnsServers[want.Preset]; ok {
			body := "# written by quarkos-control; the image's own servers are in /usr/lib/systemd/resolved.conf.d/20-quarkos-dot.conf\n[Resolve]\nDNS=\nDNS=" + strings.Join(list, " ") + "\n"
			steps = append(steps, WriteFileStep("DNS servers: "+want.Preset, DNSServersFile, body, "chmod 644 "+shq(DNSServersFile)+"\nsystemctl restart systemd-resolved.service"))
		} else if want.Preset == "" {
			steps = append(steps, AdminStep{Title: "DNS servers: back to the image's own", File: DNSServersFile, Body: "(the file is removed)\n",
				Script: "rm -f " + shq(DNSServersFile) + "\nsystemctl restart systemd-resolved.service\n"})
		}
	}
	if want.Mode != cur.Mode {
		steps = append(steps, AdminStep{Title: "DNS mode: " + want.Mode, File: DNSModeFile, Body: "quarkos system dns " + want.Mode + "\n", Script: "quarkos system dns " + want.Mode + "\n"})
	}
	return steps
}

// time

const ChronyConf = "/etc/chrony.conf"

// TimeServers are the server lines of chrony.conf.
type TimeServers struct {
	Servers []string `json:"servers"`
	NTS     bool     `json:"nts"`
}

var serverLine = regexp.MustCompile(`^\s*server\s+(\S+)(.*)$`)

func ParseTimeServers(conf string) TimeServers {
	var t TimeServers
	for _, l := range strings.Split(conf, "\n") {
		if g := serverLine.FindStringSubmatch(l); g != nil {
			t.Servers = append(t.Servers, g[1])
			if strings.Contains(g[2], "nts") {
				t.NTS = true
			}
		}
	}
	return t
}

// DefaultTimeServers are the image's three NTS servers.
var DefaultTimeServers = TimeServers{Servers: []string{"time.cloudflare.com", "ptbtime1.ptb.de", "nts.time.nl"}, NTS: true}

// ChronyWithServers replaces the server lines of conf (the first takes the place of all, the others
// are dropped). With one server minsources is lowered to 1, as chrony would never trust a single
// source otherwise.
func ChronyWithServers(conf string, servers []string, nts bool) string {
	if len(servers) == 0 {
		return conf
	}
	opt := " iburst"
	if nts {
		opt += " nts"
	}
	var out []string
	placed := false
	for _, l := range strings.Split(conf, "\n") {
		switch {
		case serverLine.MatchString(l):
			if !placed {
				for _, s := range servers {
					out = append(out, "server "+s+opt)
				}
				placed = true
			}
		case strings.HasPrefix(strings.TrimSpace(l), "minsources"):
			if len(servers) == 1 {
				out = append(out, "minsources 1")
			} else {
				out = append(out, "minsources 2")
			}
		default:
			out = append(out, l)
		}
	}
	if !placed {
		for _, s := range servers {
			out = append([]string{"server " + s + opt}, out...)
		}
	}
	return strings.Join(out, "\n")
}

var hostLabel = regexp.MustCompile(`^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?$`)

// ValidServer accepts a host name or an IP address.
func ValidServer(s string) bool {
	if _, err := netip.ParseAddr(s); err == nil {
		return true
	}
	if len(s) == 0 || len(s) > 253 {
		return false
	}
	for _, l := range strings.Split(s, ".") {
		if !hostLabel.MatchString(l) {
			return false
		}
	}
	return true
}

// ValidHostname is an RFC 1123 label.
func ValidHostname(s string) bool { return hostLabel.MatchString(s) }

// ZoneRoot is overridable for tests.
var ZoneRoot = "/usr/share/zoneinfo"

// ValidZone says whether the time zone exists (Europe/Amsterdam).
func ValidZone(z string) bool {
	if z == "" || strings.Contains(z, "..") || strings.HasPrefix(z, "/") {
		return false
	}
	st, err := os.Stat(filepath.Join(ZoneRoot, z))
	return err == nil && !st.IsDir()
}

// Clock is what timedatectl says.
type Clock struct {
	Zone   string `json:"zone"`
	Synced bool   `json:"synced"`
	NTP    bool   `json:"ntp"`
}

func ParseClock(out string) Clock {
	var c Clock
	for _, l := range strings.Split(out, "\n") {
		k, v, _ := strings.Cut(l, "=")
		switch k {
		case "Timezone":
			c.Zone = v
		case "NTPSynchronized":
			c.Synced = v == "yes"
		case "NTP":
			c.NTP = v == "yes"
		}
	}
	return c
}

func ReadClock() Clock {
	out, _ := run("timedatectl", "show", "-p", "Timezone", "-p", "NTPSynchronized", "-p", "NTP")
	return ParseClock(out)
}

func ReadTimeServers() TimeServers {
	b, err := os.ReadFile(ChronyConf)
	if err != nil {
		return DefaultTimeServers
	}
	return ParseTimeServers(string(b))
}

// TimeSteps rewrite the server lines and restart chronyd; and set the time zone when it changed.
func TimeSteps(curConf string, servers []string, nts bool, curZone, zone string) []AdminStep {
	var steps []AdminStep
	if servers != nil {
		now := ParseTimeServers(curConf)
		if strings.Join(now.Servers, " ") != strings.Join(servers, " ") || now.NTS != nts {
			body := ChronyWithServers(curConf, servers, nts)
			steps = append(steps, WriteFileStep("Time servers", ChronyConf, body, "systemctl restart chronyd.service"))
		}
	}
	if zone != "" && zone != curZone {
		steps = append(steps, AdminStep{Title: "Time zone: " + zone, Body: "timedatectl set-timezone " + zone + "\n", Script: "timedatectl set-timezone " + shq(zone) + "\n"})
	}
	return steps
}

// host name

func ReadHostname() string { return readTrim(filepath.Join(ProcRoot, "sys/kernel/hostname")) }

func HostnameStep(name string) AdminStep {
	return AdminStep{Title: "Host name: " + name, Body: "hostnamectl hostname " + name + "\n", Script: "hostnamectl hostname " + shq(name) + "\n"}
}
