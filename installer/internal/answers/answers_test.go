package answers

import (
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/BurntSushi/toml"
)

func TestSoftwareDefaultIsNothing(t *testing.T) {
	a := Defaults()
	if len(a.Software.Recipes) != 0 || len(a.Software.BraveExtensions) != 0 {
		t.Errorf("default software: %+v", a.Software)
	}
	if p := a.Software.Problems(); len(p) != 0 {
		t.Errorf("nothing chosen is fine: %v", p)
	}
	for _, l := range a.Summary() {
		if strings.HasPrefix(l, "software") {
			t.Errorf("no software line when nothing is chosen: %q", l)
		}
	}
}

func TestSoftwareValidation(t *testing.T) {
	cases := []struct {
		name string
		sw   Software
		want string // part of the one problem; "" when the choice is fine
	}{
		{"fine", Software{Recipes: []string{"netbird", "bitwarden-cli"}, BraveExtensions: []string{"bitwarden-cli"}}, ""},
		{"unknown recipe", Software{Recipes: []string{"netbird", "nope"}}, `unknown recipe "nope"`},
		{"listed twice", Software{Recipes: []string{"netbird", "netbird"}}, "listed twice"},
		{"unknown extension", Software{Recipes: []string{"netbird"}, BraveExtensions: []string{"nope"}}, "unknown recipe"},
		{"not a password manager", Software{Recipes: []string{"tailscale"}, BraveExtensions: []string{"tailscale"}}, "tailscale has no Brave extension"},
		{"extension without the recipe", Software{Recipes: []string{"netbird"}, BraveExtensions: []string{"1password-cli"}}, ""},
		{"extension listed twice", Software{BraveExtensions: []string{"1password-cli", "1password-cli"}}, "listed twice"},
	}
	for _, c := range cases {
		p := c.sw.Problems()
		switch {
		case c.want == "" && len(p) != 0:
			t.Errorf("%s: unexpected problems %v", c.name, p)
		case c.want != "" && (len(p) != 1 || !strings.Contains(p[0], c.want)):
			t.Errorf("%s: want one problem with %q, got %v", c.name, c.want, p)
		}
	}
}

func TestSoftwareFromAnswersFile(t *testing.T) {
	f := filepath.Join(t.TempDir(), "a.toml")
	body := "[software]\nrecipes = [\"proton-pass-cli\", \"twingate\"]\nbrave_extensions = [\"proton-pass-cli\"]\n"
	if err := os.WriteFile(f, []byte(body), 0o600); err != nil {
		t.Fatal(err)
	}
	a, err := Load(f)
	if err != nil {
		t.Fatal(err)
	}
	if !a.Software.Has("twingate") || !a.Software.WantsExtension("proton-pass-cli") || a.Software.WantsExtension("twingate") {
		t.Errorf("software: %+v", a.Software)
	}
	if p := a.Software.Problems(); len(p) != 0 {
		t.Errorf("problems: %v", p)
	}
	if err := os.WriteFile(f, []byte("[software]\nrecipe = [\"netbird\"]\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	if _, err := Load(f); err == nil || !strings.Contains(err.Error(), "software.recipe") {
		t.Errorf("a mistyped key must be refused: %v", err)
	}
}

func TestSoftwareSummary(t *testing.T) {
	s := Software{Recipes: []string{"tailscale", "1password-cli", "bitwarden-cli"}, BraveExtensions: []string{"1password-cli"}}
	want := "1Password CLI + Brave extension, Bitwarden CLI, Tailscale"
	if got := s.Summary(); got != want {
		t.Errorf("summary %q, want %q", got, want)
	}
	a := Defaults()
	a.Software = s
	found := false
	for _, l := range a.Summary() {
		found = found || l == "software        "+want
	}
	if !found {
		t.Errorf("the summary lacks the software line: %v", a.Summary())
	}
}

func TestSoftwareSummaryOfAnExtensionWithoutItsProgram(t *testing.T) {
	s := Software{Recipes: []string{"netbird"}, BraveExtensions: []string{"proton-pass-cli", "bitwarden-cli"}}
	want := "Bitwarden Brave extension, Proton Pass Brave extension, NetBird"
	if got := s.Summary(); got != want {
		t.Errorf("summary %q, want %q", got, want)
	}
}

// The table in recipes.go and the recipe files of the image must say the same, or the installer
// would offer something quarkos recipes does not know, or show another name than the tool does.
func TestRecipeTableMatchesTheRecipeFiles(t *testing.T) {
	dir := filepath.Join("..", "..", "..", "system_files", "usr", "share", "quarkos", "recipes")
	files, _ := filepath.Glob(filepath.Join(dir, "*.toml"))
	if len(files) == 0 {
		t.Skipf("no recipe files in %s (the test runs from a checkout of the whole repository)", dir)
	}
	onDisk := map[string]map[string]any{}
	for _, f := range files {
		var m map[string]any
		if _, err := toml.DecodeFile(f, &m); err != nil {
			t.Fatalf("%s: %v", f, err)
		}
		onDisk[strings.TrimSuffix(filepath.Base(f), ".toml")] = m
	}
	for _, r := range Recipes {
		m, ok := onDisk[r.Name]
		if !ok {
			t.Errorf("the table has %s, the image has no such recipe file", r.Name)
			continue
		}
		if title, _ := m["title"].(string); title != r.Title {
			t.Errorf("%s: the table says title %q, the recipe file says %q", r.Name, r.Title, title)
		}
		if _, has := m["extension"]; has != r.Extension {
			t.Errorf("%s: the table says extension=%v, the recipe file has an [extension] table: %v", r.Name, r.Extension, has)
		}
		delete(onDisk, r.Name)
	}
	for n := range onDisk {
		t.Errorf("the image has a recipe %s that the installer does not offer (add it to the table, or say here why not)", n)
	}
}
