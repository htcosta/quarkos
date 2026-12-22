package backend

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestConnsAndIPConfig(t *testing.T) {
	cs := ParseConns("Home:802-11-wireless:wlan0:yes\nWired:802-3-ethernet::no\nlo:loopback:lo:yes\nvpn1:vpn::no\nbr:bridge:br0:yes\n")
	if len(cs) != 2 || cs[0].Kind() != "Wi-Fi" || !cs[0].Active || cs[1].Kind() != "cable" || cs[1].Active {
		t.Fatalf("%+v", cs)
	}
	c := ParseIPConfig("ipv4.method:manual\nipv4.addresses:192.168.5.50/24\nipv4.gateway:192.168.5.1\nipv6.method:disabled\n")
	if c.Auto || c.Address != "192.168.5.50/24" || c.Gateway != "192.168.5.1" || !c.IPv6Off {
		t.Fatalf("%+v", c)
	}
	d := ParseIPConfig("ipv4.method:auto\nipv4.addresses:--\nipv4.gateway:--\nipv6.method:auto\n")
	if !d.Auto || d.Address != "" || d.Gateway != "" || d.IPv6Off {
		t.Fatalf("%+v", d)
	}
}

func TestIPConfigValidation(t *testing.T) {
	ok := IPConfig{Address: "192.168.5.50/24", Gateway: "192.168.5.1"}
	if err := ok.Validate(); err != nil {
		t.Fatal(err)
	}
	if err := (IPConfig{Auto: true, Address: "garbage"}).Validate(); err != nil {
		t.Fatal("automatic ignores the fields")
	}
	for name, c := range map[string]IPConfig{
		"no prefix":        {Address: "192.168.5.50", Gateway: "192.168.5.1"},
		"ipv6 address":     {Address: "fe80::1/64"},
		"prefix too large": {Address: "192.168.5.50/31"},
		"gateway outside":  {Address: "192.168.5.50/24", Gateway: "10.0.0.1"},
		"gateway is self":  {Address: "192.168.5.50/24", Gateway: "192.168.5.50"},
		"gateway garbage":  {Address: "192.168.5.50/24", Gateway: "router"},
	} {
		if c.Validate() == nil {
			t.Errorf("%s should be refused", name)
		}
	}
	if (IPConfig{Address: "192.168.5.50/24"}).Validate() != nil {
		t.Error("a gateway is optional (an isolated network has none)")
	}
}

func TestDNSDetectionAndSteps(t *testing.T) {
	def := ParseDNS("", "")
	if def.Mode != "strict" || def.Preset != "" || len(def.Servers) != 8 || def.Servers[0] != "1.1.1.3#family.cloudflare-dns.com" {
		t.Fatalf("%+v", def)
	}
	qd := ParseDNS("[Resolve]\nDNSOverTLS=opportunistic\n", "[Resolve]\nDNS=\nDNS="+strings.Join(dnsServers["quad9"], " ")+"\n")
	if qd.Mode != "opportunistic" || qd.Preset != "quad9" {
		t.Fatalf("%+v", qd)
	}
	if ParseDNS("[Resolve]\nDNS=\nDNSOverTLS=no\n", "").Mode != "off" {
		t.Fatal("off")
	}
	if c := ParseDNS("", "[Resolve]\nDNS=\nDNS=10.0.0.53#dns.corp\n"); c.Preset != "custom" {
		t.Fatalf("%+v", c)
	}
	if len(DNSSteps(def, def)) != 0 {
		t.Fatal("nothing changed, nothing to do")
	}
	want := def
	want.Preset, want.Mode = "cloudflare", "off"
	st := DNSSteps(def, want)
	if len(st) != 2 || st[0].File != DNSServersFile || !strings.Contains(st[0].Body, "1.1.1.1#cloudflare-dns.com") || st[1].Script != "quarkos system dns off\n" {
		t.Fatalf("%+v", st)
	}
	back := DNSSteps(want, def)
	if !strings.Contains(back[0].Script, "rm -f") {
		t.Fatalf("going back to the default removes the drop-in: %+v", back)
	}
}

const sampleChrony = "# time\nserver time.cloudflare.com iburst nts\nserver ptbtime1.ptb.de iburst nts\nserver nts.time.nl iburst nts\nminsources 2\nrtcsync\n"

func TestTimeServers(t *testing.T) {
	ts := ParseTimeServers(sampleChrony)
	if len(ts.Servers) != 3 || !ts.NTS || ts.Servers[1] != "ptbtime1.ptb.de" {
		t.Fatalf("%+v", ts)
	}
	got := ChronyWithServers(sampleChrony, []string{"ntp.example.org"}, false)
	if strings.Count(got, "server ") != 1 || !strings.Contains(got, "server ntp.example.org iburst\n") || !strings.Contains(got, "minsources 1") || !strings.Contains(got, "rtcsync") || strings.Contains(got, "nts") {
		t.Fatalf("%s", got)
	}
	back := ChronyWithServers(got, DefaultTimeServers.Servers, true)
	if ParseTimeServers(back).NTS != true || len(ParseTimeServers(back).Servers) != 3 || !strings.Contains(back, "minsources 2") {
		t.Fatalf("%s", back)
	}
	if len(TimeSteps(sampleChrony, DefaultTimeServers.Servers, true, "Europe/Amsterdam", "Europe/Amsterdam")) != 0 {
		t.Fatal("same servers, same zone: nothing to do")
	}
	st := TimeSteps(sampleChrony, []string{"a.example"}, true, "UTC", "Europe/Berlin")
	if len(st) != 2 || st[0].File != ChronyConf || !strings.Contains(st[0].Script, "systemctl restart chronyd.service") || !strings.Contains(st[1].Script, "timedatectl set-timezone 'Europe/Berlin'") {
		t.Fatalf("%+v", st)
	}
}

func TestValidators(t *testing.T) {
	for _, s := range []string{"time.cloudflare.com", "10.0.0.1", "a", "nts.netnod.se"} {
		if !ValidServer(s) {
			t.Errorf("%q should be valid", s)
		}
	}
	for _, s := range []string{"", "a b", "-x.com", "a..b", "x;rm", "under_score.com"} {
		if ValidServer(s) {
			t.Errorf("%q should be refused", s)
		}
	}
	if !ValidHostname("quarkos") || !ValidHostname("my-laptop2") || ValidHostname("my_laptop") || ValidHostname("-x") || ValidHostname("a.b") || ValidHostname(strings.Repeat("a", 64)) {
		t.Error("host name rules")
	}
	dir := t.TempDir()
	os.MkdirAll(filepath.Join(dir, "Europe"), 0o755)
	os.WriteFile(filepath.Join(dir, "Europe/Amsterdam"), []byte("x"), 0o644)
	old := ZoneRoot
	ZoneRoot = dir
	defer func() { ZoneRoot = old }()
	if !ValidZone("Europe/Amsterdam") || ValidZone("Europe") || ValidZone("../etc/passwd") || ValidZone("/etc/passwd") || ValidZone("Mars/Base") {
		t.Error("zone rules")
	}
	c := ParseClock("Timezone=Europe/Amsterdam\nNTPSynchronized=yes\nNTP=yes\n")
	if c.Zone != "Europe/Amsterdam" || !c.Synced || !c.NTP {
		t.Fatalf("%+v", c)
	}
}
