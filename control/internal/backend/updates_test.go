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
