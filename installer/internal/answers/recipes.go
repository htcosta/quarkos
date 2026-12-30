package answers

import (
	"fmt"
	"strings"
)

// Recipe is one piece of optional software that quarkos recipes can install. It is the only list of
// them in the installer: the questions, the checks and the engine all read it, and a test compares
// it with the recipe files of the image.
type Recipe struct {
	// Name is the recipe's file name without .toml, and what `quarkos recipes install` takes.
	Name string
	// Title is the `title` of the recipe file.
	Title string
	// Desc is the one line the question shows.
	Desc string
	// Extension says that the recipe is a Brave extension (an [extension] table and no source): a
	// Brave policy installs it, so it needs no network during the installation.
	Extension bool
}

// Recipes are the recipes the installer offers, in the order the question shows them.
var Recipes = []Recipe{
	{"1password-cli", "1Password CLI", "op: your 1Password vault in the terminal", false},
	{"1password", "1Password app", "the desktop app, with its SSH agent", false},
	{"1password-extension", "1Password browser extension", "1Password's own extension for Brave", true},
	{"bitwarden-cli", "Bitwarden CLI", "bw: your Bitwarden vault in the terminal", false},
	{"bitwarden-extension", "Bitwarden browser extension", "Bitwarden's own extension for Brave", true},
	{"proton-pass-cli", "Proton Pass CLI", "pass-cli: your Proton Pass vault in the terminal", false},
	{"proton-pass-extension", "Proton Pass browser extension", "Proton's own extension for Brave", true},
	{"proton-drive-cli", "Proton Drive CLI", "proton-drive: your Proton Drive files in the terminal", false},
	{"netbird", "NetBird", "VPN: a private network of your devices", false},
	{"twingate", "Twingate", "VPN: access to a company's resources", false},
	{"tailscale", "Tailscale", "VPN: a private network of your devices", false},
	{"extra-fonts", "Extra fonts", "Chinese, Japanese, Arabic, Hindi, Thai and more", false},
}

// FindRecipe returns the recipe with that name.
func FindRecipe(name string) (Recipe, bool) {
	for _, r := range Recipes {
		if r.Name == name {
			return r, true
		}
	}
	return Recipe{}, false
}

// Has says whether the recipe is chosen.
func (s Software) Has(name string) bool { return contains(s.Recipes, name) }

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
	for _, n := range s.Recipes {
		if _, ok := FindRecipe(n); !ok {
			p = append(p, fmt.Sprintf("software: unknown recipe %q", n))
		} else if seen[n] {
			p = append(p, fmt.Sprintf("software: recipe %q is listed twice", n))
		}
		seen[n] = true
	}
	return p
}

// Summary is the choice in one line for the confirmation screen; "" when nothing is chosen.
func (s Software) Summary() string {
	var l []string
	for _, r := range Recipes {
		if s.Has(r.Name) {
			l = append(l, r.Title)
		}
	}
	return strings.Join(l, ", ")
}
