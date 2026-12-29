// Package answers holds everything the installer asks, as one structure. The interface fills it in;
// an answers file (TOML) fills it in for unattended installs and tests. Nothing else decides
// anything: the engine only reads this.
package answers

import (
	"fmt"
	"os"
	"strings"

	"github.com/BurntSushi/toml"
)

type Answers struct {
	Image      Image      `toml:"image"`
	Disk       Disk       `toml:"disk"`
	Encryption Encryption `toml:"encryption"`
	User       User       `toml:"user"`
	Host       Host       `toml:"host"`
	Locale     Locale     `toml:"locale"`
	Network    Network    `toml:"network"`
	DNS        DNS        `toml:"dns"`
	Time       Time       `toml:"time"`
	Software   Software   `toml:"software"`
}

// DefaultImageTarget is what an installed system follows for updates unless the answers file says
// otherwise: the registry's tag of the newest released and signed image. The container policy that
// the image carries accepts that repository only with a valid cosign signature.
const DefaultImageTarget = "ghcr.io/htcosta/quarkos:stable"

// Image says where the system comes from and what the installed system follows for updates.
type Image struct {
	// Source is a containers-image reference the payload is read from, normally
	// "oci:/run/initramfs/live/quarkos-oci" (an unpacked OCI layout on the medium).
	Source string `toml:"source"`
	// Target is the reference the installed system tracks for `bootc upgrade`. Empty means
	// DefaultImageTarget.
	Target string `toml:"target"`
}

type Disk struct {
	Device string `toml:"device"` // /dev/nvme0n1: the whole disk is erased
}

// How the disk is unlocked when the computer starts.
const (
	UnlockPassphrase = "passphrase" // the passphrase is typed at every start (the default)
	// the TPM 2.0 releases the key by itself as long as the Secure Boot state is unchanged
	UnlockTPM = "tpm"
	// the same, and a PIN is typed: someone who starts the computer with another system, or takes the
	// disk, still gets nothing
	UnlockTPMPIN = "tpm-pin"
)

type Encryption struct {
	Passphrase     string `toml:"passphrase"`
	PassphraseFile string `toml:"passphrase_file"`
	// add a second, generated key and show it once at the end
	RecoveryKey bool `toml:"recovery_key"`
	// Unlock is UnlockPassphrase, UnlockTPM or UnlockTPMPIN; empty means the passphrase. The
	// passphrase is a key of the disk in every mode: it unlocks the disk when the TPM will not (a
	// changed Secure Boot setting, another computer, a replaced board). The TPM modes need a TPM 2.0
	// and Secure Boot.
	Unlock  string `toml:"unlock"`
	PIN     string `toml:"pin"`
	PINFile string `toml:"pin_file"`
}

// UsesTPM says whether the disk key is sealed to the TPM.
func (e Encryption) UsesTPM() bool { return e.Unlock == UnlockTPM || e.Unlock == UnlockTPMPIN }

type User struct {
	Name         string `toml:"name"`
	Password     string `toml:"password"`
	PasswordFile string `toml:"password_file"`
}

type Host struct {
	Name string `toml:"name"`
}

type Locale struct {
	// a console keymap from /usr/share/systemd/kbd-model-map ("us", "de-latin1", "us-intl")
	Keymap   string `toml:"keymap"`
	Timezone string `toml:"timezone"` // Europe/Amsterdam
}

type Network struct {
	Mode         string `toml:"mode"` // auto (wired, DHCP, nothing written), wifi, static (wired)
	WifiSSID     string `toml:"wifi_ssid"`
	WifiPassword string `toml:"wifi_password"`
	WifiHidden   bool   `toml:"wifi_hidden"`
	Interface    string `toml:"interface"` // static: the wired interface name (empty: any ethernet)
	Address      string `toml:"address"`   // static: 192.168.1.20/24
	Gateway      string `toml:"gateway"`
	// static: the network's own DNS servers (only used while DNS mode is "off")
	DNS []string `toml:"dns"`
}

type DNS struct {
	Preset  string   `toml:"preset"`  // default (Cloudflare, then Quad9), cloudflare, quad9, custom
	Servers []string `toml:"servers"` // custom: "ip" or "ip#tls-name"
	Mode    string   `toml:"mode"`    // strict (default) or opportunistic
}

type Time struct {
	Servers []string `toml:"servers"` // empty: the three NTS servers of the image
	NTS     bool     `toml:"nts"`     // custom servers: use NTS (default true)
}

// Software is the optional software that is not part of the image. quarkos recipes installs it
// into the new system at the end of the installation, over the network.
type Software struct {
	// Recipes are names from the Recipes table.
	Recipes []string `toml:"recipes"`
	// BraveExtensions are the recipes whose official Brave extension is turned on. It does not
	// matter whether the recipe is in Recipes: the extension works without the program.
	BraveExtensions []string `toml:"brave_extensions"`
}

// Defaults returns the answers every question starts from.
func Defaults() Answers {
	return Answers{
		Image:      Image{Source: "oci:/run/initramfs/live/quarkos-oci"},
		Encryption: Encryption{RecoveryKey: true},
		Host:       Host{Name: "quarkos"},
		Locale:     Locale{Keymap: "us", Timezone: "UTC"},
		Network:    Network{Mode: "auto"},
		DNS:        DNS{Preset: "default", Mode: "strict"},
		Time:       Time{NTS: true},
	}
}

// Load reads an answers file on top of the defaults. Unknown keys are an error (a typo must not
// silently fall back to a default).
func Load(path string) (Answers, error) {
	a := Defaults()
	md, err := toml.DecodeFile(path, &a)
	if err != nil {
		return a, err
	}
	if un := md.Undecoded(); len(un) > 0 {
		var ks []string
		for _, k := range un {
			ks = append(ks, k.String())
		}
		return a, fmt.Errorf("unknown key(s) in %s: %s", path, strings.Join(ks, ", "))
	}
	return a, a.ReadSecretFiles()
}

// ReadSecretFiles fills Passphrase and Password from their files when they are not given inline.
func (a *Answers) ReadSecretFiles() error {
	read := func(dst *string, file string) error {
		if *dst != "" || file == "" {
			return nil
		}
		b, err := os.ReadFile(file)
		if err != nil {
			return err
		}
		*dst = strings.TrimRight(string(b), "\r\n")
		return nil
	}
	if err := read(&a.Encryption.Passphrase, a.Encryption.PassphraseFile); err != nil {
		return err
	}
	if err := read(&a.Encryption.PIN, a.Encryption.PINFile); err != nil {
		return err
	}
	return read(&a.User.Password, a.User.PasswordFile)
}

// Summary is the answers without any secret, for the confirmation screen and the log.
func (a Answers) Summary() []string {
	nm := a.Network.Mode
	switch nm {
	case "wifi":
		nm = "Wi-Fi " + a.Network.WifiSSID
	case "static":
		nm = "wired, static " + a.Network.Address
	default:
		nm = "wired, DHCP"
	}
	dns := a.DNS.Preset
	if dns == "custom" {
		dns = strings.Join(a.DNS.Servers, ", ")
	}
	ts := "Cloudflare, PTB, time.nl (NTS)"
	if len(a.Time.Servers) > 0 {
		ts = strings.Join(a.Time.Servers, ", ")
	}
	rk := "no recovery key"
	if a.Encryption.RecoveryKey {
		rk = "with a recovery key"
	}
	unlock := "unlocked by the passphrase"
	switch a.Encryption.Unlock {
	case UnlockTPM:
		unlock = "unlocked by the TPM"
	case UnlockTPMPIN:
		unlock = "unlocked by the TPM and a PIN"
	}
	lines := []string{
		"disk            " + a.Disk.Device + " (everything on it is erased)",
		"encryption      LUKS2, " + unlock + ", " + rk,
		"user            " + a.User.Name + " (administrator, no root account)",
		"host name       " + a.Host.Name,
		"keyboard        " + a.Locale.Keymap,
		"time zone       " + a.Locale.Timezone,
		"network         " + nm,
		"dns             " + dns + ", " + a.DNS.Mode,
		"time servers    " + ts,
	}
	if sw := a.Software.Summary(); sw != "" {
		lines = append(lines, "software        "+sw)
	}
	return lines
}
