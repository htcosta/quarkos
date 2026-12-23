package backend

import (
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

// The trash: rm is an alias for trash-it, which moves what is deleted to ~/.trash (and /root/.trash
// for root) and keeps a small record of where it came from. This file reads it through trash-it
// itself (--report), so what quarkos-control shows and what the command says cannot disagree.
// Root's trash can only be read by root: the interface asks for the administrator (run0) when the
// user presses the key for it, see RootTrashCommand.

// TrashTool is the command that owns the trash.
const TrashTool = "trash-it"

// TrashItem is one entry of a trash.
type TrashItem struct {
	Name  string
	Bytes uint64
	When  time.Time
	Path  string // where it came from; empty when unknown
}

// Trash is everything in one account's trash, newest first.
type Trash struct {
	Bytes uint64
	Count int
	Items []TrashItem
}

// ParseTrash reads the output of `trash-it --report`: a "total<TAB>bytes<TAB>count" line and one
// "item<TAB>name<TAB>bytes<TAB>epoch<TAB>path" per item.
func ParseTrash(out string) (Trash, error) {
	var t Trash
	seen := false
	for _, line := range strings.Split(out, "\n") {
		f := strings.Split(line, "\t")
		switch {
		case f[0] == "total" && len(f) >= 3:
			b, e1 := strconv.ParseUint(f[1], 10, 64)
			n, e2 := strconv.Atoi(f[2])
			if e1 != nil || e2 != nil {
				return Trash{}, fmt.Errorf("unreadable trash total %q", line)
			}
			t.Bytes, t.Count, seen = b, n, true
		case f[0] == "item" && len(f) >= 4:
			b, _ := strconv.ParseUint(f[2], 10, 64)
			ep, _ := strconv.ParseInt(f[3], 10, 64)
			it := TrashItem{Name: f[1], Bytes: b, When: time.Unix(ep, 0)}
			if len(f) >= 5 {
				it.Path = f[4]
			}
			t.Items = append(t.Items, it)
		}
	}
	if !seen {
		return Trash{}, fmt.Errorf("no trash total in the output")
	}
	return t, nil
}

// ReadTrash is the trash of the account that runs quarkos-control.
func ReadTrash() (Trash, error) {
	out, err := run(TrashTool, "--report")
	if err != nil {
		return Trash{}, err
	}
	return ParseTrash(out)
}

// TrashStat is the quick answer: the two numbers trash-it keeps in ~/.trash/.stat, read without
// walking the folder. ok is false when there is no trash yet.
func TrashStat() (bytes uint64, count int, ok bool) {
	home, err := os.UserHomeDir()
	if err != nil {
		return 0, 0, false
	}
	return readTrashStat(filepath.Join(home, ".trash", ".stat"))
}

func readTrashStat(path string) (bytes uint64, count int, ok bool) {
	b, err := os.ReadFile(path)
	if err != nil {
		return 0, 0, false
	}
	for _, l := range strings.Split(string(b), "\n") {
		k, v, found := strings.Cut(l, "=")
		if !found {
			continue
		}
		switch k {
		case "bytes":
			bytes, _ = strconv.ParseUint(strings.TrimSpace(v), 10, 64)
		case "count":
			count, _ = strconv.Atoi(strings.TrimSpace(v))
		}
	}
	return bytes, count, true
}

// TrashAction runs one trash-it action for the account: "restore", "purge" (one item, by name) or
// "empty" (name ignored).
func TrashAction(action, name string) error {
	var args []string
	switch action {
	case "restore", "purge":
		if name == "" || strings.ContainsAny(name, "/\x00") {
			return fmt.Errorf("no item named %q", name)
		}
		args = []string{"--" + action, name}
	case "empty":
		args = []string{"--empty", "--yes"}
	default:
		return fmt.Errorf("unknown trash action %q", action)
	}
	_, err := run(TrashTool, args...)
	return err
}

// RootTrashReportPath is where root's report is left for the account with this uid. It is in /run,
// which only root may write to, so no process of the account can plant a link there.
func RootTrashReportPath(uid int) string {
	return fmt.Sprintf("/run/quarkos-trash-report-%d", uid)
}

// RootTrashCommand is the run0 command that writes root's report to RootTrashReportPath(uid) and
// hands the file to that account, so the answer does not depend on how run0 treats the terminal.
// The file is made under a temporary name and moved into place, in a folder that no account but
// root can write to: root never opens a path that another account could have made. The caller runs
// it with the interface suspended (the password prompt) and reads the file.
func RootTrashCommand(uid int) *exec.Cmd {
	script := `set -e; umask 077; rm -f "$1.new"; /usr/bin/trash-it --report > "$1.new"; chown "$2" "$1.new"; mv -f "$1.new" "$1"`
	return exec.Command("run0", "--background=", "/bin/sh", "-c", script, "sh", RootTrashReportPath(uid), strconv.Itoa(uid))
}

// RootTrashActionCommand is the run0 command for one action on root's trash: "restore" and "purge"
// with a name, "empty" without.
func RootTrashActionCommand(action, name string) (*exec.Cmd, error) {
	switch action {
	case "restore", "purge":
		if name == "" || strings.ContainsAny(name, "/\x00") {
			return nil, fmt.Errorf("no item named %q", name)
		}
		return exec.Command("run0", "--background=", "/usr/bin/trash-it", "--"+action, name), nil
	case "empty":
		return exec.Command("run0", "--background=", "/usr/bin/trash-it", "--empty", "--yes"), nil
	}
	return nil, fmt.Errorf("unknown trash action %q", action)
}
