// Package disks lists the disks the system can be installed on, from lsblk (the tool the rest of
// the system trusts for this).
package disks

import (
	"context"
	"encoding/json"
	"fmt"
	"sort"
	"strings"

	"quarkos/installer/internal/sys"
)

type Disk struct {
	Path      string // /dev/nvme0n1
	Model     string // Samsung SSD 980
	Serial    string
	Size      uint64   // bytes
	Removable bool     // USB sticks and the like
	Transport string   // nvme, sata, usb
	Content   []string // what is on it now: "ext4 boot", "ntfs Windows"...
	Medium    bool     // the installer itself is running from it: never offered
	Mounted   bool     // something on it is mounted or used as swap (it cannot be erased under a running system)
}

// AllowLoop makes loop devices count as disks. Only the test switch of the installer sets it
// (installing onto a disk image file in a VM or container).
var AllowLoop bool

// MinSize is the least a disk can be: 512 MiB ESP + 1 GiB boot + 12 GiB of scratch space during the
// installation + 16 GiB for the system and its encrypted volume.
const MinSize = 30 << 30

func (d Disk) Human() string { return Bytes(d.Size) }

// Bytes formats a size the way disk vendors do (powers of 1000 look wrong next to what the
// installer says about space, so GiB it is).
func Bytes(n uint64) string {
	const g = 1 << 30
	switch {
	case n >= 1<<40:
		return fmt.Sprintf("%.1f TiB", float64(n)/float64(uint64(1)<<40))
	case n >= g:
		return fmt.Sprintf("%.0f GiB", float64(n)/g)
	default:
		return fmt.Sprintf("%.0f MiB", float64(n)/(1<<20))
	}
}

type lsblkOut struct {
	Blockdevices []node `json:"blockdevices"`
}

type node struct {
	Path        string   `json:"path"`
	Type        string   `json:"type"`
	Size        uint64   `json:"size"`
	Model       string   `json:"model"`
	Serial      string   `json:"serial"`
	RM          bool     `json:"rm"`
	RO          bool     `json:"ro"`
	Tran        string   `json:"tran"`
	FSType      string   `json:"fstype"`
	Label       string   `json:"label"`
	Mountpoints []string `json:"mountpoints"`
	Children    []node   `json:"children"`
}

// mediaMounts are where the live environment mounts what it booted from.
var mediaMounts = []string{"/run/initramfs/live", "/run/media/quarkos", "/run/install", "/run/rootfsbase"}

// List returns the installable disks, largest last. Disks that are too small or read-only are left
// out; the one the installer booted from is marked Medium (and Install refuses it).
func List(ctx context.Context, r sys.Runner) ([]Disk, error) {
	out, err := r.Run(ctx, sys.Cmd{Name: "lsblk", Args: []string{"-J", "-b", "-o", "NAME,PATH,TYPE,SIZE,MODEL,SERIAL,RM,RO,TRAN,FSTYPE,LABEL,MOUNTPOINTS"}})
	if err != nil {
		return nil, err
	}
	return Parse(out)
}

func Parse(js string) ([]Disk, error) {
	var l lsblkOut
	if err := json.Unmarshal([]byte(js), &l); err != nil {
		return nil, fmt.Errorf("lsblk: %w", err)
	}
	var res []Disk
	for _, n := range l.Blockdevices {
		if (n.Type != "disk" && !(AllowLoop && n.Type == "loop")) || n.RO || n.Size < MinSize || strings.HasPrefix(n.Path, "/dev/zram") {
			continue
		}
		d := Disk{Path: n.Path, Model: strings.TrimSpace(n.Model), Serial: strings.TrimSpace(n.Serial), Size: n.Size, Removable: n.RM || n.Tran == "usb", Transport: n.Tran}
		walk(n, &d)
		res = append(res, d)
	}
	sort.SliceStable(res, func(i, j int) bool { return res[i].Path < res[j].Path })
	return res, nil
}

func walk(n node, d *Disk) {
	for _, mp := range n.Mountpoints {
		if mp != "" {
			d.Mounted = true
		}
		for _, m := range mediaMounts {
			if mp == m || strings.HasPrefix(mp, m+"/") {
				d.Medium = true
			}
		}
	}
	if n.FSType != "" && n.FSType != "swap" {
		s := n.FSType
		if n.Label != "" {
			s += " " + n.Label
		}
		d.Content = append(d.Content, s)
	} else if n.FSType == "swap" {
		d.Content = append(d.Content, "swap")
	}
	for _, c := range n.Children {
		walk(c, d)
	}
}

// Find returns the disk with that path.
func Find(ds []Disk, path string) (Disk, bool) {
	for _, d := range ds {
		if d.Path == path {
			return d, true
		}
	}
	return Disk{}, false
}

// PartPath returns the path of partition n of a disk: /dev/sda1, /dev/nvme0n1p1.
func PartPath(disk string, n int) string {
	if last := disk[len(disk)-1]; last >= '0' && last <= '9' {
		return fmt.Sprintf("%sp%d", disk, n)
	}
	return fmt.Sprintf("%s%d", disk, n)
}
