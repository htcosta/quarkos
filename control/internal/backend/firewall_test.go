package backend

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestRuleRendersAndParsesBack(t *testing.T) {
	r := Rule{ID: "10-ssh", Name: "SSH from home", Proto: "tcp", Port: "22", From: "192.168.5.0/24"}
	if err := r.Validate(); err != nil {
		t.Fatal(err)
	}
	got := r.Render()
	if !strings.Contains(got, "ip saddr 192.168.5.0/24 tcp dport 22 counter accept comment \"SSH from home\"\n") {
		t.Fatalf("%s", got)
	}
	back, ok := ParseRule("10-ssh", got)
	if !ok || back != r {
		t.Fatalf("%+v %v", back, ok)
	}
	r.Paused = true
	pg := r.Render()
	if strings.Contains(strings.ReplaceAll(pg, "# paused: ", ""), "\ntcp") == false && !strings.Contains(pg, "# paused: ip saddr") {
		t.Fatalf("%s", pg)
	}
	for _, l := range strings.Split(strings.TrimSpace(pg), "\n") {
		if !strings.HasPrefix(l, "#") {
			t.Fatalf("a paused rule must have no live line: %q", l)
		}
	}
	if p, ok := ParseRule("10-ssh", pg); !ok || !p.Paused {
		t.Fatal("paused survives a round trip")
	}
	if _, ok := ParseRule("x", "tcp dport 80 accept\n"); ok {
		t.Fatal("a file that is not ours is not ours")
	}
}

func TestRuleSources(t *testing.T) {
	l := Rule{Name: "Dev", Proto: "both", Port: "3000", From: "local"}.Lines()
	if len(l) != 4 || !strings.Contains(l[0], "ip saddr { 10.0.0.0/8") || !strings.HasPrefix(l[1], "ip6 saddr { fe80::/10") || !strings.HasPrefix(l[2], "ip saddr") || !strings.Contains(l[2], "udp dport 3000") {
		t.Fatalf("%v", l)
	}
	if a := (Rule{Name: "Web", Proto: "tcp", Port: "8000-8100", From: "any"}).Lines(); len(a) != 1 || a[0] != `tcp dport 8000-8100 counter accept comment "Web"` {
		t.Fatalf("%v", a)
	}
}

func TestRuleValidation(t *testing.T) {
	ok := Rule{Name: "x", Proto: "tcp", Port: "22", From: "any"}
	for name, mut := range map[string]func(*Rule){
		"empty name":      func(r *Rule) { r.Name = "" },
		"quote in name":   func(r *Rule) { r.Name = `a" accept; drop` },
		"newline in name": func(r *Rule) { r.Name = "a\nb" },
		"bad proto":       func(r *Rule) { r.Proto = "icmp" },
		"port zero":       func(r *Rule) { r.Port = "0" },
		"port too big":    func(r *Rule) { r.Port = "70000" },
		"range reversed":  func(r *Rule) { r.Port = "90-80" },
		"port words":      func(r *Rule) { r.Port = "ssh" },
		"ipv6 source":     func(r *Rule) { r.From = "fe80::1" },
		"garbage source":  func(r *Rule) { r.From = "everyone" },
	} {
		r := ok
		mut(&r)
		if r.Validate() == nil {
			t.Errorf("%s should be refused", name)
		}
	}
	for _, from := range []string{"any", "local", "192.168.5.7", "10.0.0.0/8"} {
		r := ok
		r.From = from
		if err := r.Validate(); err != nil {
			t.Errorf("%s: %v", from, err)
		}
	}
}

func TestRulesOnDisk(t *testing.T) {
	dir := t.TempDir()
	old := RulesDir
	RulesDir = dir
	defer func() { RulesDir = old }()
	a := Rule{ID: "10-ssh", Name: "SSH", Proto: "tcp", Port: "22", From: "any"}
	b := Rule{ID: NewRuleID([]Rule{a}, "Dev Server!"), Name: "Dev Server!", Proto: "tcp", Port: "3000", From: "local"}
	if b.ID != "20-dev-server" {
		t.Fatalf("%s", b.ID)
	}
	os.WriteFile(filepath.Join(dir, "10-ssh.nft"), []byte(a.Render()), 0o644)
	os.WriteFile(filepath.Join(dir, "50-mine.nft"), []byte("tcp dport 9 accept\n"), 0o644)
	os.WriteFile(filepath.Join(dir, "10-ssh.nft.bak"), []byte("x"), 0o644)
	rs, foreign := ListRules()
	if len(rs) != 1 || rs[0].ID != "10-ssh" || len(foreign) != 1 || foreign[0] != "50-mine.nft" {
		t.Fatalf("%+v %v", rs, foreign)
	}
}

func TestFirewallScriptsCheckBeforeLoading(t *testing.T) {
	r := Rule{ID: "10-ssh", Name: "SSH", Proto: "tcp", Port: "22", From: "any"}
	s := SaveRuleStep(r, false).Script
	i1, i2, i3 := strings.Index(s, "mv '/etc/nftables/user.d/10-ssh.nft.new' '/etc/nftables/user.d/10-ssh.nft'"), strings.Index(s, "nft -c -f"), strings.Index(s, "systemctl reload nftables.service")
	if !(i1 >= 0 && i1 < i2 && i2 < i3) || !strings.Contains(s, "umask 022") || !strings.Contains(s, "rm -f '/etc/nftables/user.d/10-ssh.nft'") {
		t.Fatalf("write, check, undo on failure, then reload:\n%s", s)
	}
	rm := RemoveRuleStep(r).Script
	if !strings.Contains(rm, "mv '/etc/nftables/user.d/10-ssh.nft.removed' '/etc/nftables/user.d/10-ssh.nft'") || strings.Index(rm, "nft -c") > strings.Index(rm, "systemctl reload") {
		t.Fatalf("%s", rm)
	}
}

func TestBaseRulesInWords(t *testing.T) {
	pol, rs := ParseBase(`table inet quarkos {
	chain input {
		type filter hook input priority filter; policy drop;
		ct state invalid drop
		ct state { established, related } accept
		iifname "lo" accept
		udp sport 67 udp dport 68 accept
		# comment
		include "/etc/nftables/user.d/*.nft"
		tcp dport 1234 accept
	}
}`)
	if pol != "drop" || len(rs) != 5 || rs[1].Name != "Replies to your own traffic" || rs[3].Name != "DHCP replies" || rs[4].Name != "tcp dport 1234 accept" || rs[4].Port != "?" {
		t.Fatalf("%s %+v", pol, rs)
	}
	real, err := os.ReadFile("../../../system_files/etc/nftables/quarkos.nft")
	if err == nil {
		_, all := ParseBase(string(real))
		for _, b := range all {
			if b.Port == "?" {
				t.Errorf("a base rule of the image has no description: %s", b.Raw)
			}
		}
		if len(all) < 8 {
			t.Errorf("%d base rules", len(all))
		}
	}
}

func TestListeners(t *testing.T) {
	ls := ParseListeners(`tcp LISTEN 0 128 0.0.0.0:22 0.0.0.0:*
tcp LISTEN 0 128 [::]:22 [::]:*
tcp LISTEN 0 4096 127.0.0.1:631 0.0.0.0:*
udp UNCONN 0 0 127.0.0.53%lo:53 0.0.0.0:*
udp UNCONN 0 0 0.0.0.0:5353 0.0.0.0:*
udp UNCONN 0 0 192.168.5.41%wlan0:68 0.0.0.0:*
`)
	if len(ls) != 3 || ls[0].Port != 22 || ls[1].Port != 68 || ls[2].Port != 5353 {
		t.Fatalf("%+v", ls)
	}
	r := Rule{Proto: "tcp", Port: "20-30", From: "any"}
	if !r.Covers(ls[0]) || r.Covers(ls[2]) {
		t.Fatal("covers")
	}
	r.Paused = true
	if r.Covers(ls[0]) {
		t.Fatal("a paused rule lets nothing in")
	}
}
