package engine

import (
	"context"
	"crypto/rand"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"time"

	"quarkos/installer/internal/answers"
	"quarkos/installer/internal/sys"
)

// the content of every file the installer writes: plain functions, so a test can read them

type dnsServer struct{ addr, name string }

var dnsPresets = map[string][]string{
	"cloudflare": {"1.1.1.1#cloudflare-dns.com", "1.0.0.1#cloudflare-dns.com", "2606:4700:4700::1111#cloudflare-dns.com", "2606:4700:4700::1001#cloudflare-dns.com"},
	"quad9":      {"9.9.9.9#dns.quad9.net", "149.112.112.112#dns.quad9.net", "2620:fe::fe#dns.quad9.net", "2620:fe::9#dns.quad9.net"},
}

// resolvedServers is the drop-in that replaces the image's DNS servers; "" for the image's own
// choice (Cloudflare's family servers, then Quad9).
func resolvedServers(d answers.DNS) string {
	var l []string
	switch d.Preset {
	case "cloudflare", "quad9":
		l = dnsPresets[d.Preset]
	case "custom":
		l = d.Servers
	default:
		return ""
	}
	return "# written by the quarkos installer; the image's own servers are in /usr/lib/systemd/resolved.conf.d/20-quarkos-dot.conf\n[Resolve]\nDNS=\nDNS=" + strings.Join(l, " ") + "\n"
}

// resolvedMode is the same file quarkos system dns writes for "opportunistic"; strict is the
// image's default and needs no file.
func resolvedMode(d answers.DNS) string {
	if d.Mode == "opportunistic" {
		return "# written by quarkos system dns\n[Resolve]\nDNSOverTLS=opportunistic\n"
	}
	return ""
}

// chronyServers replaces the server lines of the image's chrony.conf. With one server minsources is
// lowered to 1 (chrony would never trust a single source otherwise).
func chronyServers(conf string, servers []string, nts bool) string {
	if len(servers) == 0 {
		return conf
	}
	opt := " iburst"
	if nts {
		opt += " nts"
	}
	var out []string
	placed := false
	for _, l := range strings.Split(conf, "\n") {
		t := strings.TrimSpace(l)
		switch {
		case strings.HasPrefix(t, "server ") || strings.HasPrefix(t, "pool "):
			if !placed {
				out = append(out, "# time servers chosen at installation")
				for _, s := range servers {
					out = append(out, "server "+s+opt)
				}
				placed = true
			}
		case strings.HasPrefix(t, "minsources"):
			n := 2
			if len(servers) < 2 {
				n = 1
			}
			out = append(out, fmt.Sprintf("minsources %d", n))
		default:
			out = append(out, l)
		}
	}
	return strings.Join(out, "\n")
}

func uuid4() string {
	var b [16]byte
	_, _ = rand.Read(b[:])
	b[6] = b[6]&0x0f | 0x40
	b[8] = b[8]&0x3f | 0x80
	return fmt.Sprintf("%x-%x-%x-%x-%x", b[0:4], b[4:6], b[6:8], b[8:10], b[10:])
}

// nmEscape keeps a value on one line of the keyfile.
func nmEscape(s string) string { return strings.NewReplacer("\n", " ", "\r", " ").Replace(s) }

// nmProfile returns the file name and content of the NetworkManager connection the answers ask for;
// "" when nothing has to be written.
func nmProfile(n answers.Network) (name, content string) {
	switch n.Mode {
	case "wifi":
		var sb strings.Builder
		fmt.Fprintf(&sb, "[connection]\nid=%s\nuuid=%s\ntype=wifi\nautoconnect=true\n\n[wifi]\nmode=infrastructure\nssid=%s\n", nmEscape(n.WifiSSID), uuid4(), nmEscape(n.WifiSSID))
		if n.WifiHidden {
			sb.WriteString("hidden=true\n")
		}
		fmt.Fprintf(&sb, "\n[wifi-security]\nkey-mgmt=wpa-psk\npsk=%s\n\n[ipv4]\nmethod=auto\n\n[ipv6]\naddr-gen-mode=default\nmethod=auto\n", nmEscape(n.WifiPassword))
		return safeName(n.WifiSSID) + ".nmconnection", sb.String()
	case "static":
		var sb strings.Builder
		fmt.Fprintf(&sb, "[connection]\nid=Wired (static)\nuuid=%s\ntype=ethernet\nautoconnect=true\n", uuid4())
		if n.Interface != "" {
			fmt.Fprintf(&sb, "interface-name=%s\n", n.Interface)
		}
		fmt.Fprintf(&sb, "\n[ethernet]\n\n[ipv4]\naddress1=%s,%s\nmethod=manual\n", n.Address, n.Gateway)
		if len(n.DNS) > 0 {
			var ips []string
			for _, d := range n.DNS {
				ip, _, _ := strings.Cut(d, "#")
				ips = append(ips, ip)
			}
			fmt.Fprintf(&sb, "dns=%s;\n", strings.Join(ips, ";"))
		}
		sb.WriteString("\n[ipv6]\naddr-gen-mode=default\nmethod=auto\n")
		return "wired-static.nmconnection", sb.String()
	}
	return "", ""
}

func safeName(s string) string {
	return strings.Map(func(r rune) rune {
		if r == '/' || r == 0 || r == '\\' {
			return '_'
		}
		return r
	}, s)
}

// kbdEntry reads the X11 side of a console keymap from systemd's kbd-model-map ("keymap layout
// model variant options").
func kbdEntry(mapFile, keymap string) (layout, variant, options string) {
	b, err := os.ReadFile(mapFile)
	if err != nil {
		return keymap, "", ""
	}
	for _, l := range strings.Split(string(b), "\n") {
		f := strings.Fields(l)
		if len(f) < 4 || strings.HasPrefix(l, "#") || f[0] != keymap {
			continue
		}
		layout = f[1]
		if f[3] != "-" {
			variant = f[3]
		}
		if len(f) > 4 && f[4] != "-" {
			options = f[4]
		}
		return
	}
	return keymap, "", ""
}

// keyboardEnv is /etc/quarkos/keyboard.conf: the variables sway and the greeter read
// (libxkbcommon's own XKB_DEFAULT_*). The format works as an EnvironmentFile= and can be sourced by
// sh.
func keyboardEnv(layout, variant, options string) string {
	s := "# written by the quarkos installer: the keyboard layout of the desktop (sway and the login screen read these)\nXKB_DEFAULT_LAYOUT=" + layout + "\n"
	if variant != "" {
		s += "XKB_DEFAULT_VARIANT=" + variant + "\n"
	}
	if options != "" {
		s += "XKB_DEFAULT_OPTIONS=" + options + "\n"
	}
	return s
}

// applying them to the installed system

type writer struct {
	e    *Engine
	root string // the deployment directory
}

func (w writer) put(rel string, content string, mode os.FileMode) error {
	p := filepath.Join(w.root, rel)
	if w.e.O.DryRun {
		w.e.log("would write %s (%d bytes)", p, len(content))
		return nil
	}
	if err := os.MkdirAll(filepath.Dir(p), 0o755); err != nil {
		return err
	}
	_ = os.Remove(p) // a symlink or a read-only file from the image must not be written through
	if err := os.WriteFile(p, []byte(content), mode); err != nil {
		return err
	}
	w.e.log("wrote %s", rel)
	return os.Chmod(p, mode)
}

func (e *Engine) configure(ctx context.Context) error {
	w := writer{e: e, root: e.st.deploy}
	a := e.A
	if err := w.put("etc/hostname", a.Host.Name+"\n", 0o644); err != nil {
		return err
	}
	// /etc/localtime is a link to the zone file under /usr, relative so it works inside and outside
	// the running system
	if !e.O.DryRun {
		lt := filepath.Join(e.st.deploy, "etc/localtime")
		_ = os.Remove(lt)
		if err := os.Symlink("../usr/share/zoneinfo/"+a.Locale.Timezone, lt); err != nil {
			return err
		}
	}
	if err := w.put("etc/vconsole.conf", "KEYMAP="+a.Locale.Keymap+"\n", 0o644); err != nil {
		return err
	}
	lay, variant, opts := kbdEntry(e.O.KbdMap, a.Locale.Keymap)
	if err := w.put("etc/quarkos/keyboard.conf", keyboardEnv(lay, variant, opts), 0o644); err != nil {
		return err
	}
	if s := resolvedServers(a.DNS); s != "" {
		if err := w.put("etc/systemd/resolved.conf.d/91-quarkos-servers.conf", s, 0o644); err != nil {
			return err
		}
	}
	if s := resolvedMode(a.DNS); s != "" {
		if err := w.put("etc/systemd/resolved.conf.d/90-quarkos-mode.conf", s, 0o644); err != nil {
			return err
		}
	}
	if len(a.Time.Servers) > 0 {
		cf := filepath.Join(e.st.deploy, "etc/chrony.conf")
		cur, err := os.ReadFile(cf)
		if err != nil && !e.O.DryRun {
			return fmt.Errorf("the image has no /etc/chrony.conf: %w", err)
		}
		if err := w.put("etc/chrony.conf", chronyServers(string(cur), a.Time.Servers, a.Time.NTS), 0o644); err != nil {
			return err
		}
	}
	if name, content := nmProfile(a.Network); name != "" {
		if err := w.put("etc/NetworkManager/system-connections/"+name, content, 0o600); err != nil {
			return err
		}
	}
	if err := e.account(ctx); err != nil {
		return err
	}
	// before the relabel, which labels everything the software wrote too
	e.recipes(ctx)
	e.grubTheme(ctx)
	return e.relabel(ctx)
}

// account makes the one user (uid 1000, administrator through the wheel group) and makes sure root
// cannot log in.
func (e *Engine) account(ctx context.Context) error {
	u, d := e.A.User.Name, e.st.deploy
	home := "/var/home/" + u
	if _, err := e.cmd(ctx, "useradd", "--root", d, "--uid", "1000", "--user-group", "--groups", "wheel", "--shell", "/usr/bin/zsh", "--no-create-home", "--home-dir", home, u); err != nil {
		return err
	}
	// The password becomes a hash here and goes into /etc/shadow directly. chpasswd would run the PAM
	// stack of an unbooted system (password quality checks included), which is not worth the trouble:
	// the rules were applied when the password was typed. The hash is SHA-512 crypt with many rounds;
	// the first time the account changes its password the system's own default (yescrypt) takes over.
	hash, err := e.hashPassword(ctx, e.A.User.Password)
	if err != nil {
		return err
	}
	if !e.O.DryRun {
		if err := setShadowHash(filepath.Join(d, "etc/shadow"), u, hash); err != nil {
			return err
		}
	}
	// root: no password and the account locked (the image ships it locked; this makes sure of it after
	// any change)
	if _, err := e.cmd(ctx, "usermod", "--root", d, "--lock", "root"); err != nil {
		return err
	}
	// the home folder lives in /var, which is the stateroot's var directory until the first boot
	// bind-mounts it
	h := filepath.Join(e.st.varDir, "home", u)
	if e.O.DryRun {
		e.log("would create %s from /etc/skel", h)
		return nil
	}
	if err := os.MkdirAll(h, 0o700); err != nil {
		return err
	}
	if _, err := e.cmd(ctx, "cp", "-a", "--no-preserve=ownership", filepath.Join(d, "etc/skel")+"/.", h); err != nil {
		return err
	}
	gid := 1000
	if g, ok := lookupGID(filepath.Join(d, "etc/passwd"), u); ok {
		gid = g
	}
	if _, err := e.cmd(ctx, "chown", "-R", fmt.Sprintf("1000:%d", gid), h); err != nil {
		return err
	}
	return os.Chmod(h, 0o700)
}

const shadowRounds = 200000

// hashPassword makes a SHA-512 crypt hash with a random salt by `openssl passwd -6`; the password
// is read from stdin, never put on a command line.
func (e *Engine) hashPassword(ctx context.Context, pw string) (string, error) {
	const alphabet = "./ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
	var raw [16]byte
	if _, err := rand.Read(raw[:]); err != nil {
		return "", err
	}
	salt := make([]byte, len(raw))
	for i, b := range raw {
		salt[i] = alphabet[int(b)%len(alphabet)]
	}
	out, err := e.run(ctx, sys.Cmd{Name: "openssl", Args: []string{"passwd", "-6", "-salt", fmt.Sprintf("rounds=%d$%s", shadowRounds, salt), "-stdin"}, Stdin: pw + "\n", Secret: true})
	if err != nil {
		return "", err
	}
	h := strings.TrimSpace(out)
	if !strings.HasPrefix(h, "$6$") && !e.O.DryRun && !e.O.SkipHostChecks {
		return "", fmt.Errorf("openssl returned something that is not a SHA-512 hash")
	}
	return h, nil
}

// setShadowHash puts the hash into the password field of the user's line in an /etc/shadow file,
// keeping every other field and the file's mode.
func setShadowHash(path, user, hash string) error {
	st, err := os.Stat(path)
	if err != nil {
		return err
	}
	b, err := os.ReadFile(path)
	if err != nil {
		return err
	}
	lines := strings.Split(string(b), "\n")
	found := false
	for i, l := range lines {
		f := strings.Split(l, ":")
		if len(f) >= 9 && f[0] == user {
			f[1] = hash
			f[2] = fmt.Sprint(time.Now().Unix() / 86400) // the day of the last change
			lines[i] = strings.Join(f, ":")
			found = true
		}
	}
	if !found {
		return fmt.Errorf("%s has no entry for %s", path, user)
	}
	return os.WriteFile(path, []byte(strings.Join(lines, "\n")), st.Mode().Perm())
}

func lookupGID(passwd, user string) (int, bool) {
	b, err := os.ReadFile(passwd)
	if err != nil {
		return 0, false
	}
	for _, l := range strings.Split(string(b), "\n") {
		f := strings.Split(l, ":")
		if len(f) > 3 && f[0] == user {
			var g int
			if _, err := fmt.Sscanf(f[3], "%d", &g); err == nil {
				return g, true
			}
		}
	}
	return 0, false
}

// policyFile returns the newest binary policy of the installed system
// (etc/selinux/targeted/policy/policy.NN), "" when there is none.
func policyFile(deploy string) string {
	m, _ := filepath.Glob(filepath.Join(deploy, "etc/selinux/targeted/policy/policy.*"))
	best, bestN := "", -1
	for _, f := range m {
		var n int
		if _, err := fmt.Sscanf(filepath.Base(f), "policy.%d", &n); err == nil && n > bestN {
			best, bestN = f, n
		}
	}
	return best
}

// relabel gives what the installer wrote the SELinux labels the image's policy says: files made
// from a live environment have none, and the first login would fail under enforcing mode. setfiles
// checks every context against the policy it is told (-c): the image's own, because the policy
// loaded in the live environment does not know the types the image adds (usbguard and others).
func (e *Engine) relabel(ctx context.Context) error {
	fc := filepath.Join(e.st.deploy, "etc/selinux/targeted/contexts/files/file_contexts")
	if _, err := os.Stat(fc); err != nil {
		if e.O.DryRun {
			e.log("would relabel /etc and /var/home")
			return nil
		}
		e.log("no SELinux file contexts in the image; not relabelling")
		return nil
	}
	check := []string{}
	if p := policyFile(e.st.deploy); p != "" {
		check = []string{"-c", p}
	}
	e.st.setfilesCheck = check
	args := append(append([]string{"-F"}, check...), "-r", e.st.deploy, fc, e.st.deploy+"/etc")
	if _, err := e.cmd(ctx, "setfiles", args...); err != nil {
		return err
	}
	// var is the stateroot's: "-r <stateroot>" makes <stateroot>/var/home count as /var/home. All of
	// var, not just the home folders: at this point it holds only the empty skeleton, and the first
	// boot starts journald (which makes /var/log/journal) before anything has given /var its labels.
	args = append(append([]string{"-F"}, check...), "-r", e.st.stateroot, fc, e.st.varDir)
	if _, err := e.cmd(ctx, "setfiles", args...); err != nil {
		return err
	}
	return e.labelBootMountpoints(ctx)
}

// labelBootMountpoints labels /boot/efi, the folder the EFI partition is mounted on. It is a folder
// of the /boot file system, made by this installer, and while the EFI partition is mounted over it
// nothing can reach it: a bind mount of /boot alone (not of what is mounted below it) shows the
// folder itself.
// Without this it has no label, and on the installed system systemd-logind is refused when it looks
// at it (an error at every boot and an SELinux denial).
// Best effort: a failure here leaves a harmless warning, never a failed install.
func (e *Engine) labelBootMountpoints(ctx context.Context) error {
	if e.O.DryRun {
		e.log("would label /boot/efi")
		return nil
	}
	tmp, err := os.MkdirTemp("", "quarkos-boot-")
	if err != nil {
		e.log("could not label /boot/efi: %v", err)
		return nil
	}
	defer os.Remove(tmp)
	if _, err := e.cmd(ctx, "mount", "--bind", e.st.target+"/boot", tmp); err != nil {
		e.log("could not label /boot/efi: %v", err)
		return nil
	}
	defer e.cmd(ctx, "umount", tmp)
	if _, err := e.cmd(ctx, "chcon", "system_u:object_r:boot_t:s0", filepath.Join(tmp, "efi")); err != nil {
		e.log("could not label /boot/efi: %v", err)
	}
	return nil
}

// grubTheme puts the image's GRUB theme on the new /boot, so the first boot already has it (the
// image's quarkos-grub-theme.service keeps it the same after that). The script is the image's own,
// run on the new disk. Best effort: without the theme GRUB shows its plain menu.
func (e *Engine) grubTheme(ctx context.Context) {
	script := filepath.Join(e.st.deploy, "usr/libexec/quarkos/quarkos-grub-theme")
	if _, err := os.Stat(script); err != nil && !e.O.DryRun {
		e.log("the image has no GRUB theme; leaving GRUB plain")
		return
	}
	if _, err := e.cmd(ctx, "sh", script, e.st.target+"/boot", e.st.deploy); err != nil {
		e.log("could not install the GRUB theme: %v", err)
	}
}
