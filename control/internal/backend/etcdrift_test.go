package backend

import "testing"

func TestParseEtcDrift(t *testing.T) {
	d := ParseEtcDrift("checked=2026-12-15T13:20:48Z\nchanged=3\nwatched=2\n---\n~! systemd/system/x.service\n~ hosts.local\n-! pam.d/foo\n")
	if !d.Known || d.Changed != 3 || d.Watched != 2 || d.Checked != "2026-12-15T13:20:48Z" {
		t.Fatalf("%+v", d)
	}
	if len(d.Files) != 3 {
		t.Fatalf("%+v", d.Files)
	}
	if !d.Files[0].Watched || d.Files[0].Removed || d.Files[0].Path != "systemd/system/x.service" {
		t.Errorf("%+v", d.Files[0])
	}
	if d.Files[1].Watched || d.Files[1].Path != "hosts.local" {
		t.Errorf("%+v", d.Files[1])
	}
	if !d.Files[2].Removed || !d.Files[2].Watched || d.Files[2].Path != "pam.d/foo" {
		t.Errorf("%+v", d.Files[2])
	}
}

func TestParseEtcDriftNothingChanged(t *testing.T) {
	d := ParseEtcDrift("checked=x\nchanged=0\nwatched=0\n---\n")
	if !d.Known || d.Changed != 0 || len(d.Files) != 0 {
		t.Fatalf("%+v", d)
	}
}

func TestReadEtcDriftMissing(t *testing.T) {
	old := EtcDriftFile
	EtcDriftFile = t.TempDir() + "/none"
	defer func() { EtcDriftFile = old }()
	if ReadEtcDrift().Known {
		t.Fatal("a missing file must not count as a scan")
	}
}
