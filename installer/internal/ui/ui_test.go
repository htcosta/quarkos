package ui

import (
	"context"
	"fmt"
	"os"
	"strings"
	"testing"
	"time"

	tea "github.com/charmbracelet/bubbletea"

	"quarkos/installer/internal/answers"
)

// drive feeds one message to the model and then runs the commands that come back (with a short
// timeout, so the clock tick that never ends is dropped), feeding their results in as well. It is
// what the Bubble Tea runtime does, in one goroutine.
func drive(t *testing.T, m tea.Model, msg tea.Msg) tea.Model {
	t.Helper()
	m, cmd := m.Update(msg)
	return runCmd(t, m, cmd, 0)
}

func runCmd(t *testing.T, m tea.Model, cmd tea.Cmd, depth int) tea.Model {
	if cmd == nil || depth > 12 {
		return m
	}
	ch := make(chan tea.Msg, 1)
	go func() { ch <- cmd() }()
	select {
	case r := <-ch:
		switch v := r.(type) {
		case nil:
		case tea.BatchMsg:
			for _, c := range v {
				m = runCmd(t, m, c, depth+1)
			}
		case tickMsg:
		default:
			var c tea.Cmd
			m, c = m.Update(r)
			m = runCmd(t, m, c, depth+1)
		}
	case <-time.After(60 * time.Millisecond):
	}
	return m
}

func key(t *testing.T, m tea.Model, k string) tea.Model {
	t.Helper()
	var msg tea.KeyMsg
	switch k {
	case "enter":
		msg = tea.KeyMsg{Type: tea.KeyEnter}
	case "esc":
		msg = tea.KeyMsg{Type: tea.KeyEsc}
	case "down":
		msg = tea.KeyMsg{Type: tea.KeyDown}
	case "up":
		msg = tea.KeyMsg{Type: tea.KeyUp}
	case "backspace":
		msg = tea.KeyMsg{Type: tea.KeyBackspace}
	default:
		msg = tea.KeyMsg{Type: tea.KeyRunes, Runes: []rune(k)}
	}
	return drive(t, m, msg)
}

func typ(t *testing.T, m tea.Model, s string) tea.Model {
	for _, r := range s {
		m = key(t, m, string(r))
	}
	return m
}

func screen(m tea.Model) string { return m.View() }

func want(t *testing.T, m tea.Model, sub string) {
	t.Helper()
	// QUARKOS_DUMP=1 go test -run TestWholeFlow -v: print every screen the flow shows
	if os.Getenv("QUARKOS_DUMP") != "" {
		fmt.Println(screen(m) + "\n" + strings.Repeat("=", 100))
	}
	if !strings.Contains(screen(m), sub) {
		t.Fatalf("the screen should show %q:\n%s", sub, screen(m))
	}
}

func newModel(t *testing.T, fb *Fake) (tea.Model, *model) {
	t.Helper()
	m := New(context.Background(), fb, answers.Defaults())
	w, h := 100, 36
	// for example 80x25: the same flow on another console
	if sz := os.Getenv("QUARKOS_SIZE"); sz != "" {
		fmt.Sscanf(sz, "%dx%d", &w, &h)
	}
	m, _ = m.Update(tea.WindowSizeMsg{Width: w, Height: h})
	m = runCmd(t, m, m.Init(), 0)
	return m, m.(*model)
}

func TestWholeFlow(t *testing.T) {
	fb := &Fake{}
	m, mm := newModel(t, fb)
	want(t, m, "Welcome to quarkos")
	if strings.Contains(screen(m), "step ") {
		t.Fatal("the welcome page is not a step")
	}
	m = key(t, m, "enter")
	want(t, m, "step 1 of 11")

	// keyboard: filter, choose, try it, confirm
	want(t, m, "Keyboard layout")
	m = typ(t, m, "german")
	m = key(t, m, "enter")
	want(t, m, "Try the keys")
	if len(fb.Applied) != 1 || fb.Applied[0] != "de" {
		t.Fatalf("the layout must be loaded into the console as soon as it is chosen: %v", fb.Applied)
	}
	m = key(t, m, "enter")

	// disk: the installer's own disk and the disk in use are not offered or cannot be taken
	want(t, m, "nvme0n1")
	if strings.Contains(screen(m), "Installer stick") {
		t.Fatal("the installer medium must not be listed")
	}
	m = key(t, m, "enter")
	if mm.a.Disk.Device != "/dev/nvme0n1" {
		t.Fatalf("disk %q", mm.a.Disk.Device)
	}

	// account: a weak password is refused with the reason, a good one passes
	want(t, m, "Your account")
	m = typ(t, m, "ha")
	m = key(t, m, "enter")
	m = typ(t, m, "short")
	m = key(t, m, "enter")
	want(t, m, "too short")
	for i := 0; i < 5; i++ {
		m = key(t, m, "backspace")
	}
	m = typ(t, m, "my password is long")
	m = key(t, m, "enter")
	want(t, m, "dictionary")
	for i := 0; i < 19; i++ {
		m = key(t, m, "backspace")
	}
	m = typ(t, m, "a sturdy login phrase 7")
	m = key(t, m, "enter")
	m = typ(t, m, "a sturdy login phrase 8")
	m = key(t, m, "enter")
	want(t, m, "not the same")
	m = key(t, m, "backspace")
	m = typ(t, m, "7")
	m = key(t, m, "enter")
	if mm.a.User.Name != "ha" || mm.a.User.Password != "a sturdy login phrase 7" {
		t.Fatalf("account: %+v", mm.a.User)
	}

	// encryption: with a TPM 2.0 and Secure Boot the unlock is chosen first; the first choice is the
	// passphrase
	want(t, m, "Unlock the disk with")
	m = key(t, m, "enter")
	if mm.a.Encryption.Unlock != answers.UnlockPassphrase {
		t.Fatalf("the first choice is the passphrase: %q", mm.a.Encryption.Unlock)
	}
	// the passphrase may not equal the login password
	want(t, m, "Disk passphrase")
	m = typ(t, m, "a sturdy login phrase 7")
	m = key(t, m, "enter")
	want(t, m, "must differ")
	for i := 0; i < 23; i++ {
		m = key(t, m, "backspace")
	}
	m = typ(t, m, "another long passphrase 99")
	m = key(t, m, "enter")
	m = typ(t, m, "another long passphrase 99")
	m = key(t, m, "enter")
	want(t, m, "Make a recovery key")
	m = key(t, m, "y")

	// host name
	want(t, m, "Name of this computer")
	for i := 0; i < 7; i++ {
		m = key(t, m, "backspace")
	}
	m = typ(t, m, "Bad Name")
	m = key(t, m, "enter")
	want(t, m, "lower-case")
	for i := 0; i < 8; i++ {
		m = key(t, m, "backspace")
	}
	m = typ(t, m, "x1carbon")
	m = key(t, m, "enter")

	// time zone
	want(t, m, "Time zone")
	m = typ(t, m, "amsterd")
	m = key(t, m, "enter")

	// network: wrong Wi-Fi password first, then the right one
	want(t, m, "Wired network")
	m = key(t, m, "down")
	m = key(t, m, "enter")
	want(t, m, "HomeNet")
	m = key(t, m, "enter")
	want(t, m, "Wi-Fi password")
	m = typ(t, m, "wrongpass")
	m = key(t, m, "enter")
	want(t, m, "wrong password")
	m = key(t, m, "enter")
	m = typ(t, m, "rightpass1")
	m = key(t, m, "enter")

	// dns: quad9, opportunistic
	want(t, m, "DNS servers")
	m = key(t, m, "down")
	m = key(t, m, "down")
	m = key(t, m, "enter")
	want(t, m, "DNS protection")
	m = key(t, m, "down")
	m = key(t, m, "enter")

	// time servers: custom, plain NTP
	want(t, m, "Time servers")
	m = key(t, m, "down")
	m = key(t, m, "enter")
	m = typ(t, m, "ntp.example.org 10.0.0.1")
	m = key(t, m, "enter")
	want(t, m, "Use NTS")
	m = key(t, m, "n")

	// software: optional; two recipes and the extension of one of them
	want(t, m, "Software")
	want(t, m, "optional")
	want(t, m, "quarkos recipes install NAME")
	m = key(t, m, " ") // 1Password CLI
	m = key(t, m, "down")
	m = key(t, m, "down")
	m = key(t, m, "down")
	m = key(t, m, "down")
	m = key(t, m, " ") // NetBird
	m = key(t, m, "enter")
	want(t, m, "Brave extensions")
	want(t, m, "[ ] 1Password ")
	if strings.Contains(screen(m), "1Password CLI") {
		t.Fatalf("the extension question names the extension, not the CLI:\n%s", screen(m))
	}
	if strings.Contains(screen(m), "NetBird") {
		t.Fatal("only the password managers are asked about an extension")
	}
	m = key(t, m, " ")
	m = key(t, m, "enter")

	// summary needs the disk name
	want(t, m, "Summary")
	want(t, m, "1Password CLI + Brave extension, NetBird")
	want(t, m, "x1carbon")
	want(t, m, "Everything on /dev/nvme0n1 is erased")
	m = typ(t, m, "sda")
	m = key(t, m, "enter")
	want(t, m, "not the disk name")
	for i := 0; i < 3; i++ {
		m = key(t, m, "backspace")
	}
	m = typ(t, m, "nvme0n1")
	m = key(t, m, "enter")
	m = runCmd(t, m, func() tea.Msg { time.Sleep(50 * time.Millisecond); return nil }, 0)
	for i := 0; i < 20 && mm.pages[mm.cur].name() != "done"; i++ {
		m = drive(t, m, tickMsg{})
		m = runCmd(t, m, mm.pages[pageIndex(mm, "install")].(*installPage).wait(), 0)
	}
	want(t, m, "quarkos is installed")
	want(t, m, "6C5V-DKH7")
	a := mm.a
	switch {
	case a.Locale.Keymap != "de" || a.Locale.Timezone != "Europe/Amsterdam" || a.Host.Name != "x1carbon":
		t.Errorf("locale/host: %+v %+v", a.Locale, a.Host)
	case a.Network.Mode != "wifi" || a.Network.WifiSSID != "HomeNet" || a.Network.WifiPassword != "rightpass1":
		t.Errorf("network: %+v", a.Network)
	case a.DNS.Preset != "quad9" || a.DNS.Mode != "opportunistic":
		t.Errorf("dns: %+v", a.DNS)
	case len(a.Time.Servers) != 2 || a.Time.NTS:
		t.Errorf("time: %+v", a.Time)
	case len(a.Software.Recipes) != 2 || a.Software.Recipes[0] != "1password-cli" || a.Software.Recipes[1] != "netbird" ||
		len(a.Software.BraveExtensions) != 1 || a.Software.BraveExtensions[0] != "1password-cli":
		t.Errorf("software: %+v", a.Software)
	case !a.Encryption.RecoveryKey || a.Encryption.Passphrase != "another long passphrase 99":
		t.Errorf("encryption")
	}
	if fb.Installed == nil || fb.Installed.Disk.Device != "/dev/nvme0n1" {
		t.Fatal("the install was not started with the answers")
	}
	m = key(t, m, "enter")
	if Exit(m) != "reboot" {
		t.Errorf("exit %q", Exit(m))
	}
}

// pageIndex is the position of the page with that name.
func pageIndex(m *model, name string) int {
	for i, p := range m.pages {
		if p.name() == name {
			return i
		}
	}
	panic("no page " + name)
}

func TestInstallFailureCanRetry(t *testing.T) {
	fb := &Fake{FailAt: 6}
	m, mm := newModel(t, fb)
	mm.a.Disk.Device = "/dev/nvme0n1"
	mm.a.User = answers.User{Name: "ha", Password: "x"}
	ip := pageIndex(mm, "install")
	mm.cur = ip
	m = runCmd(t, m, mm.pages[ip].enter(mm), 0)
	for i := 0; i < 40 && mm.pages[ip].(*installPage).err == nil; i++ {
		m = runCmd(t, m, mm.pages[ip].(*installPage).wait(), 0)
	}
	want(t, m, "The installation failed")
	want(t, m, "No space left")
	want(t, m, "left as it was")
	m = key(t, m, "l")
	// the log lines of the failure panel do not fit on a small console
	if os.Getenv("QUARKOS_SIZE") == "" {
		want(t, m, "bootc install to-filesystem")
	}
	m = key(t, m, "r")
	for i := 0; i < 60 && mm.pages[mm.cur].name() != "done"; i++ {
		m = runCmd(t, m, mm.pages[ip].(*installPage).wait(), 0)
	}
	if mm.pages[mm.cur].name() != "done" {
		t.Fatalf("the retry should have finished the install:\n%s", screen(m))
	}
}

func TestQuitAsksFirst(t *testing.T) {
	m, _ := newModel(t, &Fake{})
	m = drive(t, m, tea.KeyMsg{Type: tea.KeyCtrlC})
	want(t, m, "Quit the installer?")
	m = key(t, m, "x")
	want(t, m, "Welcome to quarkos")
}

func TestStaticNetworkAndBack(t *testing.T) {
	m, mm := newModel(t, &Fake{})
	mm.cur = pageIndex(mm, "network")
	m = runCmd(t, m, mm.pages[mm.cur].enter(mm), 0)
	m = key(t, m, "down")
	m = key(t, m, "down")
	m = key(t, m, "enter")
	want(t, m, "fixed address")
	m = key(t, m, "enter") // interface: empty is fine
	m = typ(t, m, "192.168.1.20/24")
	m = key(t, m, "enter")
	m = typ(t, m, "10.0.0.1")
	m = key(t, m, "enter")
	want(t, m, "not inside")
	for i := 0; i < 8; i++ {
		m = key(t, m, "backspace")
	}
	m = typ(t, m, "192.168.1.1")
	m = key(t, m, "enter")
	m = typ(t, m, "192.168.1.1 9.9.9.9#dns.quad9.net")
	m = key(t, m, "enter")
	if mm.a.Network.Mode != "static" || mm.a.Network.Address != "192.168.1.20/24" || len(mm.a.Network.DNS) != 2 {
		t.Fatalf("static: %+v", mm.a.Network)
	}
	if mm.pages[mm.cur].name() != "dns" {
		t.Fatalf("on %s", mm.pages[mm.cur].name())
	}
}

func TestOpenNetworkRefused(t *testing.T) {
	m, mm := newModel(t, &Fake{})
	mm.cur = pageIndex(mm, "network")
	m = runCmd(t, m, mm.pages[mm.cur].enter(mm), 0)
	m = key(t, m, "down")
	m = key(t, m, "enter")
	m = key(t, m, "down") // Cafe Free (open)
	m = key(t, m, "enter")
	want(t, m, "open (no password)")
	m = key(t, m, "s") // must not be possible to keep an open network
	want(t, m, "open (no password)")
}

func TestDonePageOffersOnlyRestartAndPowerOff(t *testing.T) {
	for k, want := range map[string]string{"enter": "reboot", "r": "reboot", "p": "poweroff"} {
		m, mm := newModel(t, &Fake{})
		for i, p := range mm.pages {
			if p.name() == "done" {
				mm.cur = i
			}
		}
		m = key(t, m, k)
		if Exit(m) != want {
			t.Errorf("key %q: exit %q, want %q", k, Exit(m), want)
		}
	}
	m, mm := newModel(t, &Fake{})
	for i, p := range mm.pages {
		if p.name() == "done" {
			mm.cur = i
		}
	}
	m = key(t, m, "s")
	if Exit(m) != "" {
		t.Errorf("there is no way to a shell from the last page, got %q", Exit(m))
	}
}

// The "again" fields say at every key whether the two texts are the same, and an error disappears
// when the text it was about is edited.
func TestPasswordMatchFeedbackIsLive(t *testing.T) {
	m, _ := newModel(t, &Fake{})
	m = key(t, m, "enter") // welcome
	m = key(t, m, "enter") // keyboard: filter empty, choose the first
	m = key(t, m, "enter") // try the keys
	m = key(t, m, "enter") // disk
	want(t, m, "Your account")
	m = typ(t, m, "ha")
	m = key(t, m, "enter")
	m = typ(t, m, "a sturdy login phrase 7")
	m = key(t, m, "enter")
	// second field: nothing yet, then "so far", then the same, then not the same, then the same again
	m = typ(t, m, "a sturdy")
	want(t, m, "the same so far")
	m = typ(t, m, " login phrase 7")
	want(t, m, "the two passwords are the same")
	m = typ(t, m, "x")
	want(t, m, "the two passwords are not the same")
	m = key(t, m, "backspace")
	want(t, m, "the two passwords are the same")
	if strings.Contains(screen(m), "not the same") {
		t.Fatal("the message must follow the text: it is the same now")
	}
	// Enter on a mismatch shows the error, and editing removes it at once
	m = typ(t, m, "y")
	m = key(t, m, "enter")
	want(t, m, "not the same")
	m = key(t, m, "backspace")
	if strings.Contains(screen(m), "not the same") {
		t.Fatal("a stale error stayed on the screen after the text was edited")
	}
	want(t, m, "the two passwords are the same")
}

// The block grows with a large console and keeps its smallest size on a middling one.
func TestBlockGrowsWithTheConsole(t *testing.T) {
	for _, c := range []struct{ w, h, bw, bh int }{
		{80, 25, 80, 25},
		{100, 36, 100, 36},
		{160, 48, 106, 36},
		{180, 56, 120, 37},
		{240, 67, 150, 44},
		{320, 100, 150, 46},
	} {
		m := &model{w: c.w, h: c.h}
		if bw, bh := m.blockSize(); bw != c.bw || bh != c.bh {
			t.Errorf("%dx%d: a block of %dx%d, want %dx%d", c.w, c.h, bw, bh, c.bw, c.bh)
		}
	}
}

// On a roomy console the page is a block in the middle of the screen; on a small
// one it fills the screen and the steps become a strip.
func TestPageIsABlockInTheMiddleOfARoomyScreen(t *testing.T) {
	m := New(context.Background(), &Fake{}, answers.Defaults())
	m, _ = m.Update(tea.WindowSizeMsg{Width: 160, Height: 48})
	m = runCmd(t, m, m.Init(), 0)
	lines := strings.Split(screen(m), "\n")
	if len(lines) != 48 {
		t.Fatalf("the view must be exactly the screen height: %d lines", len(lines))
	}
	first, last := -1, -1
	for i, l := range lines {
		if strings.TrimSpace(l) != "" {
			if first < 0 {
				first = i
			}
			last = i
		}
	}
	if first < 5 || first > 7 || last < 40 || last > 42 || first-(47-last) > 1 || (47-last)-first > 1 {
		t.Fatalf("the block is not centred vertically: it spans lines %d to %d of 48", first, last)
	}
	if last-first+1 != 36 {
		t.Fatalf("the block is %d lines high, want 36", last-first+1)
	}
	l := lines[first]
	left := len(l) - len(strings.TrimLeft(l, " "))
	if left < 27 || left > 29 {
		t.Fatalf("the block is not centred horizontally: %d cells at the left, want 28", left)
	}
	if !strings.Contains(screen(m), "steps") || !strings.Contains(screen(m), "[ ] Keyboard") {
		t.Fatal("a wide console shows the steps on the left")
	}
	// a small console: no steps panel, a one-line strip, nothing taller than the screen
	m2 := New(context.Background(), &Fake{}, answers.Defaults())
	m2, _ = m2.Update(tea.WindowSizeMsg{Width: 80, Height: 25})
	m2 = runCmd(t, m2, m2.Init(), 0)
	m2 = key(t, m2, "enter")
	out := screen(m2)
	if strings.Contains(out, "steps") {
		t.Fatal("an 80x25 console has no steps panel")
	}
	if n := len(strings.Split(out, "\n")); n > 25 {
		t.Fatalf("the view is %d lines on a 25 line console", n)
	}
	if !strings.Contains(out, "> Keyboard") {
		t.Fatal("the strip of steps shows the current one")
	}
}

// toEncryption walks the flow to the encryption page.
func toEncryption(t *testing.T, fb *Fake) (tea.Model, *model) {
	m, mm := newModel(t, fb)
	m = key(t, m, "enter") // welcome
	m = key(t, m, "enter") // keyboard
	m = key(t, m, "enter") // keyboard test
	m = key(t, m, "enter") // disk
	m = typ(t, m, "ha")
	m = key(t, m, "enter")
	m = typ(t, m, "a sturdy login phrase 7")
	m = key(t, m, "enter")
	m = typ(t, m, "a sturdy login phrase 7")
	m = key(t, m, "enter")
	return m, mm
}

func TestEncryptionOffersTheTPMOnlyWhenThereIsOne(t *testing.T) {
	m, mm := toEncryption(t, &Fake{NoTPM: true})
	want(t, m, "Disk passphrase")
	// on a small console the extra panel does not fit and is cut off
	if os.Getenv("QUARKOS_SIZE") == "" {
		want(t, m, "not offered")
	}
	if strings.Contains(screen(m), "Unlock the disk with") {
		t.Fatal("without a TPM 2.0 there is no choice to make")
	}
	m = typ(t, m, "another long passphrase 99")
	m = key(t, m, "enter")
	m = typ(t, m, "another long passphrase 99")
	m = key(t, m, "enter")
	want(t, m, "Make a recovery key")
	if mm.a.Encryption.Unlock != "" && mm.a.Encryption.Unlock != answers.UnlockPassphrase {
		t.Fatalf("no TPM, no TPM mode: %q", mm.a.Encryption.Unlock)
	}
}

func TestEncryptionTPMWithPINAsksForTheRecoveryPassphraseThenThePIN(t *testing.T) {
	m, mm := toEncryption(t, &Fake{})
	want(t, m, "Unlock the disk with")
	want(t, m, "takes the computer")
	m = key(t, m, "down") // the TPM and a PIN
	m = key(t, m, "enter")
	if mm.a.Encryption.Unlock != answers.UnlockTPMPIN {
		t.Fatalf("unlock %q", mm.a.Encryption.Unlock)
	}
	want(t, m, "Recovery passphrase")
	m = typ(t, m, "another long passphrase 99")
	m = key(t, m, "enter")
	m = typ(t, m, "another long passphrase 99")
	m = key(t, m, "enter")
	want(t, m, "The PIN is typed")
	// a short PIN, the passphrase as PIN and a mismatch are refused; a good one goes on to the
	// recovery key
	m = typ(t, m, "1234")
	m = key(t, m, "enter")
	want(t, m, "too short")
	m = typ(t, m, "56")
	m = key(t, m, "enter")
	m = typ(t, m, "123457")
	m = key(t, m, "enter")
	want(t, m, "not the same")
	m = key(t, m, "backspace")
	m = typ(t, m, "6")
	m = key(t, m, "enter")
	want(t, m, "Make a recovery key")
	if mm.a.Encryption.PIN != "123456" || mm.a.Encryption.Passphrase != "another long passphrase 99" {
		t.Fatalf("pin %q passphrase %q", mm.a.Encryption.PIN, mm.a.Encryption.Passphrase)
	}
	// esc goes back one stage at a time: recovery key, PIN, passphrase, the choice
	m = key(t, m, "esc")
	want(t, m, "The PIN is typed")
	m = key(t, m, "esc")
	want(t, m, "Recovery passphrase")
	m = key(t, m, "esc")
	want(t, m, "Unlock the disk with")
}

func TestEncryptionTPMAloneHasNoPIN(t *testing.T) {
	m, mm := toEncryption(t, &Fake{})
	m = key(t, m, "down")
	m = key(t, m, "down") // the TPM alone
	m = key(t, m, "enter")
	if mm.a.Encryption.Unlock != answers.UnlockTPM {
		t.Fatalf("unlock %q", mm.a.Encryption.Unlock)
	}
	m = typ(t, m, "another long passphrase 99")
	m = key(t, m, "enter")
	m = typ(t, m, "another long passphrase 99")
	m = key(t, m, "enter")
	want(t, m, "Make a recovery key")
	if mm.a.Encryption.PIN != "" {
		t.Fatal("no PIN with the TPM alone")
	}
}

// toSoftware puts the model on the software page.
func toSoftware(t *testing.T, fb *Fake) (tea.Model, *model) {
	m, mm := newModel(t, fb)
	mm.cur = pageIndex(mm, "software")
	m = runCmd(t, m, mm.pages[mm.cur].enter(mm), 0)
	return m, mm
}

func TestSoftwareCanBeSkippedWithNothingTicked(t *testing.T) {
	m, mm := toSoftware(t, &Fake{})
	want(t, m, "Software")
	m = key(t, m, "enter") // no programs
	want(t, m, "Brave extensions")
	m = key(t, m, "enter") // no extensions
	if mm.pages[mm.cur].name() != "summary" {
		t.Fatalf("nothing ticked must go straight on, on %s", mm.pages[mm.cur].name())
	}
	if len(mm.a.Software.Recipes) != 0 || len(mm.a.Software.BraveExtensions) != 0 {
		t.Errorf("software: %+v", mm.a.Software)
	}
	for _, l := range mm.a.Summary() {
		if strings.HasPrefix(l, "software") {
			t.Errorf("no software line when nothing is chosen: %q", l)
		}
	}
}

func TestSoftwareOffersEveryExtensionWithoutItsProgram(t *testing.T) {
	m, mm := toSoftware(t, &Fake{})
	for i := 0; i < 4; i++ { // past the password managers, to NetBird
		m = key(t, m, "down")
	}
	m = key(t, m, " ")
	m = key(t, m, "enter")
	for _, w := range []string{"Brave extensions", "[ ] 1Password ", "[ ] Bitwarden ", "[ ] Proton Pass "} {
		want(t, m, w)
	}
	if n := strings.Count(screen(m), "[ ] 1Password"); n != 1 {
		t.Fatalf("the app and the CLI share one extension, offered %d times:\n%s", n, screen(m))
	}
	m = key(t, m, "down")
	m = key(t, m, " ") // Bitwarden
	m = key(t, m, "enter")
	if mm.pages[mm.cur].name() != "summary" {
		t.Fatalf("on %s", mm.pages[mm.cur].name())
	}
	if got := mm.a.Software.Summary(); got != "Bitwarden Brave extension, NetBird" {
		t.Errorf("software: %q", got)
	}
	if p := mm.a.Software.Problems(); len(p) != 0 {
		t.Errorf("problems: %v", p)
	}
}

func TestSoftwareBackKeepsTheChoice(t *testing.T) {
	m, mm := toSoftware(t, &Fake{})
	m = key(t, m, "down")
	m = key(t, m, "down")
	m = key(t, m, " ") // Bitwarden CLI
	m = key(t, m, "enter")
	want(t, m, "Brave extensions")
	m = key(t, m, " ")
	m = key(t, m, "esc") // back to the first question, nothing lost
	want(t, m, "Software")
	if !strings.Contains(screen(m), "[x] Bitwarden CLI") {
		t.Fatalf("the tick must stay:\n%s", screen(m))
	}
	m = key(t, m, "enter")
	m = key(t, m, "enter")
	if got := strings.Join(mm.a.Software.BraveExtensions, ","); got != "" {
		t.Errorf("the extension was not ticked the second time: %q", got)
	}
	m = key(t, m, "esc") // from the summary back to the software page
	want(t, m, "Software")
	m = key(t, m, "esc") // and one more back to the time servers
	if mm.pages[mm.cur].name() != "time servers" {
		t.Errorf("esc on the first question goes to the page before: %s", mm.pages[mm.cur].name())
	}
}

func TestSoftwareWithoutNetworkIsReportedOnTheLastPage(t *testing.T) {
	for _, c := range []struct {
		recipes []string
		wants   []string
	}{
		{[]string{"tailscale"}, []string{"Tailscale could not be installed (no network?)", "install tailscale"}},
		{[]string{"tailscale", "bitwarden-cli"}, []string{"Bitwarden CLI, Tailscale could not be installed (no network?)", "Install each one later", "install NAME"}},
	} {
		m, mm := newModel(t, &Fake{NoNetwork: true})
		mm.a.Disk.Device = "/dev/nvme0n1"
		mm.a.Software = answers.Software{Recipes: c.recipes}
		ip := pageIndex(mm, "install")
		mm.cur = ip
		m = runCmd(t, m, mm.pages[ip].enter(mm), 0)
		for i := 0; i < 60 && mm.pages[mm.cur].name() != "done"; i++ {
			m = runCmd(t, m, mm.pages[ip].(*installPage).wait(), 0)
		}
		want(t, m, "quarkos is installed")
		want(t, m, "Software not installed")
		// a small console cuts the lower panels off
		if os.Getenv("QUARKOS_SIZE") != "" {
			continue
		}
		for _, w := range c.wants {
			want(t, m, w)
		}
	}
}

func TestAnExtensionIsListedOnTheLastPageWhenItsProgramIsNot(t *testing.T) {
	m, mm := newModel(t, &Fake{NoNetwork: true})
	mm.a.Disk.Device = "/dev/nvme0n1"
	mm.a.Software = answers.Software{Recipes: []string{"proton-pass-cli"}, BraveExtensions: []string{"proton-pass-cli"}}
	ip := pageIndex(mm, "install")
	mm.cur = ip
	m = runCmd(t, m, mm.pages[ip].enter(mm), 0)
	for i := 0; i < 60 && mm.pages[mm.cur].name() != "done"; i++ {
		m = runCmd(t, m, mm.pages[ip].(*installPage).wait(), 0)
	}
	// the panel with the list is below the edge of the test console: ask for its text
	if got := installedSoftware(mm.a.Software, mm.result); got != "Proton Pass Brave extension" {
		t.Errorf("set up: %q", got)
	}
	if got := softwareNote(mm.result); !strings.HasPrefix(got, "Proton Pass CLI could not be installed") {
		t.Errorf("note: %q", got)
	}
}

func TestSoftwareThatWorkedIsListedOnTheLastPage(t *testing.T) {
	m, mm := newModel(t, &Fake{})
	mm.a.Disk.Device = "/dev/nvme0n1"
	mm.a.Software = answers.Software{Recipes: []string{"netbird"}}
	ip := pageIndex(mm, "install")
	mm.cur = ip
	m = runCmd(t, m, mm.pages[ip].enter(mm), 0)
	for i := 0; i < 60 && mm.pages[mm.cur].name() != "done"; i++ {
		m = runCmd(t, m, mm.pages[ip].(*installPage).wait(), 0)
	}
	if strings.Contains(screen(m), "Software not installed") {
		t.Fatal("nothing failed")
	}
	if os.Getenv("QUARKOS_SIZE") == "" {
		want(t, m, "NetBird")
	}
}
