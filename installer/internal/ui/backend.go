// Package ui is the full-screen interface of the installer: one page per question, each with its
// own checks, ending in a summary that has to be confirmed before anything is written. It only
// fills in an answers.Answers; the engine does the work. Everything that touches the machine goes
// through Backend, so the pages can be tested with a fake one.
package ui

import (
	"context"

	"quarkos/installer/internal/answers"
	"quarkos/installer/internal/disks"
	"quarkos/installer/internal/engine"
)

// Choice is one entry of a list: Value is what is stored, Label and Desc what is shown.
type Choice struct {
	Value, Label, Desc string
}

type Wifi struct {
	SSID     string
	Signal   int // 0..100
	Security string
	InUse    bool
}

// Progress is what the install page shows: the step that runs, and the last line of the log.
type Progress struct {
	N, Total int
	Name     string
	Line     string
}

type Backend interface {
	Disks(ctx context.Context) ([]disks.Disk, error)
	Keymaps() []Choice
	// best effort: the console of this live environment follows the choice, so the passphrase typed
	// next is the one that will be typed at boot
	ApplyKeymap(name string)
	Timezones() []Choice
	WifiScan(ctx context.Context) ([]Wifi, error)
	WifiConnect(ctx context.Context, ssid, password string, hidden bool) error
	Image() (name, digest string)
	ImageBuilt() string // the day the image was built, "" when unknown
	SecureBoot() (enabled, known bool)
	// this computer has a TPM 2.0 (disk unlock by the TPM is then possible when Secure Boot is on too)
	TPM2() bool
	CheckPassword(ctx context.Context, password, user string) error
	Problems(ctx context.Context, a answers.Answers) []string
	Install(ctx context.Context, a answers.Answers, progress func(Progress)) (engine.Result, error)
	LogTail(n int) []string
	Reboot() error
	Poweroff() error
}

// Config is what main passes in.
type Config struct {
	Backend Backend
	Image   string // overrides the default image source
}
