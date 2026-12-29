// Package engine installs quarkos from an answers structure: it checks the machine and the answers,
// partitions the disk, encrypts it, installs the image with bootc and configures the installed
// system. It never asks anything; the interface (or an answers file) has already done that.
package engine

import (
	"context"
	"errors"
	"fmt"
	"os"
	"strings"
	"time"

	"quarkos/installer/internal/answers"
	"quarkos/installer/internal/disks"
	"quarkos/installer/internal/policy"
	"quarkos/installer/internal/sys"
)

// Options changes how the engine runs; the zero value is a real install with the standard paths.
type Options struct {
	DryRun     bool
	SkipVerify bool // do not hash every blob of the image first (tests)
	// SkipHostChecks leaves out the checks of the machine itself (root, UEFI, tools): tests run as a
	// normal user on a machine that is not the target
	SkipHostChecks bool
	// TestDisk is for installing onto a disk image (a loop device) on a machine that did not boot in
	// UEFI mode; every other check stays
	TestDisk bool
	WorkDir  string // where the target is mounted; default /run/quarkos-install
	// where the scratch partition is mounted: podman's own storage location (default
	// /var/lib/containers), so podman outside and inside the image agree
	StoreDir string
	Zoneinfo string // default /usr/share/zoneinfo
	KbdMap   string // default /usr/share/systemd/kbd-model-map
	LogFile  string // default /run/quarkos-install.log
	// the live system's name server file, copied into the new system while the software is installed
	// (default /etc/resolv.conf)
	ResolvConf string
	// Log gets every line of the installation log; Progress is told when a step starts (1-based) and
	// how many there are.
	Log      func(string)
	Progress func(n, total int, name string)
}

func (o *Options) defaults() {
	if o.WorkDir == "" {
		o.WorkDir = "/run/quarkos-install"
	}
	if o.StoreDir == "" {
		o.StoreDir = "/var/lib/containers"
	}
	if o.Zoneinfo == "" {
		o.Zoneinfo = "/usr/share/zoneinfo"
	}
	if o.KbdMap == "" {
		o.KbdMap = "/usr/share/systemd/kbd-model-map"
	}
	if o.LogFile == "" {
		o.LogFile = "/run/quarkos-install.log"
	}
	if o.ResolvConf == "" {
		o.ResolvConf = "/etc/resolv.conf"
	}
}

type Engine struct {
	A answers.Answers
	R sys.Runner
	O Options

	logf *os.File
	st   state
}

// state is what the steps learn on the way.
type state struct {
	disk                      string
	esp, boot, luks           string // partition paths
	mapper                    string // /dev/mapper/quarkos-root
	luksUUID, rootUUID        string
	bootUUID                  string
	target                    string // where the new system is mounted
	opened, mountedRoot       bool
	mountedBoot, mountedEFI   bool
	recovery                  string
	tpm                       bool // the disk key was sealed to the TPM
	stateroot, deploy, varDir string
	imageDigest, imageName    string
	imageBuilt                string
	sbEnabled                 bool
	// the scratch partition that holds the unpacked image, and where it is mounted
	scratch, store string
	storeMounted   bool
	// -c <policy file>, for the labelling of the install log in finish
	setfilesCheck []string
	// the optional software that could not be installed (recipe names)
	recipesFailed    []string
	extensionsFailed []string
}

// Result is what the interface shows at the end.
type Result struct {
	RecoveryKey string // empty when none was made
	Image       string
	// answers.UnlockPassphrase, UnlockTPM or UnlockTPMPIN: how the disk unlocks at start
	Unlock string
	// SoftwareFailed are the chosen recipes that were not installed (no network, or the tool
	// failed); the installation itself is complete. See SoftwareMessages.
	SoftwareFailed []string
	// ExtensionsFailed are the recipes whose chosen Brave extension could not be turned on.
	ExtensionsFailed []string
}

// New returns an engine. A nil runner means the real machine (or a dry run when Options.DryRun is
// set).
func New(a answers.Answers, r sys.Runner, o Options) *Engine {
	o.defaults()
	if r == nil {
		if o.DryRun {
			r = sys.Dry{Out: o.Log, ReadOnly: map[string]bool{"lsblk": true, "mokutil": true, "blkid": false}}
		} else {
			r = sys.Real{}
		}
	}
	return &Engine{A: a, R: r, O: o}
}

func (e *Engine) log(format string, args ...any) {
	line := fmt.Sprintf(format, args...)
	if e.logf != nil {
		fmt.Fprintf(e.logf, "%s %s\n", time.Now().UTC().Format("15:04:05"), line)
	}
	if e.O.Log != nil {
		e.O.Log(line)
	}
}

func (e *Engine) run(ctx context.Context, c sys.Cmd) (string, error) {
	e.log("$ %s", c.String())
	if c.Stream == nil {
		if c.Secret {
			c.Stream = func(string) {} // a password hash: the command line is logged, its output is not
		} else {
			c.Stream = func(l string) { e.log("  %s", l) }
		}
	}
	out, err := e.R.Run(ctx, c)
	if err != nil {
		e.log("  failed: %v", err)
	}
	return out, err
}

// cmd is shorthand for a command without stdin.
func (e *Engine) cmd(ctx context.Context, name string, args ...string) (string, error) {
	return e.run(ctx, sys.Cmd{Name: name, Args: args})
}

// Problems lists what is wrong with the answers, in plain words; an empty list means the engine can
// start. It checks only the answers, not the machine.
func (e *Engine) Problems(ctx context.Context) []string {
	a := e.A
	var p []string
	add := func(what string, err error) {
		if err != nil {
			p = append(p, what+": "+err.Error())
		}
	}
	add("user name", policy.Username(a.User.Name))
	add("user password", e.password(ctx, a.User.Password, a.User.Name))
	if a.Encryption.Passphrase == a.User.Password && a.User.Password != "" {
		p = append(p, "disk passphrase: must differ from the user password (the passphrase protects the data while the machine is off, the password only the login)")
	}
	add("disk passphrase", e.password(ctx, a.Encryption.Passphrase, ""))
	switch a.Encryption.Unlock {
	case "", answers.UnlockPassphrase, answers.UnlockTPM:
	case answers.UnlockTPMPIN:
		add("TPM PIN", policy.PIN(a.Encryption.PIN, a.Encryption.Passphrase))
	default:
		p = append(p, "disk unlock: unknown mode "+a.Encryption.Unlock+" (passphrase, tpm or tpm-pin)")
	}
	add("host name", policy.Hostname(a.Host.Name))
	add("time zone", policy.Timezone(e.O.Zoneinfo, a.Locale.Timezone))
	if err := e.checkKeymap(a.Locale.Keymap); err != nil {
		p = append(p, "keyboard: "+err.Error())
	}
	if a.Disk.Device == "" {
		p = append(p, "disk: none chosen")
	}
	switch a.Network.Mode {
	case "auto", "":
	case "wifi":
		add("Wi-Fi name", policy.SSID(a.Network.WifiSSID))
		add("Wi-Fi password", policy.WifiPassphrase(a.Network.WifiPassword))
	case "static":
		add("address", policy.CIDR(a.Network.Address))
		add("gateway", policy.Gateway(a.Network.Gateway, a.Network.Address))
		add("interface", policy.Interface(a.Network.Interface))
		for _, d := range a.Network.DNS {
			add("network DNS server", policy.DNSServer(d))
		}
	default:
		p = append(p, "network: unknown mode "+a.Network.Mode)
	}
	switch a.DNS.Preset {
	case "default", "cloudflare", "quad9":
	case "custom":
		if len(a.DNS.Servers) == 0 {
			p = append(p, "DNS: custom needs at least one server")
		}
		for _, s := range a.DNS.Servers {
			add("DNS server", policy.DNSServer(s))
		}
	default:
		p = append(p, "DNS: unknown preset "+a.DNS.Preset)
	}
	if a.DNS.Mode != "strict" && a.DNS.Mode != "opportunistic" {
		p = append(p, "DNS: mode must be strict or opportunistic")
	}
	for _, s := range a.Time.Servers {
		add("time server", policy.TimeServer(s))
	}
	p = append(p, a.Software.Problems()...)
	return p
}

// password runs the Go rule and then, when libpwquality is present, its dictionary check.
func (e *Engine) password(ctx context.Context, pw, user string) error {
	if e.O.DryRun {
		return policy.Password(pw, user)
	}
	return CheckPassword(ctx, pw, user)
}

// CheckPassword is the rule of the installed system for a password: the length and user-name rule
// in Go, then libpwquality (pwscore) for the dictionary check when it is installed. An empty user
// skips the user-name rule.
func CheckPassword(ctx context.Context, pw, user string) error {
	if err := policy.Password(pw, user); err != nil {
		return err
	}
	args := []string{}
	if user != "" {
		args = append(args, user)
	}
	// pwscore prints the score on success and the reason on failure; its absence is not an error (the
	// Go rule above has already passed)
	_, err := (sys.Real{}).Run(ctx, sys.Cmd{Name: "pwscore", Args: args, Stdin: pw + "\n"})
	if err == nil {
		return nil
	}
	msg := err.Error()
	if strings.Contains(msg, "executable file not found") || strings.Contains(msg, "error loading dictionary") {
		return nil // no dictionary on this machine: the rule in Go above still applies
	}
	// pwscore says "Password quality check failed:\n The password fails the dictionary check - it is
	// based on a dictionary word"
	last := strings.TrimSpace(msg[strings.LastIndex(msg, "\n")+1:])
	last = strings.TrimPrefix(last, "The password ")
	if last == "" {
		last = "is too easy to guess"
	}
	return errors.New("the password " + last)
}

func (e *Engine) checkKeymap(km string) error {
	if km == "" {
		return errors.New("none chosen")
	}
	b, err := os.ReadFile(e.O.KbdMap)
	if err != nil {
		return nil // the list is not here (a test machine): nothing to check against
	}
	for _, l := range strings.Split(string(b), "\n") {
		f := strings.Fields(l)
		if len(f) > 0 && f[0] == km && !strings.HasPrefix(l, "#") {
			return nil
		}
	}
	return fmt.Errorf("%q is not a known console keymap", km)
}

var errRefused = errors.New("refused")

// Install runs every step. On failure it unmounts and closes what it opened, so the machine is left
// as clean as it can be, and returns the error of the step that failed.
func (e *Engine) Install(ctx context.Context) (res Result, err error) {
	if !e.O.DryRun {
		if f, ferr := os.OpenFile(e.O.LogFile, os.O_CREATE|os.O_WRONLY|os.O_APPEND, 0o600); ferr == nil {
			e.logf = f
			defer f.Close()
		}
	}
	if p := e.Problems(ctx); len(p) > 0 {
		return res, fmt.Errorf("the answers are not complete:\n  %s", strings.Join(p, "\n  "))
	}
	e.st.target = e.O.WorkDir + "/target"
	steps := []struct {
		name string
		fn   func(context.Context) error
	}{
		{"Checking the machine", e.preflight},
		{"Verifying the system image", e.verifyImage},
		{"Partitioning " + e.A.Disk.Device, e.partition},
		{"Encrypting the system volume", e.encrypt},
		{"Creating file systems", e.mkfs},
		{"Unpacking the system image", e.unpackImage},
		{"Installing the system", e.bootc},
		{"Setting up this machine", e.configure},
		{"Finishing", e.finish},
	}
	defer func() {
		if err != nil {
			e.log("install failed: %v", err)
			e.cleanup(context.Background())
		}
	}()
	for i, s := range steps {
		if e.O.Progress != nil {
			e.O.Progress(i+1, len(steps), s.name)
		}
		e.log("== %s", s.name)
		if err = s.fn(ctx); err != nil {
			return res, fmt.Errorf("%s: %w", s.name, err)
		}
	}
	res.RecoveryKey = e.st.recovery
	res.Image = e.st.imageName
	res.SoftwareFailed = e.st.recipesFailed
	res.ExtensionsFailed = e.st.extensionsFailed
	res.Unlock = answers.UnlockPassphrase
	if e.st.tpm {
		res.Unlock = e.A.Encryption.Unlock
	}
	return res, nil
}

// Steps is how many steps Install has, for the progress bar.
const Steps = 9

var _ = disks.MinSize
