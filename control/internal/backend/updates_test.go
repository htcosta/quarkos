package backend

import (
	"os"
	"testing"
)

func TestReadOSNotes(t *testing.T) {
	dir := t.TempDir()
	old := OSNotesFile
	defer func() { OSNotesFile = old }()
	OSNotesFile = dir + "/os-notes"
	if _, ok := ReadOSNotes(); ok {
		t.Fatal("no file means no notes")
	}
	os.WriteFile(OSNotesFile, []byte("  \n"), 0o644)
	if _, ok := ReadOSNotes(); ok {
		t.Fatal("a blank file means no notes")
	}
	os.WriteFile(OSNotesFile, []byte("- one (abc1234)\n"), 0o644)
	if n, ok := ReadOSNotes(); !ok || n != "- one (abc1234)\n" {
		t.Fatalf("%q %v", n, ok)
	}
}

func TestReadOSStatusAfterARestart(t *testing.T) {
	dir := t.TempDir()
	oldStatus, oldRelease, oldStat := OSStatusFile, OSReleaseFile, ProcStatFile
	defer func() { OSStatusFile, OSReleaseFile, ProcStatFile = oldStatus, oldRelease, oldStat }()
	OSStatusFile, OSReleaseFile, ProcStatFile = dir+"/os-status", dir+"/os-release", dir+"/stat"
	os.WriteFile(OSReleaseFile, []byte("PRETTY_NAME=quarkos\nIMAGE_VERSION=\"45.20261230.0\"\n"), 0o644)
	// 2026-12-15T00:00:00Z
	os.WriteFile(ProcStatFile, []byte("cpu 0\nbtime 1797292800\n"), 0o644)

	os.WriteFile(OSStatusFile, []byte("checked=2026-12-15T08:00:00Z\nupdate=staged\nversion=45.20261209.0\n"), 0o644)
	if st, ok := ReadOSStatus(); !ok || st.Update != "staged" || st.Version != "45.20261230.0" {
		t.Fatalf("a check of this boot keeps its answer, with the running version: %+v %v", st, ok)
	}
	os.WriteFile(OSStatusFile, []byte("checked=2026-12-14T08:00:00Z\nupdate=staged\nversion=45.20261209.0\nstaged_version=45.20261230.0\nstage=off\n"), 0o644)
	st, ok := ReadOSStatus()
	if !ok || st.Update != "stale" || st.StagedVersion != "" || st.Version != "45.20261230.0" || st.Stage != "off" || st.Checked.IsZero() {
		t.Fatalf("a check from before this boot says nothing about now: %+v %v", st, ok)
	}
}
