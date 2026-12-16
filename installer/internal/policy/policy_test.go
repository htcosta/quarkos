package policy

import (
	"os"
	"path/filepath"
	"testing"
)

func TestUsername(t *testing.T) {
	for _, ok := range []string{"ha", "h_costa", "user-1", "_x"} {
		if err := Username(ok); err != nil {
			t.Errorf("%q should pass: %v", ok, err)
		}
	}
	for _, bad := range []string{"", "Root", "root", "1abc", "a b", "has.dot", "systemd-foo", "wheel", "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "ünï"} {
		if Username(bad) == nil {
			t.Errorf("%q should fail", bad)
		}
	}
}

func TestHostname(t *testing.T) {
	for _, ok := range []string{"quarkos", "x1", "my-laptop", "a"} {
		if err := Hostname(ok); err != nil {
			t.Errorf("%q should pass: %v", ok, err)
		}
	}
	for _, bad := range []string{"", "-a", "a-", "A", "a_b", "a.b", "has space"} {
		if Hostname(bad) == nil {
			t.Errorf("%q should fail", bad)
		}
	}
}

func TestPassword(t *testing.T) {
	if Password("short", "") == nil {
		t.Error("short must fail")
	}
	if err := Password("correct horse battery", "ha"); err != nil {
		t.Error(err)
	}
	if Password("my-haroldpassword-1", "harold") == nil {
		t.Error("containing the user name must fail")
	}
	if Password("dlorahmypassword-1", "harold") == nil {
		t.Error("containing the reversed user name must fail")
	}
	if Password("              ", "") == nil {
		t.Error("blank must fail")
	}
	if err := Password("ééééééééééééééé", ""); err != nil {
		t.Errorf("14 runes of 2 bytes each are 14 characters: %v", err)
	}
}

func TestNetwork(t *testing.T) {
	if DNSServer("1.1.1.1#cloudflare-dns.com") != nil || DNSServer("2606:4700:4700::1111") != nil {
		t.Error("valid dns rejected")
	}
	for _, bad := range []string{"cloudflare-dns.com", "1.1.1.1#", "1.1.1.1#bad name", "999.1.1.1"} {
		if DNSServer(bad) == nil {
			t.Errorf("%q should fail", bad)
		}
	}
	if CIDR("192.168.1.20/24") != nil || CIDR("192.168.1.20") == nil {
		t.Error("cidr")
	}
	if Gateway("192.168.1.1", "192.168.1.20/24") != nil || Gateway("10.0.0.1", "192.168.1.20/24") == nil {
		t.Error("gateway must be inside the network")
	}
	if TimeServer("time.cloudflare.com") != nil || TimeServer("10.0.0.1") != nil || TimeServer("bad name") == nil {
		t.Error("time server")
	}
	if WifiPassphrase("1234567") == nil || WifiPassphrase("12345678") != nil {
		t.Error("wifi passphrase")
	}
}

func TestTimezone(t *testing.T) {
	d := t.TempDir()
	os.MkdirAll(filepath.Join(d, "Europe"), 0o755)
	os.WriteFile(filepath.Join(d, "Europe", "Amsterdam"), nil, 0o644)
	if Timezone(d, "Europe/Amsterdam") != nil {
		t.Error("valid zone")
	}
	for _, bad := range []string{"", "Europe", "../etc/passwd", "/etc/passwd", "Europe/Nowhere"} {
		if Timezone(d, bad) == nil {
			t.Errorf("%q should fail", bad)
		}
	}
}
