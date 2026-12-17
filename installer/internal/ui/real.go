package ui

import (
	"bufio"
	"context"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"sort"
	"strconv"
	"strings"

	"quarkos/installer/internal/answers"
	"quarkos/installer/internal/disks"
	"quarkos/installer/internal/engine"
	"quarkos/installer/internal/sys"
)

// Real is the backend on a live machine: lsblk, NetworkManager, loadkeys and the engine.
type Real struct {
	Source  string // the image source, for the welcome screen
	Options engine.Options
	R       sys.Runner
	// the data files, overridable for tests
	KbdMap, BaseLst, ZoneTab, ISO3166 string
}

func NewReal(source string, o engine.Options) *Real {
	if o.LogFile == "" {
		o.LogFile = "/run/quarkos-install.log"
	}
	return &Real{Source: source, Options: o, R: sys.Real{},
		KbdMap: "/usr/share/systemd/kbd-model-map", BaseLst: "/usr/share/X11/xkb/rules/base.lst", ZoneTab: "/usr/share/zoneinfo/zone.tab", ISO3166: "/usr/share/zoneinfo/iso3166.tab"}
}

func (r *Real) Disks(ctx context.Context) ([]disks.Disk, error) { return disks.List(ctx, r.R) }

func (r *Real) Image() (string, string) { return engine.ImageInfo(r.Source) }
func (r *Real) ImageBuilt() string      { return engine.ImageBuilt(r.Source) }

func (r *Real) SecureBoot() (bool, bool) {
	b, err := os.ReadFile("/sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c")
	if err != nil || len(b) < 5 {
		_, uefi := os.Stat("/sys/firmware/efi")
		return false, uefi == nil
	}
	return b[4] == 1, true
}

func (r *Real) TPM2() bool { return engine.TPM2Present() }

func (r *Real) CheckPassword(ctx context.Context, pw, user string) error {
	return engine.CheckPassword(ctx, pw, user)
}

func (r *Real) Problems(ctx context.Context, a answers.Answers) []string {
	o := r.Options
	return engine.New(a, r.R, o).Problems(ctx)
}

func (r *Real) Install(ctx context.Context, a answers.Answers, progress func(Progress)) (engine.Result, error) {
	o := r.Options
	var cur Progress
	o.Log = func(l string) { c := cur; c.Line = l; c.N = 0; progress(c) }
	o.Progress = func(n, t int, name string) { cur = Progress{N: n, Total: t, Name: name}; progress(cur) }
	return engine.New(a, r.R, o).Install(ctx)
}

func (r *Real) LogTail(n int) []string {
	b, err := os.ReadFile(r.Options.LogFile)
	if err != nil {
		return []string{err.Error()}
	}
	l := strings.Split(strings.TrimRight(string(b), "\n"), "\n")
	if len(l) > n {
		l = l[len(l)-n:]
	}
	return l
}

func (r *Real) Reboot() error   { return exec.Command("systemctl", "reboot").Run() }
func (r *Real) Poweroff() error { return exec.Command("systemctl", "poweroff").Run() }

// ApplyKeymap loads the keymap into this console (loadkeys); a keyboard that does not change is
// better reported by the test field than by an error here.
func (r *Real) ApplyKeymap(name string) { _ = exec.Command("loadkeys", name).Run() }

// Keymaps lists the console keymaps systemd knows (kbd-model-map), described by the X11 layout and
// variant names of xkeyboard-config.
func (r *Real) Keymaps() []Choice {
	desc := r.xkbNames()
	f, err := os.Open(r.KbdMap)
	if err != nil {
		return []Choice{{Value: "us", Label: "us", Desc: "English (US)"}}
	}
	defer f.Close()
	seen := map[string]bool{}
	var out []Choice
	sc := bufio.NewScanner(f)
	for sc.Scan() {
		l := sc.Text()
		fs := strings.Fields(l)
		if len(fs) < 4 || strings.HasPrefix(l, "#") || seen[fs[0]] {
			continue
		}
		seen[fs[0]] = true
		layout, variant := fs[1], fs[3]
		d := desc["layout:"+layout]
		if variant != "-" {
			if v := desc["variant:"+layout+":"+variant]; v != "" {
				d = v
			} else {
				d += " (" + variant + ")"
			}
		}
		out = append(out, Choice{Value: fs[0], Label: fs[0], Desc: d})
	}
	sort.SliceStable(out, func(i, j int) bool { return out[i].Value < out[j].Value })
	if len(out) == 0 {
		return []Choice{{Value: "us", Label: "us", Desc: "English (US)"}}
	}
	return out
}

// xkbNames reads base.lst. A "! layout" entry is "  us   English (US)", and a "! variant"
// entry is "  intl   us: English (US, intl., with dead keys)".
func (r *Real) xkbNames() map[string]string {
	m := map[string]string{}
	f, err := os.Open(r.BaseLst)
	if err != nil {
		return m
	}
	defer f.Close()
	sec := ""
	sc := bufio.NewScanner(f)
	for sc.Scan() {
		l := sc.Text()
		if strings.HasPrefix(l, "!") {
			sec = strings.TrimSpace(strings.TrimPrefix(l, "!"))
			continue
		}
		fs := strings.Fields(l)
		if len(fs) < 2 {
			continue
		}
		rest := strings.TrimSpace(strings.TrimPrefix(strings.TrimSpace(l), fs[0]))
		switch sec {
		case "layout":
			m["layout:"+fs[0]] = rest
		case "variant":
			lay, d, ok := strings.Cut(rest, ": ")
			if ok {
				m["variant:"+strings.TrimSpace(lay)+":"+fs[0]] = d
			}
		}
	}
	return m
}

// Timezones lists the zones of zone.tab with their country.
func (r *Real) Timezones() []Choice {
	countries := map[string]string{}
	if f, err := os.Open(r.ISO3166); err == nil {
		sc := bufio.NewScanner(f)
		for sc.Scan() {
			if l := sc.Text(); !strings.HasPrefix(l, "#") {
				if cc, name, ok := strings.Cut(l, "\t"); ok {
					countries[cc] = name
				}
			}
		}
		f.Close()
	}
	out := []Choice{{Value: "UTC", Label: "UTC", Desc: "no time zone"}}
	if f, err := os.Open(r.ZoneTab); err == nil {
		defer f.Close()
		sc := bufio.NewScanner(f)
		for sc.Scan() {
			l := sc.Text()
			if strings.HasPrefix(l, "#") {
				continue
			}
			fs := strings.Split(l, "\t")
			if len(fs) < 3 {
				continue
			}
			d := countries[fs[0]]
			if len(fs) > 3 && fs[3] != "" {
				d += ", " + fs[3]
			}
			out = append(out, Choice{Value: fs[2], Label: fs[2], Desc: d})
		}
	}
	sort.SliceStable(out[1:], func(i, j int) bool { return out[1+i].Value < out[1+j].Value })
	return out
}

// WifiScan lists the visible networks, the strongest signal per name, from nmcli's terse output
// (":" inside a field is written "\:").
func (r *Real) WifiScan(ctx context.Context) ([]Wifi, error) {
	out, err := r.R.Run(ctx, sys.Cmd{Name: "nmcli", Args: []string{"-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY", "device", "wifi", "list", "--rescan", "yes"}})
	if err != nil {
		if strings.Contains(err.Error(), "executable file not found") {
			return nil, errors.New("NetworkManager is not available in this environment")
		}
		return nil, fmt.Errorf("no Wi-Fi: %w", err)
	}
	return ParseWifi(out), nil
}

func ParseWifi(out string) []Wifi {
	best := map[string]Wifi{}
	var order []string
	for _, l := range strings.Split(out, "\n") {
		f := splitTerse(l)
		if len(f) < 4 || f[1] == "" {
			continue
		}
		sig, _ := strconv.Atoi(f[2])
		w := Wifi{SSID: f[1], Signal: sig, Security: strings.TrimSpace(f[3]), InUse: f[0] == "*"}
		if w.Security == "--" {
			w.Security = ""
		}
		if old, ok := best[w.SSID]; !ok {
			order = append(order, w.SSID)
			best[w.SSID] = w
		} else if sig > old.Signal {
			best[w.SSID] = w
		}
	}
	var res []Wifi
	for _, s := range order {
		res = append(res, best[s])
	}
	sort.SliceStable(res, func(i, j int) bool { return res[i].Signal > res[j].Signal })
	return res
}

func splitTerse(l string) []string {
	var out []string
	var cur strings.Builder
	esc := false
	for _, c := range l {
		switch {
		case esc:
			cur.WriteRune(c)
			esc = false
		case c == '\\':
			esc = true
		case c == ':':
			out = append(out, cur.String())
			cur.Reset()
		default:
			cur.WriteRune(c)
		}
	}
	return append(out, cur.String())
}

// WifiConnect connects this live environment to the network to prove the password is right; --ask
// makes nmcli read the password from stdin, so it is never on a command line.
func (r *Real) WifiConnect(ctx context.Context, ssid, password string, hidden bool) error {
	args := []string{"--ask", "device", "wifi", "connect", ssid}
	if hidden {
		args = append(args, "hidden", "yes")
	}
	_, err := r.R.Run(ctx, sys.Cmd{Name: "nmcli", Args: args, Stdin: password + "\n"})
	return err
}
