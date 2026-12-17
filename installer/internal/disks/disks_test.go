package disks

import (
	"context"
	"strings"
	"testing"

	"quarkos/installer/internal/sys"
)

const sample = `{"blockdevices":[
 {"path":"/dev/nvme0n1","type":"disk","size":512110190592,"model":"SAMSUNG MZVL2512 ","serial":"S1","rm":false,"ro":false,"tran":"nvme","fstype":null,"label":null,"mountpoints":[null],
  "children":[{"path":"/dev/nvme0n1p1","type":"part","size":1,"fstype":"ntfs","label":"Windows","mountpoints":[null]}]},
 {"path":"/dev/sda","type":"disk","size":40000000000,"model":"Ultra USB","rm":true,"ro":false,"tran":"usb","mountpoints":[null],
  "children":[{"path":"/dev/sda1","type":"part","size":1,"fstype":"iso9660","label":"quarkos","mountpoints":["/run/initramfs/live"]}]},
 {"path":"/dev/sdb","type":"disk","size":64000000000,"model":"Old disk","rm":false,"ro":false,"tran":"sata","mountpoints":[null],
  "children":[{"path":"/dev/sdb1","type":"part","size":1,"fstype":"ext4","mountpoints":["/mnt/old"]}]},
 {"path":"/dev/sdc","type":"disk","size":1000000,"model":"tiny","rm":false,"ro":false,"mountpoints":[null]},
 {"path":"/dev/zram0","type":"disk","size":8000000000,"mountpoints":["[SWAP]"]},
 {"path":"/dev/sr0","type":"rom","size":900000000,"mountpoints":[null]}
]}`

func TestParse(t *testing.T) {
	ds, err := Parse(sample)
	if err != nil {
		t.Fatal(err)
	}
	if len(ds) != 3 {
		t.Fatalf("want nvme0n1, sda, sdb; got %+v", ds)
	}
	n, _ := Find(ds, "/dev/nvme0n1")
	if n.Model != "SAMSUNG MZVL2512" || n.Removable || n.Medium || n.Mounted || len(n.Content) != 1 || n.Content[0] != "ntfs Windows" {
		t.Errorf("nvme: %+v", n)
	}
	s, _ := Find(ds, "/dev/sda")
	if !s.Medium || !s.Removable {
		t.Errorf("the install stick must be marked as the medium: %+v", s)
	}
	b, _ := Find(ds, "/dev/sdb")
	if !b.Mounted {
		t.Errorf("a disk with a mounted partition is in use: %+v", b)
	}
}

func TestPartPath(t *testing.T) {
	if PartPath("/dev/sda", 2) != "/dev/sda2" || PartPath("/dev/nvme0n1", 3) != "/dev/nvme0n1p3" || PartPath("/dev/vda", 1) != "/dev/vda1" || PartPath("/dev/mmcblk0", 1) != "/dev/mmcblk0p1" {
		t.Error("partition names")
	}
}

// lsblk prints a flat list instead of a tree when the first column is not NAME; the installer must
// ask for NAME first or it cannot see partitions.
func TestListAsksForATree(t *testing.T) {
	r := &sys.Recorder{Answers: map[string]string{"lsblk": sample}}
	if _, err := List(context.Background(), r); err != nil {
		t.Fatal(err)
	}
	args := r.Cmds[0].Args
	for i, a := range args {
		if a == "-o" && !strings.HasPrefix(args[i+1], "NAME,") {
			t.Errorf("the first lsblk column must be NAME: %s", args[i+1])
		}
	}
}
