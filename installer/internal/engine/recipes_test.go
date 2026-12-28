package engine

import (
	"context"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"quarkos/installer/internal/answers"
	"quarkos/installer/internal/sys"
)

// softwareInstall runs a whole install on the fake system with software chosen. The deployment's
// resolv.conf is the link a real image has; the live system's is a file with a known content.
func softwareInstall(t *testing.T, sw answers.Software, tweak func(r *sys.Recorder, deploy string)) (r *sys.Recorder, res Result, err error, deploy, work string) {
	t.Helper()
	work = t.TempDir()
	deploy = filepath.Join(work, "target/ostree/deploy/default/deploy/abc123.0")
	resolv := filepath.Join(work, "live-resolv.conf")
	if werr := os.WriteFile(resolv, []byte("nameserver 192.0.2.53\n"), 0o644); werr != nil {
		t.Fatal(werr)
	}
	r = fakeSystem(t, work)
	base := r.Hook
	r.Hook = func(c sys.Cmd) {
		base(c)
		if c.Name == "podman" {
			os.MkdirAll(filepath.Join(deploy, "etc"), 0o755)
			os.Symlink("../run/systemd/resolve/stub-resolv.conf", filepath.Join(deploy, "etc/resolv.conf"))
		}
	}
	if tweak != nil {
		tweak(r, deploy)
	}
	a := good(t)
	a.Software = sw
	e := New(a, r, Options{WorkDir: work, Zoneinfo: zoneinfo(t), KbdMap: "/nonexistent", LogFile: filepath.Join(work, "install.log"),
		SkipHostChecks: true, StoreDir: work + "/store", ResolvConf: resolv})
	res, err = e.Install(context.Background())
	return r, res, err, deploy, work
}

// indexOf returns the position of the first command that starts with prefix (name and arguments)
// at or after from, or -1.
func indexOf(r *sys.Recorder, from int, prefix string) int {
	for i := from; i < len(r.Cmds); i++ {
		if strings.HasPrefix(r.Cmds[i].String(), prefix) {
			return i
		}
	}
	return -1
}

func count(r *sys.Recorder, prefix string) int {
	n := 0
	for _, c := range r.Cmds {
		if strings.HasPrefix(c.String(), prefix) {
			n++
		}
	}
	return n
}

func TestRecipesAreInstalledInTheChroot(t *testing.T) {
	sw := answers.Software{Recipes: []string{"netbird", "1password-cli", "bitwarden-cli"}, BraveExtensions: []string{"1password-cli"}}
	var seenResolv string
	r, res, err, deploy, _ := softwareInstall(t, sw, func(r *sys.Recorder, deploy string) {
		base := r.Hook
		r.Hook = func(c sys.Cmd) {
			base(c)
			if c.Name == "podman" {
				fc := filepath.Join(deploy, "etc/selinux/targeted/contexts/files")
				os.MkdirAll(fc, 0o755)
				os.WriteFile(filepath.Join(fc, "file_contexts"), nil, 0o644)
			}
			if c.Name == "chroot" && seenResolv == "" {
				b, _ := os.ReadFile(filepath.Join(deploy, "etc/resolv.conf"))
				seenResolv = string(b)
			}
		}
	})
	if err != nil {
		t.Fatal(err)
	}
	if len(res.SoftwareFailed) != 0 || len(res.SoftwareMessages()) != 0 {
		t.Errorf("everything worked, yet: %v", res.SoftwareFailed)
	}
	// after the account, before the end; the recipes come in the order of the table
	user := indexOf(r, 0, "usermod --root")
	curl := indexOf(r, user, "curl -fsS --max-time 10 -o /dev/null https://")
	op := indexOf(r, curl, "chroot "+deploy+" /usr/bin/quarkos recipes install 1password-cli")
	bw := indexOf(r, op, "chroot "+deploy+" /usr/bin/quarkos recipes install bitwarden-cli")
	nb := indexOf(r, bw, "chroot "+deploy+" /usr/bin/quarkos recipes install netbird")
	if user < 0 || curl < 0 || op < 0 || bw < 0 || nb < 0 {
		t.Fatalf("the commands are missing or out of order (%d %d %d %d %d):\n%s", user, curl, op, bw, nb, strings.Join(r.Lines(), "\n"))
	}
	ext := indexOf(r, curl, "chroot "+deploy+" /usr/bin/quarkos recipes extension 1password-cli on")
	if ext < 0 || ext > op || count(r, "chroot "+deploy+" /usr/bin/quarkos recipes extension") != 1 ||
		strings.Contains(strings.Join(r.Lines(), "\n"), "--extension") {
		t.Errorf("only the chosen extension is turned on, by itself:\n%s", strings.Join(r.Lines(), "\n"))
	}
	for _, i := range []int{op, bw, nb} {
		if env := r.Cmds[i].Env; len(env) != 1 || env[0] != "QUARKOS_RECIPES_NO_SYSTEMCTL=1" {
			t.Errorf("the tool must be told not to touch systemd: %v", env)
		}
	}
	// the relabel covers what the software wrote, so it comes last
	if sf := indexOf(r, nb, "setfiles "); sf < 0 {
		t.Error("the relabel must run after the software is installed")
	}
	// the chroot has what it needs, and every mount is undone, last first, after the last recipe
	var mounts, umounts []string
	for i, c := range r.Cmds {
		s := c.String()
		switch {
		case strings.HasPrefix(s, "mount ") && i > user && i < op:
			mounts = append(mounts, s)
		case i > nb && strings.HasPrefix(s, "umount -R "+deploy+"/"):
			umounts = append(umounts, s)
		}
	}
	for _, w := range []string{"mount --rbind /proc " + deploy + "/proc", "mount --rbind /sys " + deploy + "/sys", "mount --rbind /dev " + deploy + "/dev",
		"mount --bind " + filepath.Join(filepath.Dir(filepath.Dir(deploy)), "var") + " " + deploy + "/var", "mount -t tmpfs tmpfs " + deploy + "/tmp"} {
		found := false
		for _, m := range mounts {
			found = found || m == w
		}
		if !found {
			t.Errorf("missing %q in %v", w, mounts)
		}
	}
	var want []string
	for _, p := range []string{"tmp", "var", "dev", "sys", "proc"} {
		want = append(want, "umount -R "+deploy+"/"+p)
	}
	if strings.Join(umounts, "\n") != strings.Join(want, "\n") {
		t.Errorf("the mounts must be undone in reverse order:\n%s\nwant\n%s", strings.Join(umounts, "\n"), strings.Join(want, "\n"))
	}
	if seenResolv != "nameserver 192.0.2.53\n" {
		t.Errorf("the chroot must see the live system's resolv.conf, saw %q", seenResolv)
	}
	if tgt, err := os.Readlink(filepath.Join(deploy, "etc/resolv.conf")); err != nil || tgt != "../run/systemd/resolve/stub-resolv.conf" {
		t.Errorf("the resolv.conf link must be put back: %q %v", tgt, err)
	}
}

func TestNoSoftwareChosenTouchesNothing(t *testing.T) {
	r, res, err, _, _ := softwareInstall(t, answers.Software{}, nil)
	if err != nil || len(res.SoftwareFailed) != 0 {
		t.Fatalf("%v %v", err, res.SoftwareFailed)
	}
	for _, c := range r.Cmds {
		if c.Name == "curl" || c.Name == "chroot" {
			t.Errorf("no software chosen, yet %s ran", c)
		}
	}
	if count(r, "mount --rbind") != 0 {
		t.Error("no software chosen, yet the chroot was prepared")
	}
}

func TestNoNetworkDoesNotFailTheInstall(t *testing.T) {
	sw := answers.Software{Recipes: []string{"tailscale", "proton-pass-cli"}, BraveExtensions: []string{"proton-pass-cli"}}
	r, res, err, deploy, _ := softwareInstall(t, sw, func(r *sys.Recorder, _ string) {
		r.Fail = map[string]error{"curl": errors.New("curl: (6) Could not resolve host")}
	})
	if err != nil {
		t.Fatalf("a missing network must not fail the installation: %v", err)
	}
	// an extension is a policy file: it is turned on without a network, the programs are not tried
	if count(r, "chroot ") != 1 || count(r, "chroot "+deploy+" /usr/bin/quarkos recipes extension proton-pass-cli on") != 1 {
		t.Errorf("without a network only the extension is set: %v", r.Cmds)
	}
	if len(res.ExtensionsFailed) != 0 {
		t.Errorf("failed extensions: %v", res.ExtensionsFailed)
	}
	if got := strings.Join(res.SoftwareFailed, ","); got != "proton-pass-cli,tailscale" {
		t.Errorf("failed: %s", got)
	}
	msgs := res.SoftwareMessages()
	if len(msgs) != 2 || msgs[0] != "Proton Pass CLI could not be installed (no network?). Install it later: quarkos recipes install proton-pass-cli" ||
		!strings.HasPrefix(msgs[1], "Tailscale could not be installed (no network?)") {
		t.Errorf("messages: %q", msgs)
	}
}

func TestAnExtensionNeedsNeitherItsProgramNorTheNetwork(t *testing.T) {
	sw := answers.Software{BraveExtensions: []string{"bitwarden-cli", "1password-cli"}}
	r, res, err, deploy, _ := softwareInstall(t, sw, func(r *sys.Recorder, _ string) {
		r.FailFn = func(c sys.Cmd) error {
			if c.Name == "chroot" && c.Args[len(c.Args)-2] == "bitwarden-cli" {
				return errors.New("quarkos recipes: no such policy folder")
			}
			return nil
		}
	})
	if err != nil {
		t.Fatalf("a failed extension must not fail the installation: %v", err)
	}
	if count(r, "curl ") != 0 || count(r, "recipes install") != 0 {
		t.Error("no program was chosen: no network check and nothing to install")
	}
	if count(r, "chroot "+deploy+" /usr/bin/quarkos recipes extension") != 2 {
		t.Errorf("both extensions must be tried: %v", r.Cmds)
	}
	msgs := res.SoftwareMessages()
	if len(res.SoftwareFailed) != 0 || len(msgs) != 1 ||
		msgs[0] != "The Bitwarden Brave extension could not be turned on. Turn it on later: quarkos recipes extension bitwarden-cli on" {
		t.Errorf("failed: %v %v %q", res.SoftwareFailed, res.ExtensionsFailed, msgs)
	}
	if count(r, "umount -R "+deploy+"/proc") != 1 {
		t.Error("the mounts must be undone")
	}
}

func TestOneFailingRecipeDoesNotStopTheOthers(t *testing.T) {
	sw := answers.Software{Recipes: []string{"bitwarden-cli", "netbird", "tailscale"}}
	r, res, err, deploy, _ := softwareInstall(t, sw, func(r *sys.Recorder, _ string) {
		r.FailFn = func(c sys.Cmd) error {
			if c.Name == "chroot" && c.Args[len(c.Args)-1] == "netbird" {
				return errors.New("quarkos recipes: netbird: download failed")
			}
			return nil
		}
	})
	if err != nil {
		t.Fatalf("a failed recipe must not fail the installation: %v", err)
	}
	if count(r, "chroot ") != 3 {
		t.Errorf("all three must be tried: %d", count(r, "chroot "))
	}
	if len(res.SoftwareFailed) != 1 || res.SoftwareFailed[0] != "netbird" {
		t.Errorf("failed: %v", res.SoftwareFailed)
	}
	if count(r, "umount -R "+deploy+"/proc") != 1 {
		t.Error("the mounts must be undone")
	}
	if tgt, err := os.Readlink(filepath.Join(deploy, "etc/resolv.conf")); err != nil || tgt == "" {
		t.Errorf("resolv.conf link: %q %v", tgt, err)
	}
}

func TestMountsAreUndoneWhenPreparingFails(t *testing.T) {
	sw := answers.Software{Recipes: []string{"netbird"}}
	r, res, err, deploy, _ := softwareInstall(t, sw, func(r *sys.Recorder, _ string) {
		r.FailFn = func(c sys.Cmd) error {
			if c.Name == "mount" && len(c.Args) > 0 && c.Args[0] == "--bind" && strings.HasSuffix(c.Args[len(c.Args)-1], "/var") {
				return errors.New("mount: wrong fs type")
			}
			return nil
		}
	})
	if err != nil {
		t.Fatalf("must not fail the installation: %v", err)
	}
	if count(r, "chroot ") != 0 || len(res.SoftwareFailed) != 1 {
		t.Errorf("nothing runs in a chroot that is not ready: %v", res.SoftwareFailed)
	}
	for _, p := range []string{"proc", "sys", "dev"} {
		if count(r, "umount -R "+deploy+"/"+p) != 1 {
			t.Errorf("%s was mounted and must be unmounted", p)
		}
	}
}

func TestSoftwareStepInADryRun(t *testing.T) {
	var out []string
	a := good(t)
	a.Software = answers.Software{Recipes: []string{"1password-cli", "twingate"}, BraveExtensions: []string{"1password-cli"}}
	e := New(a, sys.Dry{Out: func(l string) { out = append(out, l) }}, Options{DryRun: true, Log: func(l string) { out = append(out, l) }})
	e.st.deploy = filepath.Join(t.TempDir(), "never-made")
	e.st.varDir = e.st.deploy + "-var"
	e.recipes(context.Background())
	all := strings.Join(out, "\n")
	for _, w := range []string{"would run: curl -fsS --max-time 10", "would run: mount --rbind /proc", "would run: chroot " + e.st.deploy + " /usr/bin/quarkos recipes install 1password-cli",
		"would run: chroot " + e.st.deploy + " /usr/bin/quarkos recipes extension 1password-cli on",
		"would run: chroot " + e.st.deploy + " /usr/bin/quarkos recipes install twingate", "would run: umount -R " + e.st.deploy + "/proc"} {
		if !strings.Contains(all, w) {
			t.Errorf("a dry run should say %q:\n%s", w, all)
		}
	}
	if _, err := os.Stat(e.st.deploy); err == nil {
		t.Error("a dry run must not create anything")
	}
	if len(e.st.recipesFailed) != 0 {
		t.Errorf("failed in a dry run: %v", e.st.recipesFailed)
	}
}

func TestProblemsNameBadSoftware(t *testing.T) {
	a := good(t)
	a.Software = answers.Software{Recipes: []string{"nope"}, BraveExtensions: []string{"netbird"}}
	p := New(a, &sys.Recorder{}, Options{DryRun: true, Zoneinfo: zoneinfo(t), KbdMap: "/nonexistent"}).Problems(context.Background())
	if len(p) != 2 || !strings.Contains(strings.Join(p, "\n"), `unknown recipe "nope"`) {
		t.Errorf("problems: %v", p)
	}
}
