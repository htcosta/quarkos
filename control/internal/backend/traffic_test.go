package backend

import (
	"strconv"
	"strings"
	"testing"
	"time"
)

const ssSample = `udp UNCONN 0      0       127.0.0.53%lo:53            0.0.0.0:*     users:(("systemd-resolve",pid=1469197,fd=20))
udp UNCONN 0      0           0.0.0.0:5353          0.0.0.0:*     users:(("adb",pid=50145,fd=17))
tcp LISTEN 0      128       127.0.0.1:5037          0.0.0.0:*     users:(("adb",pid=50145,fd=11))
	 cubic cwnd:10
tcp LISTEN 0      128            [::]:22                [::]:*     users:(("sshd",pid=900,fd=3))
	 cubic cwnd:10
tcp ESTAB  0      0     10.237.191.61:46808   94.237.101.23:443 users:(("netbird",pid=654,fd=19))
	 cubic wscale:7,7 rto:224 rtt:20.497/12.238 mss:1448 cwnd:3 bytes_sent:965002 bytes_retrans:9114 bytes_acked:955889 bytes_received:1232126 segs_out:25749
tcp ESTAB  0      0     10.237.191.61:22        192.168.5.23:50122 users:(("sshd",pid=901,fd=4))
	 cubic bytes_sent:2000 bytes_received:5000
tcp ESTAB  0      0     10.237.191.61:42414    34.149.66.165:443
	 cubic bytes_sent:82636 bytes_acked:82637 bytes_received:5742
udp ESTAB  0      0         127.0.0.1:54792       127.0.0.1:38317 users:(("adb",pid=50145,fd=8))
`

func TestParseSSAndDirection(t *testing.T) {
	socks := ParseSS(ssSample)
	if len(socks) != 8 {
		t.Fatalf("%d sockets", len(socks))
	}
	nb := socks[4]
	if nb.Proc != "netbird" || nb.PID != 654 || nb.Remote != "94.237.101.23" || nb.RemotePort != 443 || nb.Sent != 965002 || nb.Recv != 1232126 || !nb.HasBytes || nb.Inbound {
		t.Fatalf("%+v", nb)
	}
	if !socks[5].Inbound || socks[5].Proc != "sshd" {
		t.Fatalf("a connection to a port we listen on is inbound: %+v", socks[5])
	}
	if socks[6].Proc != "" || socks[6].RemotePort != 443 {
		t.Fatalf("a socket of another user has no program name: %+v", socks[6])
	}
	if !socks[0].Listen || socks[0].Local != "127.0.0.53" || socks[0].LocalPort != 53 {
		t.Fatalf("%+v", socks[0])
	}
	l := ListeningSocks(socks)
	if len(l) != 4 || l[0].LocalPort != 22 {
		t.Fatalf("%+v", l)
	}
}

func TestTrackerSpeedsAndApps(t *testing.T) {
	var tr Tracker
	t0 := time.Unix(1000, 0)
	tr.Update(ParseSS(ssSample), t0)
	next := strings.Replace(ssSample, "bytes_sent:965002", "bytes_sent:967002", 1)
	next = strings.Replace(next, "bytes_received:1232126", "bytes_received:1242126", 1)
	fs := tr.Update(ParseSS(next), t0.Add(2*time.Second))
	var nb Flow
	for _, f := range fs {
		if f.Proc == "netbird" {
			nb = f
		}
	}
	if nb.Down != 5000 || nb.Up != 1000 {
		t.Fatalf("10000 bytes in 2 s down, 2000 up: %+v", nb)
	}
	if len(fs) != 4 {
		t.Fatalf("listening sockets are not flows: %d", len(fs))
	}
	apps := ByApp(fs)
	if apps[0].Name != "netbird" || apps[0].Conns != 1 {
		t.Fatalf("%+v", apps)
	}
	found := false
	for _, a := range apps {
		if a.Name == "(not shown)" {
			found = true
		}
	}
	if !found {
		t.Fatal("connections without a program are grouped, not hidden")
	}
}

func TestTrafficFilter(t *testing.T) {
	var tr Tracker
	fs := tr.Update(ParseSS(ssSample), time.Unix(1, 0))
	pick := func(q string) []string {
		m := ParseFilter(q)
		var n []string
		for _, f := range fs {
			if m.Match(f) {
				n = append(n, f.Proc+":"+strconv.Itoa(f.RemotePort))
			}
		}
		return n
	}
	for q, want := range map[string]int{
		"":                  4,
		"netbird":           1,
		"app:netbird|sshd":  2,
		"!app:netbird":      3,
		"port:443":          2,
		"dir:in":            1,
		"proto:udp":         1,
		"94.237":            1,
		"host:34.149":       1,
		"port:443 !app:net": 1,
		"rate>1K":           0,
		"total>1M":          1,
		"total>1K total<3K": 0,
	} {
		if got := pick(q); len(got) != want {
			t.Errorf("%q: %v, want %d", q, got, want)
		}
	}
}

func TestDNSLog(t *testing.T) {
	ev := ParseDNSLog("1000.1\t→ Q: example.org IN A\n1000.1\t→ Q: example.org IN AAAA\n1000.2\t← S: success\n1000.2\t← A: example.org IN A 104.20.26.136\n1000.2\t← A: example.org IN A 172.66.157.237\n1000.2\t← A: example.org IN AAAA 2606:4700:10::ac42:9ded\n\n1005.0\t→ Q: bad.example IN A\n1005.1\t← S: nxdomain\n")
	if len(ev) != 3 || ev[0].Name != "bad.example" || ev[0].Status != "nxdomain" || ev[1].Type != "AAAA" || len(ev[2].Answers) != 2 || ev[2].Answers[0] != "104.20.26.136" || ev[2].Status != "success" {
		t.Fatalf("%+v", ev)
	}
}
