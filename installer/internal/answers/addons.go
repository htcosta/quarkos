package answers

import (
	"fmt"
	"strings"
)

// Add-on is one piece of optional software that quarkos addons can install. It is the only list of
// them in the installer: the questions, the checks and the engine all read it, and a test compares
// it with the add-on files of the image.
type Addon struct {
	// Name is the add-on's file name without .toml, and what `quarkos addons install` takes.
	Name string
	// Title is the `title` of the add-on file.
	Title string
	// Desc is the one line the question shows.
	Desc string
	// Extension says that the add-on has an official Brave extension (an [extension] table), which
	// the installer asks about, with or without the program.
	Extension bool
}

// Add-ons are the add-ons the installer offers, in the order the question shows them.
var Addons = []Addon{
	{"1password-cli", "1Password CLI", "op: your 1Password vault in the terminal", true},
	{"1password", "1Password", "the desktop app, with its SSH agent", true},
	{"bitwarden-cli", "Bitwarden CLI", "bw: your Bitwarden vault in the terminal", true},
	{"proton-pass-cli", "Proton Pass CLI", "pass-cli: your Proton Pass vault in the terminal", true},
	{"netbird", "NetBird", "VPN: a private network of your devices", false},
	{"twingate", "Twingate", "VPN: access to a company's resources", false},
	{"tailscale", "Tailscale", "VPN: a private network of your devices", false},
	{"extra-fonts", "Extra fonts", "Chinese, Japanese, Arabic, Hindi, Thai and more", false},
}

// FindAddon returns the add-on with that name.
func FindAddon(name string) (Addon, bool) {
	for _, r := range Addons {
		if r.Name == name {
			return r, true
		}
	}
	return Addon{}, false
}

// Has says whether the add-on is chosen.
func (s Software) Has(name string) bool { return contains(s.Addons, name) }

// ExtensionTitle names the add-on's Brave extension where its program is not meant.
func (r Addon) ExtensionTitle() string {
	return strings.TrimSuffix(r.Title, " CLI") + " Brave extension"
}

// WantsExtension says whether the add-on's Brave extension is chosen.
func (s Software) WantsExtension(name string) bool { return contains(s.BraveExtensions, name) }

func contains(l []string, v string) bool {
	for _, x := range l {
		if x == v {
			return true
		}
	}
	return false
}

// Problems lists what is wrong with the software choice, in plain words.
func (s Software) Problems() []string {
	var p []string
	seen := map[string]bool{}
	for _, n := range s.Addons {
		if _, ok := FindAddon(n); !ok {
			p = append(p, fmt.Sprintf("software: unknown add-on %q", n))
		} else if seen[n] {
			p = append(p, fmt.Sprintf("software: add-on %q is listed twice", n))
		}
		seen[n] = true
	}
	seen = map[string]bool{}
	for _, n := range s.BraveExtensions {
		r, ok := FindAddon(n)
		switch {
		case !ok:
			p = append(p, fmt.Sprintf("software: brave_extensions names an unknown add-on %q", n))
		case !r.Extension:
			p = append(p, fmt.Sprintf("software: %s has no Brave extension", n))
		case seen[n]:
			p = append(p, fmt.Sprintf("software: extension %q is listed twice", n))
		}
		seen[n] = true
	}
	return p
}

// Summary is the choice in one line for the confirmation screen; "" when nothing is chosen.
func (s Software) Summary() string {
	var l []string
	for _, r := range Addons {
		ext := r.Extension && s.WantsExtension(r.Name)
		switch {
		case s.Has(r.Name) && ext:
			l = append(l, r.Title+" + Brave extension")
		case s.Has(r.Name):
			l = append(l, r.Title)
		case ext:
			l = append(l, r.ExtensionTitle())
		}
	}
	return strings.Join(l, ", ")
}
