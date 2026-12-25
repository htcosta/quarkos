// Package policy holds the rules an answer must satisfy. They are the same rules the installed
// system enforces (pwquality.conf.d, useradd, hostname rules), so what the installer accepts is
// what the system would accept.
package policy

import (
	"errors"
	"fmt"
	"net"
	"net/netip"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"unicode/utf8"
)

// MinPassword is the length the image requires (etc/security/pwquality.conf.d: minlen = 14, no
// character-class rules).
const MinPassword = 14

var (
	userRe = regexp.MustCompile(`^[a-z_][a-z0-9_-]{0,30}$`)
	hostRe = regexp.MustCompile(`^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$`)
	// names that exist on the system or that a person might expect to carry special meaning
	reservedUsers = map[string]bool{"root": true, "bin": true, "daemon": true, "adm": true, "lp": true, "sync": true, "shutdown": true, "halt": true, "mail": true,
		"operator": true, "games": true, "ftp": true, "nobody": true, "wheel": true, "sudo": true, "admin": true, "administrator": true, "guest": true, "sshd": true,
		"polkitd": true, "greetd": true, "chrony": true, "dbus": true, "usbguard": true, "avahi": true, "tss": true, "nm-openvpn": true, "qemu": true,
		// Fedora groups (the setup and udev packages): useradd --user-group fails late, after the
		// disk is erased, when a group of this name already exists (audit 2026-12-25, G15)
		"sys": true, "tty": true, "disk": true, "mem": true, "kmem": true, "cdrom": true, "man": true, "dialout": true, "floppy": true, "tape": true,
		"video": true, "audio": true, "users": true, "input": true, "kvm": true, "render": true, "sgx": true, "lock": true, "utmp": true, "utempter": true}
)

// Username checks a login name: lower case, digits, "_" and "-", starting with a letter or "_", at
// most 31 characters, not a name the system uses.
func Username(s string) error {
	switch {
	case s == "":
		return errors.New("a user name is required")
	case !userRe.MatchString(s):
		return errors.New("use lower-case letters, digits, _ and -, starting with a letter (at most 31 characters)")
	case reservedUsers[s] || strings.HasPrefix(s, "systemd-"):
		return fmt.Errorf("%q is a name the system uses; choose another", s)
	}
	return nil
}

// Hostname checks a single host name label (RFC 1123): letters, digits and "-", not starting or
// ending with "-", at most 63 characters.
func Hostname(s string) error {
	if s == "" {
		return errors.New("a host name is required")
	}
	if !hostRe.MatchString(s) {
		return errors.New("use lower-case letters, digits and -, not starting or ending with - (at most 63 characters)")
	}
	return nil
}

// MinPIN and MaxPIN bound the TPM PIN. The TPM counts wrong guesses and locks itself (and the
// lockout wears off slowly), so a PIN can be much shorter than a passphrase; it is still not
// allowed to be a few digits.
const (
	MinPIN = 6
	MaxPIN = 64
)

// PIN checks the PIN that goes with TPM unlock: MinPIN to MaxPIN characters, and not the disk
// passphrase (the passphrase is the way in when the TPM refuses, it must not be something that is
// typed at every start).
func PIN(pin, passphrase string) error {
	n := utf8.RuneCountInString(pin)
	switch {
	case n < MinPIN:
		return fmt.Errorf("too short: %d of at least %d characters", n, MinPIN)
	case n > MaxPIN:
		return fmt.Errorf("too long: at most %d characters", MaxPIN)
	case pin == passphrase && passphrase != "":
		return errors.New("it must differ from the disk passphrase")
	}
	return nil
}

// Password applies the system's own rule in Go: at least MinPassword characters, nothing that
// contains the user name (either way round).
// The installer also asks libpwquality (pwscore) when it is there, which adds the dictionary check;
// this function never needs it.
func Password(pw, user string) error {
	if n := utf8.RuneCountInString(pw); n < MinPassword {
		return fmt.Errorf("too short: %d of at least %d characters (length matters, symbols do not)", n, MinPassword)
	}
	if user != "" {
		l, u := strings.ToLower(pw), strings.ToLower(user)
		if len(u) >= 3 && (strings.Contains(l, u) || strings.Contains(l, reverse(u))) {
			return errors.New("it contains the user name")
		}
	}
	if strings.TrimSpace(pw) == "" {
		return errors.New("a blank password is not a password")
	}
	return nil
}

func reverse(s string) string {
	r := []rune(s)
	for i, j := 0, len(r)-1; i < j; i, j = i+1, j-1 {
		r[i], r[j] = r[j], r[i]
	}
	return string(r)
}

// Timezone checks that the zone exists in the tz database (root is /usr/share/zoneinfo, a variable
// for tests).
func Timezone(zoneinfo, s string) error {
	if s == "" || strings.Contains(s, "..") || strings.HasPrefix(s, "/") {
		return fmt.Errorf("%q is not a time zone", s)
	}
	st, err := os.Stat(filepath.Join(zoneinfo, s))
	if err != nil || st.IsDir() {
		return fmt.Errorf("%q is not a time zone (Area/City, for example Europe/Amsterdam)", s)
	}
	return nil
}

// DNSServer accepts "ip" or "ip#tls-name" (the name the server's certificate must carry; without it
// only the IP address is checked).
func DNSServer(s string) error {
	ip, name, _ := strings.Cut(s, "#")
	if _, err := netip.ParseAddr(ip); err != nil {
		return fmt.Errorf("%q: not an IP address", ip)
	}
	if strings.Contains(s, "#") && name == "" {
		return fmt.Errorf("%q: nothing after #", s)
	}
	if name != "" && !validName(name) {
		return fmt.Errorf("%q: not a host name", name)
	}
	return nil
}

var nameRe = regexp.MustCompile(`^[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?)*$`)

func validName(s string) bool { return len(s) <= 253 && nameRe.MatchString(s) }

// TimeServer accepts a host name or an IP address.
func TimeServer(s string) error {
	if _, err := netip.ParseAddr(s); err == nil {
		return nil
	}
	if !validName(s) {
		return fmt.Errorf("%q: not a host name or IP address", s)
	}
	return nil
}

// CIDR checks "192.168.1.20/24".
func CIDR(s string) error {
	if _, err := netip.ParsePrefix(s); err != nil {
		return fmt.Errorf("%q: use address/prefix, for example 192.168.1.20/24", s)
	}
	return nil
}

// Gateway checks an IP address, and when the address is given also that it lies in the same
// network.
func Gateway(s, cidr string) error {
	g, err := netip.ParseAddr(s)
	if err != nil {
		return fmt.Errorf("%q: not an IP address", s)
	}
	if p, err := netip.ParsePrefix(cidr); err == nil && !p.Contains(g) {
		return fmt.Errorf("the gateway %s is not inside %s", s, p.Masked())
	}
	return nil
}

// SSID: 1 to 32 bytes. WifiPassphrase: 8 to 63 characters (WPA2/WPA3 personal).
func SSID(s string) error {
	if s == "" || len(s) > 32 {
		return errors.New("a Wi-Fi name is 1 to 32 bytes")
	}
	return nil
}

func WifiPassphrase(s string) error {
	if n := utf8.RuneCountInString(s); n < 8 || n > 63 {
		return errors.New("a Wi-Fi password is 8 to 63 characters")
	}
	return nil
}

// Interface checks a network interface name as the kernel allows it.
func Interface(s string) error {
	if s == "" {
		return nil
	}
	if len(s) > 15 || strings.ContainsAny(s, "/ \t") {
		return fmt.Errorf("%q is not an interface name", s)
	}
	return nil
}

var _ = net.IP{}
