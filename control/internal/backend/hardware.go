package backend

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"time"
)

// The Hardware section: what the computer is made of, the firmware fwupd knows about (and whether
// the vendor has a newer one), and the USB devices USBGuard has seen. Everything here is read
// without the administrator; changing anything goes through run0.

// DMIRoot is overridable for tests.
var DMIRoot = "/sys/class/dmi/id"

// Part is one line of the hardware list.
type Part struct {
	Kind   string `json:"kind"`
	Detail string `json:"detail"`
}

func ReadMachine() string {
	v := strings.TrimSpace(readTrim(filepath.Join(DMIRoot, "sys_vendor")) + " " + readTrim(filepath.Join(DMIRoot, "product_family")))
	n := readTrim(filepath.Join(DMIRoot, "product_name"))
	if v == "" && n == "" {
		return ""
	}
	return strings.TrimSpace(v + " " + n)
}

// CPUModel is the processor's name from /proc/cpuinfo.
func CPUModel() string {
	b, err := os.ReadFile(filepath.Join(ProcRoot, "cpuinfo"))
	if err != nil {
		return ""
	}
	for _, l := range strings.Split(string(b), "\n") {
		if k, v, ok := strings.Cut(l, ":"); ok && strings.TrimSpace(k) == "model name" {
			return strings.Join(strings.Fields(v), " ")
		}
	}
	return ""
}

var pciLine = regexp.MustCompile(`"([^"]*)" "([^"]*)" "([^"]*)"`)

// ParsePCI reads `lspci -mm`: the display and network devices, as "vendor model".
func ParsePCI(out string) (gpus, nets []string) {
	for _, l := range strings.Split(out, "\n") {
		_, rest, ok := strings.Cut(l, " ")
		if !ok {
			continue
		}
		g := pciLine.FindStringSubmatch(rest)
		if g == nil {
			return
		}
		class, vendor, dev := g[1], g[2], g[3]
		name := strings.TrimSpace(shortVendor(vendor) + " " + dev)
		switch {
		case strings.Contains(class, "VGA") || strings.Contains(class, "Display") || strings.Contains(class, "3D"):
			gpus = append(gpus, name)
		case strings.Contains(class, "Network") || strings.Contains(class, "Ethernet"):
			nets = append(nets, name)
		}
	}
	return
}

func shortVendor(v string) string {
	for _, long := range []string{" Corporation", " Corp.", " Inc.", " Co., Ltd.", " Technologies", ", Inc."} {
		v = strings.ReplaceAll(v, long, "")
	}
	return strings.TrimSpace(v)
}

// Disk is a physical drive.
type Drive struct {
	Name  string `json:"name"`
	Model string `json:"model"`
	Size  string `json:"size"`
	Bus   string `json:"tran"`
}

// ParseDrives reads `lsblk -d -J -o NAME,MODEL,SIZE,TYPE,TRAN`.
func ParseDrives(js string) []Drive {
	var v struct {
		Blockdevices []struct {
			Name, Model, Size, Type, Tran string
		} `json:"blockdevices"`
	}
	if json.Unmarshal([]byte(js), &v) != nil {
		return nil
	}
	var ds []Drive
	for _, d := range v.Blockdevices {
		if d.Type != "disk" {
			continue
		}
		ds = append(ds, Drive{Name: d.Name, Model: strings.TrimSpace(d.Model), Size: d.Size, Bus: d.Tran})
	}
	return ds
}

// ReadParts gathers the list shown on the left.
func ReadParts() []Part {
	var ps []Part
	if m := ReadMachine(); m != "" {
		ps = append(ps, Part{"Computer", m})
	}
	if c := CPUModel(); c != "" {
		ps = append(ps, Part{"Processor", fmt.Sprintf("%s, %d threads", c, Threads())})
	}
	ps = append(ps, Part{"Memory", humanGiB(ReadMem().Total)})
	if out, err := run("lspci", "-mm"); err == nil {
		gpus, nets := ParsePCI(out)
		for _, g := range gpus {
			ps = append(ps, Part{"Graphics", g})
		}
		for _, n := range nets {
			ps = append(ps, Part{"Network", n})
		}
	}
	if out, err := run("lsblk", "-d", "-J", "-o", "NAME,MODEL,SIZE,TYPE,TRAN"); err == nil {
		for _, d := range ParseDrives(out) {
			ps = append(ps, Part{"Storage", strings.TrimSpace(d.Model + " " + d.Size + " " + d.Bus)})
		}
	}
	if tpms, _ := filepath.Glob(filepath.Join(SysRoot, "class/tpm/tpm*")); len(tpms) > 0 {
		ps = append(ps, Part{"Security chip", "TPM 2.0 present"})
	}
	if b := ReadBattery(); b.Present {
		d := fmt.Sprintf("%.1f Wh when full", b.FullWh)
		if h := b.Health(); h > 0 {
			d += fmt.Sprintf(", health %d%%", h)
		}
		if b.Cycles >= 0 {
			d += fmt.Sprintf(", %d cycles", b.Cycles)
		}
		ps = append(ps, Part{"Battery", d})
	}
	return ps
}

func humanGiB(b uint64) string { return fmt.Sprintf("%.1f GiB", float64(b)/(1<<30)) }

// ---- firmware (fwupd) ----

type FwDevice struct {
	Name    string `json:"name"`
	Version string `json:"version"`
	Newer   string `json:"newer"`   // version the vendor offers, "" when up to date
	Summary string `json:"summary"` // what the update is
	Reboot  bool   `json:"reboot"`
}

type fwJSON struct {
	Devices []struct {
		Name     string   `json:"Name"`
		Version  string   `json:"Version"`
		Flags    []string `json:"Flags"`
		Releases []struct {
			Version string `json:"Version"`
			Summary string `json:"Summary"`
			Flags   []string
		} `json:"Releases"`
	} `json:"Devices"`
}

// ParseFirmware merges `fwupdmgr get-devices --json` with `fwupdmgr get-updates --json` (the second
// may be empty).
func ParseFirmware(devices, updates string) []FwDevice {
	var d, u fwJSON
	_ = json.Unmarshal([]byte(devices), &d)
	_ = json.Unmarshal([]byte(updates), &u)
	newer := map[string]FwDevice{}
	for _, x := range u.Devices {
		if len(x.Releases) > 0 {
			r := x.Releases[0]
			newer[x.Name] = FwDevice{Newer: r.Version, Summary: r.Summary, Reboot: hasFlag(x.Flags, "needs-reboot") || hasFlag(r.Flags, "needs-reboot")}
		}
	}
	var out []FwDevice
	seen := map[string]bool{}
	for _, x := range d.Devices {
		if x.Version == "" || hasFlag(x.Flags, "hidden") && newer[x.Name].Newer == "" {
			continue
		}
		seen[x.Name] = true
		f := FwDevice{Name: x.Name, Version: x.Version, Reboot: hasFlag(x.Flags, "needs-reboot")}
		if n, ok := newer[x.Name]; ok {
			f.Newer, f.Summary, f.Reboot = n.Newer, n.Summary, f.Reboot || n.Reboot
		}
		out = append(out, f)
	}
	for _, x := range u.Devices {
		if !seen[x.Name] && len(x.Releases) > 0 {
			n := newer[x.Name]
			out = append(out, FwDevice{Name: x.Name, Version: x.Version, Newer: n.Newer, Summary: n.Summary, Reboot: n.Reboot})
		}
	}
	sort.SliceStable(out, func(i, j int) bool { return (out[i].Newer != "") && (out[j].Newer == "") })
	return out
}

func hasFlag(fs []string, f string) bool {
	for _, x := range fs {
		if x == f {
			return true
		}
	}
	return false
}

// ReadFirmware asks fwupd (it works from the cached vendor list; refreshing the list is a separate,
// administrator step).
func ReadFirmware() ([]FwDevice, error) {
	ctx, cancel := context.WithTimeout(context.Background(), 40*time.Second)
	defer cancel()
	dev, err := Run(ctx, "", "fwupdmgr", "get-devices", "--json", "--no-authenticate")
	if err != nil && strings.TrimSpace(dev) == "" {
		return nil, err
	}
	up, _ := Run(ctx, "", "fwupdmgr", "get-updates", "--json", "--no-authenticate", "--no-metadata-check")
	return ParseFirmware(dev, up), nil
}

// ---- USB (USBGuard) ----

type USBDevice struct {
	Num   int    `json:"num"`
	State string `json:"state"` // allow, block, reject
	ID    string `json:"id"`
	Name  string `json:"name"`
	Port  string `json:"port"`
}

var (
	usbHead = regexp.MustCompile(`^(\d+): (allow|block|reject) `)
	usbID   = regexp.MustCompile(` id ([0-9a-fA-F]{4}:[0-9a-fA-F]{4})`)
	usbName = regexp.MustCompile(` name "([^"]*)"`)
	usbPort = regexp.MustCompile(` via-port "([^"]*)"`)
)

// ParseUSB reads `usbguard list-devices`.
func ParseUSB(out string) []USBDevice {
	var ds []USBDevice
	for _, l := range strings.Split(out, "\n") {
		h := usbHead.FindStringSubmatch(l)
		if h == nil {
			continue
		}
		n, _ := strconv.Atoi(h[1])
		d := USBDevice{Num: n, State: h[2]}
		if m := usbID.FindStringSubmatch(l); m != nil {
			d.ID = m[1]
		}
		if m := usbName.FindStringSubmatch(l); m != nil {
			d.Name = m[1]
		}
		if m := usbPort.FindStringSubmatch(l); m != nil {
			d.Port = m[1]
		}
		ds = append(ds, d)
	}
	// blocked first: those are what waits for a decision
	sort.SliceStable(ds, func(i, j int) bool { return (ds[i].State != "allow") && (ds[j].State == "allow") })
	return ds
}

func ReadUSB() ([]USBDevice, error) {
	out, err := run("usbguard", "list-devices")
	if err != nil {
		return nil, err
	}
	return ParseUSB(out), nil
}
