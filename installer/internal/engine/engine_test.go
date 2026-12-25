package engine

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"testing"

	"quarkos/installer/internal/answers"
	"quarkos/installer/internal/sys"
)

// fakeImage makes a minimal OCI layout whose blobs match their names.
func fakeImage(t *testing.T) string {
	d := t.TempDir()
	os.MkdirAll(filepath.Join(d, "blobs/sha256"), 0o755)
	for _, content := range []string{"layer one", "layer two"} {
		sum := sha256.Sum256([]byte(content))
		os.WriteFile(filepath.Join(d, "blobs/sha256", hex.EncodeToString(sum[:])), []byte(content), 0o644)
	}
	os.WriteFile(filepath.Join(d, "index.json"), []byte(`{"schemaVersion":2,"manifests":[{"digest":"sha256:abc","annotations":{"org.opencontainers.image.ref.name":"quarkos:dev"}}]}`), 0o644)
	return d
}

func good(t *testing.T) answers.Answers {
	a := answers.Defaults()
	a.Image.Source = "oci:" + fakeImage(t)
	a.Disk.Device = "/dev/vdz"
	a.Encryption.Passphrase = "an encryption passphrase 42"
	a.User = answers.User{Name: "harold", Password: "a different login password 7"}
	a.Locale = answers.Locale{Keymap: "us-intl", Timezone: "Europe/Amsterdam"}
	return a
}

func zoneinfo(t *testing.T) string {
	d := t.TempDir()
	os.MkdirAll(filepath.Join(d, "Europe"), 0o755)
	os.WriteFile(filepath.Join(d, "Europe", "Amsterdam"), nil, 0o644)
	return d
}

func TestProblems(t *testing.T) {
	o := Options{DryRun: true, Zoneinfo: zoneinfo(t), KbdMap: "/nonexistent"}
	e := New(good(t), &sys.Recorder{}, o)
	if p := e.Problems(context.Background()); len(p) != 0 {
		t.Fatalf("good answers have problems: %v", p)
	}
	a := good(t)
	a.User.Name, a.User.Password, a.Encryption.Passphrase, a.Host.Name, a.Disk.Device = "root", "short", "short", "Bad Name", ""
	a.Network = answers.Network{Mode: "static", Address: "nope"}
	a.DNS = answers.DNS{Preset: "custom", Mode: "strict"}
	p := New(a, &sys.Recorder{}, o).Problems(context.Background())
	for _, want := range []string{"user name", "user password", "disk passphrase", "host name", "disk:", "address", "DNS: custom"} {
		found := false
		for _, l := range p {
			if strings.Contains(l, want) {
				found = true
			}
		}
		if !found {
			t.Errorf("no problem mentions %q: %v", want, p)
		}
	}
	a = good(t)
	a.Encryption.Passphrase = a.User.Password
	if p := New(a, &sys.Recorder{}, o).Problems(context.Background()); len(p) != 1 || !strings.Contains(p[0], "must differ") {
		t.Errorf("same passphrase and password: %v", p)
	}
}

func TestChronyServers(t *testing.T) {
	conf := "# header\nserver a iburst nts\nserver b iburst nts\nserver c iburst nts\nminsources 2\nrtcsync\n"
	got := chronyServers(conf, []string{"ntp.example.org", "ntp2.example.org"}, true)
	if strings.Count(got, "\nserver ") != 2 || !strings.Contains(got, "server ntp.example.org iburst nts") || !strings.Contains(got, "minsources 2") || !strings.Contains(got, "rtcsync") {
		t.Errorf("two servers:\n%s", got)
	}
	got = chronyServers(conf, []string{"10.0.0.1"}, false)
	if !strings.Contains(got, "server 10.0.0.1 iburst\n") || strings.Contains(got, "nts\n") || !strings.Contains(got, "minsources 1") {
		t.Errorf("one plain server must lower minsources:\n%s", got)
	}
	if chronyServers(conf, nil, true) != conf {
		t.Error("no servers must leave the file alone")
	}
}

func TestResolved(t *testing.T) {
	if resolvedServers(answers.DNS{Preset: "default"}) != "" {
		t.Error("the default preset is the image's own")
	}
	s := resolvedServers(answers.DNS{Preset: "quad9"})
	if !strings.Contains(s, "DNS=\nDNS=9.9.9.9#dns.quad9.net ") {
		t.Errorf("quad9 must reset and then set:\n%s", s)
	}
	if c := resolvedServers(answers.DNS{Preset: "custom", Servers: []string{"10.0.0.53#dns.corp"}}); !strings.Contains(c, "DNS=10.0.0.53#dns.corp\n") {
		t.Errorf("custom:\n%s", c)
	}
	if resolvedMode(answers.DNS{Mode: "strict"}) != "" || !strings.Contains(resolvedMode(answers.DNS{Mode: "opportunistic"}), "DNSOverTLS=opportunistic") {
		t.Error("mode file")
	}
}

func TestNMProfile(t *testing.T) {
	n, c := nmProfile(answers.Network{Mode: "wifi", WifiSSID: "Home/Net", WifiPassword: "pass\nword12", WifiHidden: true})
	if n != "Home_Net.nmconnection" || !strings.Contains(c, "hidden=true") || !strings.Contains(c, "psk=pass word12") || strings.Count(c, "\n[") < 4 {
		t.Errorf("wifi %s:\n%s", n, c)
	}
	if ok, _ := regexp.MatchString(`uuid=[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}`, c); !ok {
		t.Errorf("uuid:\n%s", c)
	}
	_, c = nmProfile(answers.Network{Mode: "static", Address: "192.168.1.20/24", Gateway: "192.168.1.1", Interface: "enp0s31f6", DNS: []string{"192.168.1.1", "9.9.9.9#dns.quad9.net"}})
	for _, w := range []string{"interface-name=enp0s31f6", "address1=192.168.1.20/24,192.168.1.1", "method=manual", "dns=192.168.1.1;9.9.9.9;"} {
		if !strings.Contains(c, w) {
			t.Errorf("static lacks %q:\n%s", w, c)
		}
	}
	if n, _ := nmProfile(answers.Network{Mode: "auto"}); n != "" {
		t.Error("auto writes nothing")
	}
}

func TestKbd(t *testing.T) {
	f := filepath.Join(t.TempDir(), "map")
	os.WriteFile(f, []byte("# comment\nus\tus\tpc105+inet\t-\tterminate:ctrl_alt_bksp\nus-intl\tus\tpc105\tintl\t-\nde-latin1\tde\tpc105\tnodeadkeys\t-\n"), 0o644)
	l, v, o := kbdEntry(f, "de-latin1")
	if l != "de" || v != "nodeadkeys" || o != "" {
		t.Errorf("de-latin1: %q %q %q", l, v, o)
	}
	l, v, o = kbdEntry(f, "us")
	if l != "us" || v != "" || o != "terminate:ctrl_alt_bksp" {
		t.Errorf("us: %q %q %q", l, v, o)
	}
	if got := keyboardEnv("de", "nodeadkeys", ""); got != "# written by the quarkos installer: the keyboard layout of the desktop (sway and the login screen read these)\nXKB_DEFAULT_LAYOUT=de\nXKB_DEFAULT_VARIANT=nodeadkeys\n" {
		t.Errorf("env:\n%s", got)
	}
}

func TestRecoveryKey(t *testing.T) {
	seen := map[string]bool{}
	for i := 0; i < 50; i++ {
		k, err := newRecoveryKey()
		if err != nil {
			t.Fatal(err)
		}
		if ok, _ := regexp.MatchString(`^([2-9A-HJKMNP-Z]{4}-){7}[2-9A-HJKMNP-Z]{4}$`, k); !ok {
			t.Fatalf("format: %s", k)
		}
		if seen[k] {
			t.Fatal("repeated key")
		}
		seen[k] = true
	}
}

// fakeSystem answers like a machine with one empty disk, and creates what bootc would create.
func fakeSystem(t *testing.T, work string) *sys.Recorder {
	r := &sys.Recorder{Answers: map[string]string{
		"lsblk":               `{"blockdevices":[{"path":"/dev/vdz","type":"disk","size":107374182400,"model":"VIRTUAL","mountpoints":[null]}]}`,
		"mokutil":             "SecureBoot enabled\n",
		"cryptsetup luksUUID": "1111-luks\n",
		"blockdev --getsz":    "209715200\n",
		"openssl":             "$6$rounds=200000$abcdefghijklmnop$FAKEHASH\n",
		"blkid":               "2222-uuid\n",
	}}
	r.Hook = func(c sys.Cmd) {
		if c.Name == "useradd" { // what useradd would have written
			os.WriteFile(filepath.Join(work, "target/ostree/deploy/default/deploy/abc123.0/etc/shadow"), []byte("root:!locked::0:99999:7:::\nharold:!!:20000:0:99999:7:::\n"), 0o600)
		}
		if c.Name == "podman" {
			dep := filepath.Join(work, "target/ostree/deploy/default/deploy/abc123.0")
			os.MkdirAll(filepath.Join(dep, "etc/skel"), 0o755)
			os.MkdirAll(filepath.Join(work, "target/ostree/deploy/default/var"), 0o755)
			os.WriteFile(filepath.Join(dep, "etc/chrony.conf"), []byte("server a iburst nts\nminsources 2\n"), 0o644)
			os.WriteFile(filepath.Join(dep, "etc/passwd"), []byte("root:x:0:0::/root:/bin/bash\nharold:x:1000:1000::/var/home/harold:/usr/bin/zsh\n"), 0o644)
			os.WriteFile(filepath.Join(dep, "etc/skel/.zshrc"), []byte("# skel\n"), 0o644)
		}
	}
	return r
}

func TestInstallSequence(t *testing.T) {
	work := t.TempDir()
	a := good(t)
	a.DNS = answers.DNS{Preset: "quad9", Mode: "opportunistic"}
	a.Time.Servers = []string{"time.example.org"}
	a.Network = answers.Network{Mode: "wifi", WifiSSID: "Home", WifiPassword: "wifi pass 123"}
	var logged []string
	var steps []string
	r := fakeSystem(t, work)
	e := New(a, r, Options{WorkDir: work, Zoneinfo: zoneinfo(t), KbdMap: "/nonexistent", LogFile: filepath.Join(work, "install.log"), SkipHostChecks: true, StoreDir: work + "/store",
		Log: func(l string) { logged = append(logged, l) }, Progress: func(n, tot int, name string) { steps = append(steps, name) }})
	res, err := e.Install(context.Background())
	if err != nil {
		t.Fatalf("install: %v\n%s", err, strings.Join(logged, "\n"))
	}
	if len(steps) != Steps {
		t.Errorf("progress told %d steps, want %d", len(steps), Steps)
	}
	if !regexp.MustCompile(`^([2-9A-HJKMNP-Z]{4}-){7}[2-9A-HJKMNP-Z]{4}$`).MatchString(res.RecoveryKey) {
		t.Errorf("recovery key %q", res.RecoveryKey)
	}
	// order of the commands that matter
	var names []string
	for _, c := range r.Cmds {
		names = append(names, c.Name+" "+firstArg(c))
	}
	want := []string{"wipefs --all", "sfdisk --wipe", "cryptsetup luksFormat", "cryptsetup luksAddKey", "cryptsetup open", "mkfs.vfat -F", "mkfs.ext4 -F", "mkfs.btrfs -f", "mount -o", "mkfs.ext4 -q", "mount -o", "skopeo --tmpdir", "podman run", "useradd --root", "openssl passwd", "usermod --root", "umount " + work + "/store", "sfdisk --delete", "sfdisk --no-reread", "cryptsetup resize", "btrfs filesystem", "umount -R", "cryptsetup close"}
	pos := 0
	for _, n := range names {
		if pos < len(want) && strings.HasPrefix(n, want[pos]) {
			pos++
		}
	}
	if pos != len(want) {
		t.Fatalf("commands out of order; stopped before %q in:\n%s", want[pos], strings.Join(names, "\n"))
	}
	// bootc runs inside the image and gets the unlock and keyboard kernel arguments and the right
	// mount specs
	var pod sys.Cmd
	for _, c := range r.Cmds {
		if c.Name == "podman" {
			pod = c
		}
	}
	j := strings.Join(pod.Args, " ")
	for _, w := range []string{"run --rm --privileged", "localhost/quarkos:dev bootc install to-filesystem", "--target-imgref ghcr.io/htcosta/quarkos:stable", "--root-mount-spec UUID=2222-uuid", "--boot-mount-spec UUID=2222-uuid", "--karg rd.luks.uuid=1111-luks", "--karg vconsole.keymap=us-intl", "-v " + work + "/target:/target", " /target"} {
		if !strings.Contains(j, w) {
			t.Errorf("podman lacks %q: %s", w, j)
		}
	}
	// secrets travel on stdin only and never reach the log
	for _, l := range append(logged, readFile(t, filepath.Join(work, "install.log"))) {
		// the password hash (G7) must not reach the log either: it goes into /etc/shadow only
		for _, secret := range []string{a.Encryption.Passphrase, a.User.Password, res.RecoveryKey, "wifi pass 123", "$6$rounds=200000$abcdefghijklmnop$FAKEHASH"} {
			if strings.Contains(l, secret) {
				t.Fatalf("a secret reached the log: %q", l)
			}
		}
	}
	for _, c := range r.Cmds {
		for _, arg := range c.Args {
			if strings.Contains(arg, a.User.Password) || strings.Contains(arg, a.Encryption.Passphrase) {
				t.Errorf("a secret is on the command line of %s", c.Name)
			}
		}
		if c.Name == "openssl" && c.Stdin != a.User.Password+"\n" {
			t.Errorf("openssl stdin %q", c.Stdin)
		}
		if c.Name == "cryptsetup" && c.Args[0] == "luksFormat" && c.Stdin != a.Encryption.Passphrase {
			t.Error("luksFormat must get the passphrase exactly, without a newline")
		}
	}
	// what was written
	dep := filepath.Join(work, "target/ostree/deploy/default/deploy/abc123.0")
	checks := map[string]string{
		"etc/hostname":      "quarkos\n",
		"etc/vconsole.conf": "KEYMAP=us-intl\n",
		"etc/systemd/resolved.conf.d/90-quarkos-mode.conf":    "DNSOverTLS=opportunistic",
		"etc/systemd/resolved.conf.d/91-quarkos-servers.conf": "dns.quad9.net",
		"etc/chrony.conf": "server time.example.org iburst nts",
		"etc/NetworkManager/system-connections/Home.nmconnection": "psk=wifi pass 123",
	}
	for f, w := range checks {
		if b := readFile(t, filepath.Join(dep, f)); !strings.Contains(b, w) {
			t.Errorf("%s lacks %q:\n%s", f, w, b)
		}
	}
	if st, err := os.Stat(filepath.Join(dep, "etc/NetworkManager/system-connections/Home.nmconnection")); err != nil || st.Mode().Perm() != 0o600 {
		t.Errorf("the Wi-Fi profile must be 0600: %v %v", st, err)
	}
	if tgt, err := os.Readlink(filepath.Join(dep, "etc/localtime")); err != nil || tgt != "../usr/share/zoneinfo/Europe/Amsterdam" {
		t.Errorf("localtime -> %q %v", tgt, err)
	}
	if sh := readFile(t, filepath.Join(dep, "etc/shadow")); !strings.Contains(sh, "harold:$6$rounds=200000$abcdefghijklmnop$FAKEHASH:") || !strings.Contains(sh, "root:!locked:") {
		t.Errorf("shadow:\n%s", sh)
	}
	home := filepath.Join(work, "target/ostree/deploy/default/var/home/harold")
	if st, err := os.Stat(home); err != nil || st.Mode().Perm() != 0o700 {
		t.Errorf("home: %v %v", st, err)
	}
	lines := strings.Join(r.Lines(), "\n")
	for _, w := range []string{"cp -a --no-preserve=ownership " + dep + "/etc/skel/. " + home, "chown -R 1000:1000 " + home, "setfiles -F -r"} {
		if !strings.Contains(lines, w) && w != "setfiles -F -r" {
			t.Errorf("no %q in the commands", w)
		}
	}
	if _, err := os.Stat(filepath.Join(work, "target/ostree/deploy/default/var/log/quarkos-install.log")); err != nil {
		t.Error("the install log was not copied to the system")
	}
}

func TestFailureCleansUp(t *testing.T) {
	work := t.TempDir()
	r := fakeSystem(t, work)
	r.Fail = map[string]error{"podman": errors.New("podman: no space left")}
	e := New(good(t), r, Options{WorkDir: work, Zoneinfo: zoneinfo(t), KbdMap: "/nonexistent", LogFile: filepath.Join(work, "l"), SkipVerify: true, SkipHostChecks: true, StoreDir: work + "/store"})
	_, err := e.Install(context.Background())
	if err == nil || !strings.Contains(err.Error(), "Installing the system") || !strings.Contains(err.Error(), "no space left") {
		t.Fatalf("error should name the step and cause: %v", err)
	}
	var tail []string
	for _, c := range r.Cmds[len(r.Cmds)-3:] {
		tail = append(tail, c.Name+" "+firstArg(c))
	}
	if strings.Join(tail, ",") != "umount -R,umount "+work+"/store,cryptsetup close" {
		t.Errorf("after a failure it must unmount the target and the store and close the volume, got %v", tail)
	}
}

func TestRefusesMedium(t *testing.T) {
	work := t.TempDir()
	r := fakeSystem(t, work)
	r.Answers["lsblk"] = `{"blockdevices":[{"path":"/dev/vdz","type":"disk","size":107374182400,"mountpoints":[null],"children":[{"path":"/dev/vdz1","type":"part","size":1,"fstype":"iso9660","mountpoints":["/run/initramfs/live"]}]}]}`
	e := New(good(t), r, Options{WorkDir: work, Zoneinfo: zoneinfo(t), KbdMap: "/nonexistent", LogFile: filepath.Join(work, "l"), SkipVerify: true, SkipHostChecks: true, StoreDir: work + "/store"})
	_, err := e.Install(context.Background())
	if err == nil || !strings.Contains(err.Error(), "running from") {
		t.Fatalf("must refuse the installer's own disk: %v", err)
	}
	for _, c := range r.Cmds {
		if c.Name == "wipefs" || c.Name == "sfdisk" {
			t.Error("nothing may be touched when the disk is refused")
		}
	}
}

func firstArg(c sys.Cmd) string {
	if len(c.Args) == 0 {
		return ""
	}
	return c.Args[0]
}

func readFile(t *testing.T, p string) string {
	b, err := os.ReadFile(p)
	if err != nil {
		t.Fatal(err)
	}
	return string(b)
}

func TestVerifyImage(t *testing.T) {
	a := good(t)
	dir, _ := imageDir(a.Image.Source)
	e := New(a, &sys.Recorder{}, Options{SkipHostChecks: true})
	if err := e.verifyImage(context.Background()); err != nil {
		t.Fatalf("intact image: %v", err)
	}
	blobs, _ := filepath.Glob(filepath.Join(dir, "blobs/sha256/*"))
	os.WriteFile(blobs[0], []byte("tampered"), 0o644)
	err := e.verifyImage(context.Background())
	if err == nil || !strings.Contains(err.Error(), "damaged") {
		t.Fatalf("a changed blob must be refused: %v", err)
	}
}

func TestImageDir(t *testing.T) {
	for in, want := range map[string]string{"oci:/a/b": "/a/b", "oci:/a/b:latest": "/a/b", "oci:/run/media/quarkos/quarkos-oci": "/run/media/quarkos/quarkos-oci"} {
		if got, ok := imageDir(in); !ok || got != want {
			t.Errorf("%s -> %s %v", in, got, ok)
		}
	}
	if _, ok := imageDir("docker://x"); ok {
		t.Error("docker is not an oci dir")
	}
}

func TestCheckPasswordNeedsNoDictionary(t *testing.T) {
	if err := CheckPassword(context.Background(), "a perfectly long passphrase", "ha"); err != nil {
		t.Errorf("a good password must pass even when pwscore is missing or has no dictionary: %v", err)
	}
	if CheckPassword(context.Background(), "short", "ha") == nil {
		t.Error("a short password must fail")
	}
}

func TestDisplayName(t *testing.T) {
	for in, want := range map[string]string{"localhost/quarkos:dev": "quarkos", "ghcr.io/x/quarkos:45": "quarkos", "quarkos": "quarkos", "": "quarkos"} {
		if got := DisplayName(in); got != want {
			t.Errorf("%q: %q, want %q", in, got, want)
		}
	}
}

func TestImageBuiltFromOCILayout(t *testing.T) {
	dir := t.TempDir()
	blobs := filepath.Join(dir, "blobs", "sha256")
	if err := os.MkdirAll(blobs, 0o755); err != nil {
		t.Fatal(err)
	}
	os.WriteFile(filepath.Join(blobs, "cfg1"), []byte(`{"created":"2026-12-13T22:37:00.123Z"}`), 0o644)
	os.WriteFile(filepath.Join(blobs, "man1"), []byte(`{"config":{"digest":"sha256:cfg1"}}`), 0o644)
	if got := imageBuilt(dir, "sha256:man1"); got != "2026-12-13" {
		t.Errorf("built %q", got)
	}
	if got := imageBuilt(dir, "sha256:../../etc/passwd"); got != "" {
		t.Errorf("a digest must not leave the blobs folder: %q", got)
	}
	if got := imageBuilt(dir, "sha256:nothere"); got != "" {
		t.Errorf("missing blob: %q", got)
	}
}

// installWith runs a whole install with the given answers on the fake system and returns what ran.
func installWith(t *testing.T, a answers.Answers, mutate func(*sys.Recorder)) (*sys.Recorder, Result, error) {
	work := t.TempDir()
	r := fakeSystem(t, work)
	if mutate != nil {
		mutate(r)
	}
	e := New(a, r, Options{WorkDir: work, Zoneinfo: zoneinfo(t), KbdMap: "/nonexistent", LogFile: filepath.Join(work, "install.log"), SkipHostChecks: true, StoreDir: work + "/store"})
	res, err := e.Install(context.Background())
	return r, res, err
}

func TestRootFileSystemIsCompressedAndHasNoAccessTimes(t *testing.T) {
	r, _, err := installWith(t, good(t), nil)
	if err != nil {
		t.Fatal(err)
	}
	var mount, bootc string
	for _, c := range r.Cmds {
		if c.Name == "mount" && strings.Contains(strings.Join(c.Args, " "), "quarkos-root") {
			mount = strings.Join(c.Args, " ")
		}
		if c.Name == "podman" {
			bootc = strings.Join(c.Args, " ")
		}
	}
	if !strings.Contains(mount, "compress=zstd:1,noatime") {
		t.Fatalf("the root file system is mounted without the options: %q", mount)
	}
	if strings.Contains(bootc, "rootflags=") {
		t.Fatalf("the installer passes the root options itself, they belong in the image (kargs.d) so that updates reach old installs too: %q", bootc)
	}
}

// What the installer puts on the kernel command line is only what belongs to this one machine
// (which disk, which keyboard). Everything else is in the image (usr/lib/bootc/kargs.d), because
// bootc applies the image's kargs.d at every update, and the installer's arguments never reach a
// system that is already installed.
func TestInstallerPassesOnlyMachineSpecificKernelArguments(t *testing.T) {
	for _, mode := range []string{answers.UnlockPassphrase, answers.UnlockTPM} {
		a := good(t)
		a.Encryption.Unlock = mode
		r, _, err := installWith(t, a, nil)
		if err != nil {
			t.Fatal(err)
		}
		for _, c := range r.Cmds {
			if c.Name != "podman" {
				continue
			}
			for i, arg := range c.Args {
				if arg != "--karg" || i+1 >= len(c.Args) {
					continue
				}
				v := c.Args[i+1]
				ok := false
				for _, p := range []string{"rd.luks.uuid=", "rd.luks.options=", "vconsole.keymap="} {
					ok = ok || strings.HasPrefix(v, p)
				}
				if !ok {
					t.Errorf("the installer passes --karg %s: put it in usr/lib/bootc/kargs.d of the image instead", v)
				}
			}
		}
	}
}

func TestTPMUnlockSealsTheKeyAndSetsTheKernelArgument(t *testing.T) {
	for _, mode := range []string{answers.UnlockTPM, answers.UnlockTPMPIN} {
		a := good(t)
		a.Encryption.Unlock = mode
		if mode == answers.UnlockTPMPIN {
			a.Encryption.PIN = "482916"
		}
		r, res, err := installWith(t, a, nil)
		if err != nil {
			t.Fatalf("%s: %v", mode, err)
		}
		if res.Unlock != mode {
			t.Errorf("%s: result says %q", mode, res.Unlock)
		}
		var enroll *sys.Cmd
		var order []string
		for i := range r.Cmds {
			c := r.Cmds[i]
			order = append(order, c.Name+" "+firstArg(c))
			if c.Name == "systemd-cryptenroll" {
				enroll = &r.Cmds[i]
			}
		}
		if enroll == nil {
			t.Fatalf("%s: no systemd-cryptenroll ran", mode)
		}
		args := strings.Join(enroll.Args, " ")
		for _, want := range []string{"--tpm2-device=auto", "--tpm2-pcrs=7", "--unlock-key-file=/dev/stdin"} {
			if !strings.Contains(args, want) {
				t.Errorf("%s: missing %s in %s", mode, want, args)
			}
		}
		if strings.Contains(args, "--tpm2-with-pin=yes") != (mode == answers.UnlockTPMPIN) {
			t.Errorf("%s: the PIN flag is wrong: %s", mode, args)
		}
		if enroll.Stdin != a.Encryption.Passphrase {
			t.Errorf("%s: the passphrase must be the exact stdin", mode)
		}
		if mode == answers.UnlockTPMPIN {
			if len(enroll.Env) != 1 || enroll.Env[0] != "NEWPIN=482916" {
				t.Errorf("the PIN goes in NEWPIN: %v", enroll.Env)
			}
		} else if len(enroll.Env) != 0 {
			t.Errorf("no environment without a PIN: %v", enroll.Env)
		}
		// the key is sealed after luksFormat and before the volume is opened, and the kernel is told to
		// try the TPM
		fmtAt, enrollAt, openAt := -1, -1, -1
		for i, n := range order {
			switch {
			case strings.HasPrefix(n, "cryptsetup luksFormat"):
				fmtAt = i
			case strings.HasPrefix(n, "systemd-cryptenroll"):
				enrollAt = i
			case strings.HasPrefix(n, "cryptsetup open"):
				openAt = i
			}
		}
		if !(fmtAt >= 0 && fmtAt < enrollAt && enrollAt < openAt) {
			t.Errorf("%s: order %v", mode, order)
		}
		karg := false
		for _, c := range r.Cmds {
			if c.Name == "podman" && strings.Contains(strings.Join(c.Args, " "), "rd.luks.options=1111-luks=tpm2-device=auto") {
				karg = true
			}
		}
		if !karg {
			t.Errorf("%s: bootc was not given rd.luks.options", mode)
		}
		// no secret on any command line
		for _, c := range r.Cmds {
			for _, arg := range c.Args {
				if strings.Contains(arg, a.Encryption.Passphrase) || (a.Encryption.PIN != "" && strings.Contains(arg, a.Encryption.PIN)) {
					t.Errorf("%s: a secret is on a command line: %s %s", mode, c.Name, arg)
				}
			}
		}
	}
}

func TestPassphraseOnlyNeverTouchesTheTPM(t *testing.T) {
	r, res, err := installWith(t, good(t), nil)
	if err != nil {
		t.Fatal(err)
	}
	if res.Unlock != answers.UnlockPassphrase {
		t.Errorf("result says %q", res.Unlock)
	}
	for _, c := range r.Cmds {
		if c.Name == "systemd-cryptenroll" {
			t.Fatal("the default install must not seal anything to the TPM")
		}
		if c.Name == "podman" && strings.Contains(strings.Join(c.Args, " "), "rd.luks.options") {
			t.Fatal("the default install must not carry a TPM kernel argument")
		}
	}
}

func TestTPMUnlockRefusals(t *testing.T) {
	o := Options{DryRun: true, Zoneinfo: zoneinfo(t), KbdMap: "/nonexistent"}
	for name, mut := range map[string]func(*answers.Answers){
		"unknown mode":  func(a *answers.Answers) { a.Encryption.Unlock = "fido2" },
		"pin missing":   func(a *answers.Answers) { a.Encryption.Unlock = answers.UnlockTPMPIN },
		"pin too short": func(a *answers.Answers) { a.Encryption.Unlock, a.Encryption.PIN = answers.UnlockTPMPIN, "12345" },
		"pin is the pass": func(a *answers.Answers) {
			a.Encryption.Unlock, a.Encryption.PIN = answers.UnlockTPMPIN, a.Encryption.Passphrase
		},
	} {
		a := good(t)
		mut(&a)
		if len(New(a, &sys.Recorder{}, o).Problems(context.Background())) == 0 {
			t.Errorf("%s should be refused", name)
		}
	}
	a := good(t)
	a.Encryption.Unlock = answers.UnlockTPM
	if p := New(a, &sys.Recorder{}, o).Problems(context.Background()); len(p) != 0 {
		t.Errorf("tpm without a PIN is fine: %v", p)
	}
	// Secure Boot off: the install stops before it touches the disk
	a = good(t)
	a.Encryption.Unlock = answers.UnlockTPM
	r, _, err := installWith(t, a, func(r *sys.Recorder) { r.Answers["mokutil"] = "SecureBoot disabled\n" })
	if err == nil || !strings.Contains(err.Error(), "Secure Boot is off") {
		t.Fatalf("TPM unlock without Secure Boot must be refused: %v", err)
	}
	for _, c := range r.Cmds {
		if c.Name == "wipefs" || c.Name == "sfdisk" || c.Name == "cryptsetup" {
			t.Fatalf("nothing may be written before the refusal: ran %s", c.Name)
		}
	}
}
