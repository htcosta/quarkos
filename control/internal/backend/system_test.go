package backend

import (
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
	"time"
)

func TestCPUBetween(t *testing.T) {
	a, ok := ParseCPUTimes("cpu  100 0 50 800 50 0 0 0 0 0\ncpu0 1 2 3")
	if !ok {
		t.Fatal("no cpu line")
	}
	b, _ := ParseCPUTimes("cpu  140 0 60 840 60 0 0 0 0 0")
	u := CPUBetween(a, b) // 100 jiffies: user 40, system 10, idle 40, iowait 10
	if u.User != 40 || u.System != 10 || u.IOWait != 10 || u.Busy != 50 {
		t.Fatalf("%+v", u)
	}
	if (CPUBetween(b, a) != CPUUsage{}) || (CPUBetween(a, a) != CPUUsage{}) {
		t.Fatal("a counter going backwards, or no time passing, must read as zero")
	}
}

func TestMeminfo(t *testing.T) {
	m := ParseMeminfo("MemTotal: 16000000 kB\nMemAvailable: 6000000 kB\nCached: 4000000 kB\nSwapTotal: 8000000 kB\nSwapFree: 7000000 kB\n")
	if m.Total != 16000000*1024 || m.Used() != 10000000*1024 || m.SwapTotal-m.SwapFree != 1000000*1024 {
		t.Fatalf("%+v", m)
	}
}

func TestNetDevSkipsVirtualInterfaces(t *testing.T) {
	rx, tx := ParseNetDev(`Inter-|   Receive                                                |  Transmit
 face |bytes    packets errs drop fifo frame compressed multicast|bytes    packets errs drop fifo colls carrier compressed
    lo: 999 1 0 0 0 0 0 0 999 1 0 0 0 0 0 0
wlan0: 1000 1 0 0 0 0 0 0 200 1 0 0 0 0 0 0
podman0: 5000 1 0 0 0 0 0 0 5000 1 0 0 0 0 0 0
veth1: 7000 1 0 0 0 0 0 0 7000 1 0 0 0 0 0 0
`)
	if rx != 1000 || tx != 200 {
		t.Fatalf("%d %d", rx, tx)
	}
}

func TestUptimeAndLoad(t *testing.T) {
	if ParseUptime("90061.5 1.0") != 90061500*time.Millisecond {
		t.Fatal("uptime")
	}
	if l := ParseLoad("0.62 0.48 0.51 1/200 999"); l[0] != 0.62 || l[2] != 0.51 {
		t.Fatalf("%v", l)
	}
}

func TestBatteryDetails(t *testing.T) {
	dir := t.TempDir()
	old := SysPowerSupply
	SysPowerSupply = dir
	defer func() { SysPowerSupply = old }()
	w := func(path, v string) {
		p := filepath.Join(dir, path)
		os.MkdirAll(filepath.Dir(p), 0o755)
		os.WriteFile(p, []byte(v+"\n"), 0o644)
	}
	w("AC/type", "Mains")
	w("AC/online", "0")
	w("BAT0/type", "Battery")
	w("BAT0/capacity", "74")
	w("BAT0/status", "Discharging")
	w("BAT0/energy_now", "40000000")
	w("BAT0/energy_full", "52000000")
	w("BAT0/energy_full_design", "57000000")
	w("BAT0/power_now", "10000000")
	w("BAT0/cycle_count", "212")
	w("BAT0/charge_control_start_threshold", "75")
	w("BAT0/charge_control_end_threshold", "80")
	b := ReadBattery()
	if !b.Present || b.AC || b.Percent != 74 || b.Health() != 91 || b.Cycles != 212 || b.StartLimit != 75 || b.StopLimit != 80 {
		t.Fatalf("%+v health=%d", b, b.Health())
	}
	if r := b.Remaining(); r != 4*time.Hour {
		t.Fatalf("remaining %v", r)
	}
	w("BAT0/status", "Charging")
	if r := ReadBattery().Remaining(); r != 72*time.Minute { // 12 Wh to go at 10 W
		t.Fatalf("to full %v", r)
	}
	os.Remove(filepath.Join(dir, "BAT0/cycle_count"))
	os.Remove(filepath.Join(dir, "BAT0/charge_control_end_threshold"))
	if b := ReadBattery(); b.Cycles != -1 || b.StopLimit != -1 {
		t.Fatalf("missing files must read as unknown: %+v", b)
	}
}

func TestWifiDetails(t *testing.T) {
	a, ok := ParseWifiActive(" :36:5180 MHz:540 Mbit/s:40:WPA2:Other\n*:100:5500 MHz:866 Mbit/s:78:WPA2:Home\\:5G\n")
	if !ok || a.SSID != "Home:5G" || a.Channel != 100 || a.Band() != "5 GHz" || a.RateMbit != 866 || a.Signal != 78 || a.Security != "WPA2" {
		t.Fatalf("%+v %v", a, ok)
	}
	if _, ok := ParseWifiActive(" :1:2412 MHz:54 Mbit/s:50:WPA2:x\n"); ok {
		t.Fatal("nothing in use")
	}
	conn, ip, gw, dns := ParseDeviceShow("GENERAL.CONNECTION:Home\nIP4.ADDRESS[1]:192.168.5.41/24\nIP4.GATEWAY:192.168.5.1\nIP4.DNS[1]:1.1.1.2\nIP4.DNS[2]:1.0.0.2\n")
	if conn != "Home" || ip != "192.168.5.41/24" || gw != "192.168.5.1" || dns != "1.1.1.2" {
		t.Fatalf("%s %s %s %s", conn, ip, gw, dns)
	}
	now := time.Unix(2000000000, 0)
	s := ParseSavedDetails("Wired:802-3-ethernet:yes:0:5\nOld:802-11-wireless:no:1:" + "1999999000" + "\nHome:802-11-wireless:yes:10:" + "1999999990" + "\nNever:802-11-wireless:yes:0:0\n")
	if len(s) != 3 || s[0].Name != "Home" || !s[0].Auto || s[0].Priority != 10 || s[1].Name != "Old" || s[1].Auto || s[2].Name != "Never" {
		t.Fatalf("%+v", s)
	}
	if Ago(s[0].LastUsed, now) != "now" || Ago(s[1].LastUsed, now) != "16 min ago" || Ago(s[2].LastUsed, now) != "never" {
		t.Fatalf("%s %s", Ago(s[0].LastUsed, now), Ago(s[1].LastUsed, now))
	}
}

func TestBrightness(t *testing.T) {
	b, ok := ParseBrightness("platform::kbd_backlight,leds,1,50%,2\nintel_backlight,backlight,5000,80%,6250\n")
	if !ok || b.Device != "intel_backlight" || b.Percent != 80 {
		t.Fatalf("%+v %v", b, ok)
	}
	if _, ok := ParseBrightness("x,leds,1,50%,2\n"); ok {
		t.Fatal("only backlights count")
	}
}

func TestUpdateStatusAndMise(t *testing.T) {
	st := ParseOSStatus("checked=2026-12-13T14:20:00Z\nupdate=available\nimage=registry.example/quarkos:dev\nversion=45.20261209.0\nbuilt=2026-12-09T10:00:00Z\n")
	if st.Update != "available" || st.Checked.Year() != 2026 || st.Image != "registry.example/quarkos:dev" || st.Version != "45.20261209.0" {
		t.Fatalf("%+v", st)
	}
	if ParseOSStatus("garbage").Update != "unknown" {
		t.Fatal("an unreadable file is unknown, never none")
	}
	ts, err := ParseMiseOutdated(`{"node":{"name":"node","requested":"latest","current":"26.1.0","latest":"26.2.1"},"go":{"requested":"latest","current":"1.27.4","latest":"1.27.5"}}`)
	if err != nil || len(ts) != 2 || ts[0].Name != "go" || ts[0].Latest != "1.27.5" || ts[1].Current != "26.1.0" {
		t.Fatalf("%+v %v", ts, err)
	}
	if _, err := ParseMiseOutdated("not json"); err == nil {
		t.Fatal("bad json is an error")
	}
}

func TestHardwareParsers(t *testing.T) {
	gpus, nets := ParsePCI(`00:02.0 "VGA compatible controller" "Intel Corporation" "Raptor Lake-P [Iris Xe Graphics]" -r04 "Lenovo" "Device 22d0"
00:14.3 "Network controller" "Intel Corporation" "Raptor Lake PCH CNVi WiFi" -r01 "Intel Corporation" "Device 0094"
00:1f.3 "Audio device" "Intel Corporation" "Raptor Lake-P/U/H cAVS" -r01 "Lenovo" "Device 22d0"
`)
	if len(gpus) != 1 || gpus[0] != "Intel Raptor Lake-P [Iris Xe Graphics]" || len(nets) != 1 || !strings.Contains(nets[0], "WiFi") {
		t.Fatalf("%v %v", gpus, nets)
	}
	ds := ParseDrives(`{"blockdevices":[{"name":"nvme0n1","model":"Samsung SSD 980 PRO 1TB ","size":"931.5G","type":"disk","tran":"nvme"},{"name":"loop0","model":null,"size":"1G","type":"loop","tran":null}]}`)
	if len(ds) != 1 || ds[0].Model != "Samsung SSD 980 PRO 1TB" || ds[0].Bus != "nvme" {
		t.Fatalf("%+v", ds)
	}
	fw := ParseFirmware(
		`{"Devices":[{"Name":"NVMe SSD","Version":"1.2.0"},{"Name":"System Firmware","Version":"1.24","Flags":["updatable"]},{"Name":"Hidden thing","Version":"9","Flags":["hidden"]},{"Name":"No version"}]}`,
		`{"Devices":[{"Name":"System Firmware","Version":"1.24","Flags":["needs-reboot"],"Releases":[{"Version":"1.26","Summary":"Fixes a security problem"}]}]}`)
	if len(fw) != 2 || fw[0].Name != "System Firmware" || fw[0].Newer != "1.26" || !fw[0].Reboot || fw[1].Name != "NVMe SSD" || fw[1].Newer != "" {
		t.Fatalf("updates come first, hidden and version-less devices are left out: %+v", fw)
	}
	usb := ParseUSB(`1: allow id 1d6b:0002 serial "0000:00:14.0" name "xHCI Host Controller" hash "x" parent-hash "y" via-port "usb1" with-interface 09:00:00 with-connect-type ""
7: block id 0951:1666 serial "" name "DataTraveler 3.0" hash "z" parent-hash "y" via-port "1-2" with-interface 08:06:50 with-connect-type "hotplug"
`)
	if len(usb) != 2 || usb[0].State != "block" || usb[0].Num != 7 || usb[0].Name != "DataTraveler 3.0" || usb[0].ID != "0951:1666" || usb[0].Port != "1-2" || usb[1].Name != "xHCI Host Controller" {
		t.Fatalf("blocked devices come first: %+v", usb)
	}
}

func TestSecurityParsers(t *testing.T) {
	if on, known := ParseSecureBoot([]byte{6, 0, 0, 0, 1}); !on || !known {
		t.Fatal("on")
	}
	if on, known := ParseSecureBoot([]byte{6, 0, 0, 0, 0}); on || !known {
		t.Fatal("off")
	}
	if _, known := ParseSecureBoot([]byte{1}); known {
		t.Fatal("too short")
	}
	if ParseLockdown("none [integrity] confidentiality\n") != "integrity" || ParseLockdown("garbage") != "" {
		t.Fatal("lockdown")
	}
	if !HasCrypt(`{"blockdevices":[{"name":"vda","type":"disk","children":[{"name":"luks","type":"crypt"}]}]}`) || HasCrypt(`{"blockdevices":[{"name":"vda","type":"disk"}]}`) {
		t.Fatal("crypt")
	}
	a := ParseAudit("Kernel arguments (A)\n  OK    one\n  FAIL  the second\n\nFirewall (H1)\n  SKIP  needs root\n  FAIL  the third\n\n164 OK, 2 FAIL, 1 SKIP\n")
	if a.OK != 164 || a.Fail != 2 || a.Skip != 1 || len(a.Fails) != 2 || a.Fails[0] != "Kernel arguments (A): the second" || a.Fails[1] != "Firewall (H1): the third" {
		t.Fatalf("%+v", a)
	}
	s := ParseScanState("timestamp=2026-12-13T03:00:00Z\ngrype_available=true\ngrype_high=2\ngrype_critical=0\nsecrets_available=true\nsecrets_findings=1\nscan_timestamp=2026-12-13T03:12:00Z\n\n[grype_incidents]\nCVE-1\tHigh\tlibfoo\t/usr/lib/libfoo.so\tfixed\nCVE-2\tHigh\tbar\t/usr/bin/bar\tnot-fixed\n\n[secrets_incidents]\n/home/u/x.txt\taws-key\t12\tunknown\n")
	if s.High != 2 || s.Secrets != 1 || s.At.Hour() != 3 || len(s.Incidents) != 3 || s.Incidents[0].What != "libfoo" || s.Incidents[2].Kind != "secret" || s.Incidents[2].ID != "aws-key" || s.Incidents[2].Detail != "line 12" {
		t.Fatalf("%+v", s)
	}
}

func TestAVC(t *testing.T) {
	line := `AVC avc:  denied  { read } for  pid=7312 comm="brave" name="notes.pdf" dev="dm-0" ino=81234 scontext=system_u:system_r:brave_t:s0 tcontext=unconfined_u:object_r:user_home_t:s0 tclass=file permissive=0`
	d, ok := ParseAVC(line)
	if !ok || d.Src != "brave_t" || d.Tgt != "user_home_t" || d.Class != "file" || d.Perms != "read" || d.Comm != "brave" || d.Name != "notes.pdf" || !d.Enforce || d.Key != "brave_t|read|file|user_home_t" {
		t.Fatalf("%+v", d)
	}
	if p, _ := ParseAVC(strings.Replace(line, "permissive=0", "permissive=1", 1)); p.Enforce {
		t.Fatal("permissive")
	}
	if _, ok := ParseAVC("something else entirely"); ok {
		t.Fatal("not an AVC")
	}
	if m, ok := ParseAVC(`avc:  denied  { create } for  pid=5 comm="chronyd" scontext=system_u:system_r:chronyd_t:s0 tcontext=system_u:system_r:chronyd_t:s0 tclass=alg_socket permissive=0`); !ok || m.Perms != "create" {
		t.Fatalf("%+v", m)
	} else if _, exp := m.Expected(); !exp || !strings.Contains(strings.Join(m.Explain(), " "), "on purpose") {
		t.Fatal("alg sockets are expected")
	}
	j := `{"MESSAGE":"` + strings.ReplaceAll(line, `"`, `\"`) + `","__REALTIME_TIMESTAMP":"1797163081402000"}
{"MESSAGE":"` + strings.ReplaceAll(line, `"`, `\"`) + `","__REALTIME_TIMESTAMP":"1797163999000000"}
{"MESSAGE":"unrelated","__REALTIME_TIMESTAMP":"1"}
not json
`
	gs := GroupDenials(ParseDenialJournal(j))
	if len(gs) != 1 || gs[0].Count != 2 || gs[0].Last.UnixMicro() != 1797163999000000 {
		t.Fatalf("%+v", gs)
	}
	if !strings.Contains(strings.Join(gs[0].Explain(), " "), "Downloads") {
		t.Fatal("the brave hint")
	}
}

func TestLogProblems(t *testing.T) {
	lines := []string{
		`{"MESSAGE":"iwlwifi 0000:00:14.3: Microcode SW error detected. Restarting 0x2000000.","PRIORITY":"3","_TRANSPORT":"kernel","__REALTIME_TIMESTAMP":"1000000"}`,
		`{"MESSAGE":"iwlwifi 0000:00:14.3: Microcode SW error detected. Restarting 0x2000000.","PRIORITY":"3","_TRANSPORT":"kernel","__REALTIME_TIMESTAMP":"3000000"}`,
		`{"MESSAGE":"dhcp4 (wlan0): request timed out","PRIORITY":"4","SYSLOG_IDENTIFIER":"NetworkManager","_SYSTEMD_UNIT":"NetworkManager.service","__REALTIME_TIMESTAMP":"2000000"}`,
		`{"MESSAGE":"dhcp4 (wlan0): request timed out","PRIORITY":"2","SYSLOG_IDENTIFIER":"NetworkManager","__REALTIME_TIMESTAMP":"2500000"}`,
		`{"MESSAGE":"all fine","PRIORITY":"6","SYSLOG_IDENTIFIER":"x","__REALTIME_TIMESTAMP":"4"}`,
		`{"MESSAGE":[104,105],"PRIORITY":"4","SYSLOG_IDENTIFIER":"bytes","__REALTIME_TIMESTAMP":"5"}`,
		`{"MESSAGE":"portal failed","PRIORITY":"4","SYSLOG_IDENTIFIER":"xdg","_SYSTEMD_USER_UNIT":"xdg-desktop-portal.service","__REALTIME_TIMESTAMP":"6"}`,
		`not json`,
	}
	ps := ParseProblems(strings.Join(lines, "\n"), map[string]bool{"bytes|hi": true})
	if len(ps) != 4 {
		t.Fatalf("%d groups: %+v", len(ps), ps)
	}
	if ps[0].Source != "NetworkManager" || ps[0].LevelName() != "FATAL" || ps[0].Count != 2 {
		t.Fatalf("the worst level wins for a group, and the worst group comes first: %+v", ps[0])
	}
	var kern, sess, bytes *Problem
	for i := range ps {
		switch ps[i].Source {
		case "kernel":
			kern = &ps[i]
		case "xdg":
			sess = &ps[i]
		case "bytes":
			bytes = &ps[i]
		}
	}
	if kern.Count != 2 || kern.Origin != "kernel" || kern.Last.UnixMicro() != 3000000 || kern.Times[0].UnixMicro() != 3000000 || !strings.Contains(kern.Explains, "Wi-Fi card") {
		t.Fatalf("%+v", kern)
	}
	if sess.Origin != "session" || bytes.Message != "hi" || !bytes.Muted {
		t.Fatalf("%+v %+v", sess, bytes)
	}
	if Normalize("pid 123 at 0xABC failed") != "pid N at N failed" {
		t.Fatal("normalize")
	}
}

func TestUserNamespaceDenialsAreExpected(t *testing.T) {
	d, ok := ParseAVC(`avc:  denied  { create } for  pid=4083 comm="bwrap" scontext=unconfined_u:unconfined_r:unconfined_t:s0 tcontext=unconfined_u:unconfined_r:unconfined_t:s0 tclass=user_namespace permissive=0`)
	if !ok {
		t.Fatal("parse")
	}
	if why, exp := d.Expected(); !exp || !strings.Contains(why, "user namespaces") {
		t.Fatalf("a refused user namespace is the policy working: %q %v", why, exp)
	}
}

func TestParseMiseOutdatedIgnoresTheNpmSuffixAndMarksMissingTools(t *testing.T) {
	ts, err := ParseMiseOutdated(`{
	  "npm:@ansible/ansible-language-server":{"requested":"latest","current":"26.6.0~aube~8fd35171ef5ae3ed","latest":"26.6.0"},
	  "sofka":{"requested":"latest","current":"0.42.1","latest":"0.42.2"},
	  "ansible":{"requested":"latest","current":null,"latest":"15.1.0"}}`)
	if err != nil {
		t.Fatal(err)
	}
	if len(ts) != 2 {
		t.Fatalf("the npm tool at its newest version must not be listed: %+v", ts)
	}
	if ts[0].Name != "ansible" || !ts[0].Missing || ts[1].Name != "sofka" || ts[1].Missing {
		t.Fatalf("a tool that is not installed is marked, one that is behind is not: %+v", ts)
	}
}

func TestRunLinesStreamsLongAndShortLines(t *testing.T) {
	var got []string
	err := RunLines(context.Background(), "sh", []string{"-c", `echo one; head -c 1100000 /dev/zero | tr '\0' a; echo; echo two`}, func(l []byte) { got = append(got, string(l[:min(len(l), 5)])) })
	if err != nil {
		t.Fatal(err)
	}
	if len(got) != 2 || got[0] != "one" || got[1] != "two" {
		t.Fatalf("the line of more than a megabyte is skipped and the others arrive: %q", got)
	}
	if err := RunLines(context.Background(), "sh", []string{"-c", "echo oops >&2; exit 3"}, func([]byte) {}); err == nil || err.Error() != "oops" {
		t.Fatalf("the error is the command's own message: %v", err)
	}
}

func TestProblemSetKeepsOnlyTheLatestTimesOfAMessageSeenManyTimes(t *testing.T) {
	ps := newProblemSet(nil)
	for i := 0; i < 5000; i++ {
		ps.add([]byte(`{"MESSAGE":"Bluetooth: hci0: sending frame failed (-27)","PRIORITY":"3","_TRANSPORT":"kernel","__REALTIME_TIMESTAMP":"` + strconv.Itoa(1000000+i) + `"}`))
	}
	if len(ps.by) != 1 {
		t.Fatalf("one message, not %d", len(ps.by))
	}
	for _, p := range ps.by {
		if len(p.Times) > 24 {
			t.Fatalf("times kept: %d", len(p.Times))
		}
	}
	r := ps.result()
	if r[0].Count != 5000 || len(r[0].Times) != 12 || r[0].Times[0].UnixMicro() != 1000000+4999 {
		t.Fatalf("count %d, times %d, newest %v", r[0].Count, len(r[0].Times), r[0].Times[0].UnixMicro())
	}
}

func TestKnownProblemsFromAFreshLaptop(t *testing.T) {
	for msg, want := range map[string]string{
		"Failed to start bootloader-update.service - Update bootloader on boot.":                                  "2023 Secure Boot",
		"bootloader-update.service: Failed with result 'exit-code'.":                                              "2023 Secure Boot",
		"alsa-lib main.c:1745:(load_state) Cannot open /var/lib/alsa/asound.state for reading":                    "sound levels",
		"Document portal fuse mount point unknown: GDBus.Error: The name org.freedesktop.portal.Documents is not": "document portal",
		"i801_smbus 0000:00:1f.4: SMBus is busy, can't use it!":                                                   "management bus",
		"device (/net/connman/iwd/0): error setting IPv4 forwarding to '0': Resource temporarily unavailable":     "Wi-Fi Direct",
	} {
		b, err := json.Marshal(map[string]string{"MESSAGE": msg, "PRIORITY": "4", "SYSLOG_IDENTIFIER": "x", "__REALTIME_TIMESTAMP": "1"})
		if err != nil {
			t.Fatal(err)
		}
		ps := ParseProblems(string(b), nil)
		if len(ps) != 1 || !strings.Contains(ps[0].Explains, want) {
			t.Errorf("%q: want an explanation with %q, got %+v", msg, want, ps)
		}
	}
}
