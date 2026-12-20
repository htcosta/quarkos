package backend

import (
	"context"
	"strings"
	"testing"
)

const vpnStatus = `[
 {"name": "op", "title": "1Password CLI", "short": "OP", "state": "installed", "detail": "installed (a command, no service)",
  "version": "2.30.0", "auto": false, "update": null, "update_error": null, "bar": false, "checked": "sha256", "level": "checksum",
  "extension": false, "up": false, "login": ""},
 {"name": "twingate", "title": "Twingate", "short": "TG", "state": "attention", "detail": "not logged in", "version": "2026.351.7407",
  "auto": true, "update": null, "update_error": null, "bar": true, "checked": "SHA-256 of the release", "level": "checksum",
  "extension": false, "up": true, "login": "twingate setup"},
 {"name": "netbird", "title": "NetBird", "short": "NB", "state": "connected", "detail": "active (netbird.service)", "version": "0.85.2",
  "auto": false, "update": "0.86.0", "update_error": null, "bar": true, "checked": "signed index", "level": "signed",
  "extension": false, "up": true, "login": "netbird up"}
]`

func TestParseVPNClientsKeepsOnlyTheClients(t *testing.T) {
	cs, err := ParseVPNClients(vpnStatus)
	if err != nil {
		t.Fatal(err)
	}
	if len(cs) != 2 || cs[0].Name != "netbird" || cs[1].Name != "twingate" {
		t.Fatalf("want netbird and twingate in name order, got %+v", cs)
	}
	nb := cs[0]
	if nb.Label() != "NetBird" || nb.State != "connected" || nb.Update != "0.86.0" || nb.Login != "netbird up" || !nb.Up || nb.Auto {
		t.Errorf("netbird: %+v", nb)
	}
	if tg := cs[1]; !tg.Auto || tg.Update != "" || tg.StateWords() != "needs a login" {
		t.Errorf("twingate: %+v", tg)
	}
}

func TestParseVPNClientsRejectsNonsense(t *testing.T) {
	if _, err := ParseVPNClients("not json"); err == nil {
		t.Error("a broken answer is an error")
	}
	if cs, err := ParseVPNClients("[]"); err != nil || len(cs) != 0 {
		t.Errorf("nothing installed: %v %v", cs, err)
	}
}

func TestVPNClientsRunsQuarkosRecipes(t *testing.T) {
	old := Run
	defer func() { Run = old }()
	var got string
	Run = func(_ context.Context, _ string, name string, args ...string) (string, error) {
		got = name + " " + strings.Join(args, " ")
		return vpnStatus, nil
	}
	cs, err := VPNClients()
	if err != nil || len(cs) != 2 {
		t.Fatalf("%v %v", cs, err)
	}
	if got != "quarkos-recipes status --json" {
		t.Errorf("ran %q", got)
	}
}

func TestVPNStepsRunQuarkosRecipesAsRoot(t *testing.T) {
	c := VPNClient{Name: "net'bird", Title: "NetBird"}
	for _, tc := range []struct {
		step         AdminStep
		title, shows string
	}{
		{VPNConnectStep(c, true), "Turn on NetBird", "quarkos-recipes connect net'bird"},
		{VPNConnectStep(c, false), "Turn off NetBird", "quarkos-recipes disconnect net'bird"},
		{VPNUpdateStep(c), "Update NetBird", "quarkos-recipes update net'bird"},
		{VPNAutoStep(c, true), "Update NetBird by itself every day", "quarkos-recipes auto net'bird on"},
		{VPNAutoStep(c, false), "Stop updating NetBird by itself", "quarkos-recipes auto net'bird off"},
	} {
		if tc.step.Title != tc.title || strings.TrimSpace(tc.step.Body) != tc.shows {
			t.Errorf("%+v, want %q / %q", tc.step, tc.title, tc.shows)
		}
		if !strings.Contains(tc.step.Script, `'net'\''bird'`) {
			t.Errorf("the name is quoted for the shell: %q", tc.step.Script)
		}
	}
}
