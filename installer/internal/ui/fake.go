package ui

import (
	"context"
	"errors"
	"fmt"
	"strings"
	"sync"
	"time"

	"quarkos/installer/internal/answers"
	"quarkos/installer/internal/disks"
	"quarkos/installer/internal/engine"
)

// Fake is a backend that touches nothing: for the demo mode (quarkos-install --demo), screenshots
// and tests.
type Fake struct {
	Delay      time.Duration // how long each simulated step takes
	FailAt     int           // make this install step (1-based) fail the first time
	WifiError  error
	mu         sync.Mutex
	Failed     bool
	Rebooted   bool
	Applied    []string
	Installed  *answers.Answers
	ProblemsFn func(answers.Answers) []string
	NoTPM      bool // a computer without a TPM 2.0
	NoNetwork  bool // the optional software cannot be installed
}

func (f *Fake) Disks(ctx context.Context) ([]disks.Disk, error) {
	return []disks.Disk{
		{Path: "/dev/nvme0n1", Model: "SAMSUNG MZVL2512HCJQ", Serial: "S64DNX0R", Size: 512110190592, Transport: "nvme", Content: []string{"ntfs Windows", "vfat EFI"}},
		{Path: "/dev/sda", Model: "Samsung Portable SSD T7", Size: 1000204886016, Removable: true, Transport: "usb"},
		{Path: "/dev/sdb", Model: "Installer stick", Size: 32000000000, Removable: true, Transport: "usb", Medium: true},
		{Path: "/dev/sdc", Model: "In use disk", Size: 256000000000, Mounted: true},
	}, nil
}

func (f *Fake) Keymaps() []Choice {
	return []Choice{{"us", "us", "English (US)"}, {"us-acentos", "us-acentos", "English (US, intl., with dead keys)"}, {"uk", "uk", "English (UK)"},
		{"de", "de", "German"}, {"de-latin1-nodeadkeys", "de-latin1-nodeadkeys", "German (no dead keys)"}, {"fr", "fr", "French"}, {"nl", "nl", "Dutch"}, {"pt-latin1", "pt-latin1", "Portuguese"}}
}
func (f *Fake) ApplyKeymap(name string) {
	f.mu.Lock()
	f.Applied = append(f.Applied, name)
	f.mu.Unlock()
}
func (f *Fake) Timezones() []Choice {
	return []Choice{{"UTC", "UTC", "no time zone"}, {"Europe/Amsterdam", "Europe/Amsterdam", "Netherlands"}, {"Europe/Berlin", "Europe/Berlin", "Germany"}, {"Europe/Lisbon", "Europe/Lisbon", "Portugal"},
		{"America/New_York", "America/New_York", "United States, Eastern"}, {"Asia/Tokyo", "Asia/Tokyo", "Japan"}}
}
func (f *Fake) WifiScan(ctx context.Context) ([]Wifi, error) {
	time.Sleep(f.Delay)
	return []Wifi{{SSID: "HomeNet", Signal: 82, Security: "WPA2"}, {SSID: "Cafe Free", Signal: 60}, {SSID: "Office", Signal: 45, Security: "WPA2 802.1X"}, {SSID: "Neighbour", Signal: 20, Security: "WPA3"}}, nil
}
func (f *Fake) WifiConnect(ctx context.Context, ssid, password string, hidden bool) error {
	time.Sleep(f.Delay)
	if f.WifiError != nil {
		return f.WifiError
	}
	if password == "wrongpass" {
		return errors.New("Secrets were required, but not provided (wrong password?)")
	}
	return nil
}
func (f *Fake) ImageBuilt() string { return "2026-12-13" }
func (f *Fake) Image() (string, string) {
	return "quarkos", "sha256:e11607ea4f1bcdce47aa2a1b0c1f2a3b4c5d6e7f80910111213141516171819"
}
func (f *Fake) SecureBoot() (bool, bool) { return true, true }
func (f *Fake) TPM2() bool               { return !f.NoTPM }
func (f *Fake) CheckPassword(ctx context.Context, pw, user string) error {
	if strings.Contains(strings.ToLower(pw), "password") {
		return errors.New("the password is based on a dictionary word")
	}
	return nil
}
func (f *Fake) Problems(ctx context.Context, a answers.Answers) []string {
	if f.ProblemsFn != nil {
		return f.ProblemsFn(a)
	}
	return nil
}
func (f *Fake) Install(ctx context.Context, a answers.Answers, progress func(Progress)) (engine.Result, error) {
	f.mu.Lock()
	f.Installed = &a
	f.mu.Unlock()
	names := []string{"Checking the machine", "Verifying the system image", "Partitioning " + a.Disk.Device, "Encrypting the system volume", "Creating file systems", "Unpacking the system image", "Installing the system", "Setting up this machine", "Finishing"}
	for i, n := range names {
		progress(Progress{N: i + 1, Total: len(names), Name: n})
		for j := 0; j < 3; j++ {
			select {
			case <-ctx.Done():
				return engine.Result{}, ctx.Err()
			case <-time.After(f.Delay):
			}
			progress(Progress{Line: fmt.Sprintf("%s: working %d/3", n, j+1)})
		}
		if f.FailAt == i+1 && !f.Failed {
			f.Failed = true
			return engine.Result{}, fmt.Errorf("%s: bootc: error: No space left on device", n)
		}
	}
	res := engine.Result{Image: "localhost/quarkos:dev"}
	if a.Encryption.RecoveryKey {
		res.RecoveryKey = "6C5V-DKH7-CN3R-7SWU-NB9G-4XG6-4S29-5N2R"
	}
	if f.NoNetwork {
		for _, r := range answers.Recipes {
			// a Brave extension is a policy file, so it needs no network
			if a.Software.Has(r.Name) && !r.Extension {
				res.SoftwareFailed = append(res.SoftwareFailed, r.Name)
			}
		}
	}
	return res, nil
}
func (f *Fake) LogTail(n int) []string {
	return []string{"$ bootc install to-filesystem ...", "  Installing image: docker://...", "  error: No space left on device"}
}
func (f *Fake) Reboot() error   { f.Rebooted = true; return nil }
func (f *Fake) Poweroff() error { return nil }
