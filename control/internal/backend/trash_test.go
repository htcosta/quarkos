package backend

import (
	"context"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

const trashReport = "total\t5368709123\t3\n" +
	"item\tbig_20261214_100000\t5368709000\t1797242400\t/home/ha/big\n" +
	"item\tnote.txt_20261213_090000\t100\t1797156000\t/home/ha/Documents/note.txt\n" +
	"item\tlost_20261212_080000\t23\t1797069600\t\n"

func TestParseTrash(t *testing.T) {
	tr, err := ParseTrash(trashReport)
	if err != nil {
		t.Fatal(err)
	}
	if tr.Count != 3 || tr.Bytes != 5368709123 || len(tr.Items) != 3 {
		t.Fatalf("%+v", tr)
	}
	if tr.Items[0].Name != "big_20261214_100000" || tr.Items[0].Path != "/home/ha/big" || tr.Items[0].When.Unix() != 1797242400 {
		t.Fatalf("%+v", tr.Items[0])
	}
	if tr.Items[2].Path != "" { // no record of where it came from
		t.Fatalf("%+v", tr.Items[2])
	}
	if empty, err := ParseTrash("total\t0\t0\n"); err != nil || empty.Count != 0 || len(empty.Items) != 0 {
		t.Fatalf("%+v %v", empty, err)
	}
	for _, bad := range []string{"", "nonsense", "total\tx\t1", "item\ta\t1\t2\t/p"} {
		if _, err := ParseTrash(bad); err == nil {
			t.Errorf("%q should be refused", bad)
		}
	}
}

func TestReadTrashStat(t *testing.T) {
	d := t.TempDir()
	p := filepath.Join(d, ".stat")
	if _, _, ok := readTrashStat(p); ok {
		t.Fatal("no file, no trash")
	}
	if err := os.WriteFile(p, []byte("bytes=2411724\ncount=12\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	b, n, ok := readTrashStat(p)
	if !ok || b != 2411724 || n != 12 {
		t.Fatal(b, n, ok)
	}
}

func TestTrashActionsRefuseBadNames(t *testing.T) {
	var got []string
	old := Run
	Run = func(_ context.Context, _ string, name string, args ...string) (string, error) {
		got = append(got, name+" "+strings.Join(args, " "))
		return "", nil
	}
	t.Cleanup(func() { Run = old })
	for _, n := range []string{"", "../x", "a/b"} {
		if TrashAction("restore", n) == nil || TrashAction("purge", n) == nil {
			t.Errorf("%q should be refused", n)
		}
	}
	if TrashAction("shred", "x") == nil {
		t.Fatal("unknown action")
	}
	if err := TrashAction("empty", ""); err != nil {
		t.Fatal(err)
	}
	if err := TrashAction("restore", "a.txt_20261214_100000"); err != nil {
		t.Fatal(err)
	}
	want := []string{"trash-it --empty --yes", "trash-it --restore a.txt_20261214_100000"}
	if strings.Join(got, "|") != strings.Join(want, "|") {
		t.Fatalf("%q", got)
	}
}

func TestRootTrashCommands(t *testing.T) {
	c := RootTrashCommand(1000)
	if c.Args[0] != "run0" || c.Args[1] != "--background=" || c.Args[2] != "/bin/sh" || c.Args[len(c.Args)-2] != "/run/quarkos-trash-report-1000" || c.Args[len(c.Args)-1] != "1000" {
		t.Fatal(c.Args)
	}
	// the path is an argument, never in the script text, and it is in /run: root never opens a path
	// that the account could have made
	if !strings.Contains(c.Args[4], "chown") || !strings.Contains(c.Args[4], "mv -f") || strings.Contains(c.Args[4], "/run/") {
		t.Fatal(c.Args[4])
	}
	if !strings.HasPrefix(RootTrashReportPath(1000), "/run/") || strings.Contains(RootTrashReportPath(1000), "user") {
		t.Fatal(RootTrashReportPath(1000))
	}
	if _, err := RootTrashActionCommand("purge", "a/b"); err == nil {
		t.Fatal("a path is not a name")
	}
	e, err := RootTrashActionCommand("empty", "")
	if err != nil || strings.Join(e.Args, " ") != "run0 --background= /usr/bin/trash-it --empty --yes" {
		t.Fatal(e, err)
	}
}
