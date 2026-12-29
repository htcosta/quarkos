package engine

import (
	"context"
	"os"
	"path/filepath"
	"strings"

	"quarkos/installer/internal/answers"
	"quarkos/installer/internal/sys"
)

// networkProbe is the address the installer asks for before it tries to install software: a short
// HTTPS request proves name lookup, routing and TLS in one go. The recipes download from their
// vendors, so no other address says more.
const networkProbe = "https://proton.me"

// recipesTool is the front door of the installed system; its "recipes" area installs the recipes.
const recipesTool = "/usr/bin/quarkos"

// SoftwareMessages says, in plain words, which of the chosen software was not installed and how to
// install it later, the programs first. Empty when everything chosen was installed (or nothing
// was chosen).
func (r Result) SoftwareMessages() []string {
	var out []string
	for _, n := range r.SoftwareFailed {
		title := n
		if rc, ok := answers.FindRecipe(n); ok {
			title = rc.Title
		}
		out = append(out, title+" could not be installed (no network?). Install it later: quarkos recipes install "+n)
	}
	for _, n := range r.ExtensionsFailed {
		title := n
		if rc, ok := answers.FindRecipe(n); ok {
			title = rc.ExtensionTitle()
		}
		out = append(out, "The "+title+" could not be turned on. Turn it on later: quarkos recipes extension "+n+" on")
	}
	return out
}

// chosenRecipes returns the recipes of the answers in the order of the table.
func chosenRecipes(s answers.Software) []answers.Recipe {
	var l []answers.Recipe
	for _, r := range answers.Recipes {
		if s.Has(r.Name) {
			l = append(l, r)
		}
	}
	return l
}

// chosenExtensions returns the recipes whose Brave extension was chosen, in the order of the table.
func chosenExtensions(s answers.Software) []answers.Recipe {
	var l []answers.Recipe
	for _, r := range answers.Recipes {
		if r.Extension && s.WantsExtension(r.Name) {
			l = append(l, r)
		}
	}
	return l
}

// recipes installs the software the person chose into the new system with quarkos recipes, run in
// a chroot of the deployment. A Brave extension is turned on by itself: it needs no network here
// (Brave downloads it) and no program. It never fails the installation: the system is complete
// without the software, which can be installed later, so whatever goes wrong is logged and
// remembered for the last page.
func (e *Engine) recipes(ctx context.Context) {
	programs := chosenRecipes(e.A.Software)
	extensions := chosenExtensions(e.A.Software)
	if len(programs) == 0 && len(extensions) == 0 {
		return
	}
	failPrograms := func(l []answers.Recipe) {
		for _, r := range l {
			e.st.recipesFailed = append(e.st.recipesFailed, r.Name)
		}
	}
	failExtensions := func(l []answers.Recipe) {
		for _, r := range l {
			e.st.extensionsFailed = append(e.st.extensionsFailed, r.Name)
		}
	}
	e.log("optional software: %s", softwareList(e.A.Software))
	if len(programs) > 0 {
		if _, err := e.cmd(ctx, "curl", "-fsS", "--max-time", "10", "-o", "/dev/null", networkProbe); err != nil {
			e.log("optional software skipped: no network (%v)", err)
			failPrograms(programs)
			programs = nil
		}
	}
	if len(programs) == 0 && len(extensions) == 0 {
		return
	}
	undo, err := e.enterDeployment(ctx)
	defer undo()
	if err != nil {
		e.log("optional software skipped: the installed system could not be prepared (%v)", err)
		failExtensions(extensions)
		failPrograms(programs)
		return
	}
	// the tool must not touch systemd of a system that is not running: it only writes the files
	// that its units are generated from at the first boot
	tool := func(args ...string) error {
		args = append([]string{e.st.deploy, recipesTool, "recipes"}, args...)
		_, err := e.run(ctx, sys.Cmd{Name: "chroot", Args: args, Env: []string{"QUARKOS_RECIPES_NO_SYSTEMCTL=1"}})
		return err
	}
	for i, r := range extensions {
		if ctx.Err() != nil {
			failExtensions(extensions[i:])
			failPrograms(programs)
			return
		}
		if err := tool("extension", r.Name, "on"); err != nil {
			e.log("optional software: the %s was not turned on: %v", r.ExtensionTitle(), err)
			failExtensions(extensions[i : i+1])
		}
	}
	for i, r := range programs {
		if ctx.Err() != nil {
			failPrograms(programs[i:])
			return
		}
		if err := tool("install", r.Name); err != nil {
			e.log("optional software: %s was not installed: %v", r.Name, err)
			failPrograms(programs[i : i+1])
		}
	}
}

// enterDeployment makes the deployment usable as a chroot: /proc, /sys and /dev of the live system,
// the stateroot's var as /var (where the recipes keep what they install and where it has to stay),
// a scratch /tmp in memory and the live system's resolv.conf. The returned function undoes all of
// it and is safe to call even when an error is returned.
func (e *Engine) enterDeployment(ctx context.Context) (undo func(), err error) {
	d := e.st.deploy
	var mounted []string
	var restore []func()
	undo = func() {
		// a cancelled installation must still unmount
		ctx := context.WithoutCancel(ctx)
		for i := len(restore) - 1; i >= 0; i-- {
			restore[i]()
		}
		for i := len(mounted) - 1; i >= 0; i-- {
			if _, err := e.cmd(ctx, "umount", "-R", mounted[i]); err != nil {
				e.cmd(ctx, "umount", "-R", "-l", mounted[i])
			}
		}
	}
	mount := func(args ...string) error {
		_, err := e.cmd(ctx, "mount", args...)
		return err
	}
	for _, p := range []string{"proc", "sys", "dev"} {
		to := filepath.Join(d, p)
		if err := e.mkdir(to); err != nil {
			return undo, err
		}
		// rslave: what the chroot mounts or unmounts below these never shows in the live system
		if err := mount("--rbind", "/"+p, to); err != nil {
			return undo, err
		}
		mounted = append(mounted, to)
		if err := mount("--make-rslave", to); err != nil {
			return undo, err
		}
	}
	for _, m := range []struct{ from, to string }{{e.st.varDir, "var"}, {"", "tmp"}} {
		to := filepath.Join(d, m.to)
		if err := e.mkdir(to); err != nil {
			return undo, err
		}
		args := []string{"--bind", m.from, to}
		if m.from == "" {
			args = []string{"-t", "tmpfs", "tmpfs", to}
		}
		if err := mount(args...); err != nil {
			return undo, err
		}
		mounted = append(mounted, to)
	}
	back, err := e.putResolvConf()
	if back != nil {
		restore = append(restore, back)
	}
	return undo, err
}

func (e *Engine) mkdir(p string) error {
	if e.O.DryRun {
		return nil
	}
	return os.MkdirAll(p, 0o755)
}

// putResolvConf gives the chroot the live system's name servers, and returns the function that puts
// back what was there (usually a link to the resolver's file, which exists only on a running
// system). A live system without a resolv.conf is not an error: the network check came first and
// said the network works.
func (e *Engine) putResolvConf() (restore func(), err error) {
	dst := filepath.Join(e.st.deploy, "etc/resolv.conf")
	if e.O.DryRun {
		e.log("would copy %s to %s", e.O.ResolvConf, dst)
		return nil, nil
	}
	b, rerr := os.ReadFile(e.O.ResolvConf)
	if rerr != nil {
		e.log("no %s to copy into the new system: %v", e.O.ResolvConf, rerr)
		return nil, nil
	}
	var oldLink string
	var oldData []byte
	var oldMode os.FileMode
	st, lerr := os.Lstat(dst)
	switch {
	case lerr != nil:
	case st.Mode()&os.ModeSymlink != 0:
		if oldLink, err = os.Readlink(dst); err != nil {
			return nil, err
		}
	default:
		if oldData, err = os.ReadFile(dst); err != nil {
			return nil, err
		}
		oldMode = st.Mode().Perm()
	}
	if err := os.Remove(dst); err != nil && lerr == nil {
		return nil, err
	}
	if err := os.WriteFile(dst, b, 0o644); err != nil {
		return nil, err
	}
	return func() {
		var perr error
		_ = os.Remove(dst)
		switch {
		case oldLink != "":
			perr = os.Symlink(oldLink, dst)
		case lerr == nil:
			perr = os.WriteFile(dst, oldData, oldMode)
		}
		if perr != nil {
			e.log("warning: could not put back %s: %v", dst, perr)
		}
	}, nil
}

// softwareList is the chosen software for the log, with the extensions.
func softwareList(s answers.Software) string {
	var l []string
	for _, r := range chosenRecipes(s) {
		l = append(l, r.Name)
	}
	for _, r := range chosenExtensions(s) {
		l = append(l, r.Name+" (Brave extension)")
	}
	return strings.Join(l, ", ")
}
