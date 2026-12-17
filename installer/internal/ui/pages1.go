package ui

import (
	"context"
	"fmt"
	"strings"

	"github.com/charmbracelet/bubbles/textinput"
	tea "github.com/charmbracelet/bubbletea"

	"quarkos/installer/internal/answers"
	"quarkos/installer/internal/disks"
	"quarkos/installer/internal/policy"
)

// ---------------------------------------------------------------- welcome

type welcomePage struct{}

func (*welcomePage) name() string           { return "welcome" }
func (*welcomePage) enter(m *model) tea.Cmd { return nil }
func (*welcomePage) hints() string          { return "enter: start    ctrl+c: quit" }
func (*welcomePage) update(m *model, msg tea.Msg) (bool, bool, tea.Cmd) {
	if k, ok := msg.(tea.KeyMsg); ok && (k.String() == "enter" || k.String() == " ") {
		return true, false, nil
	}
	return false, false, nil
}

func (*welcomePage) view(m *model, w int) string {
	name, _ := m.be.Image()
	lead := leadText(w,
		"Welcome to quarkos. This installs "+name+" on this computer: a small, hardened Linux workstation with a disk that is encrypted from the first boot.",
		"Nothing is written to a disk until you have read the summary at the end and confirmed it.")
	left := []string{"• Keyboard layout", "• The disk", "• Your account", "• How the disk unlocks"}
	right := []string{"• Name of the computer", "• Time zone", "• Network", "• DNS and time"}
	var rows []string
	for i := range left {
		rows = append(rows, pad(left[i], 30)+right[i])
	}
	body := strings.Join(rows, "\n") + "\n\n" + styMuted.Render("One user, who is also the administrator. There is no root account.")
	parts := []string{lead, panel("You will be asked for", "", body, w, kFocus)}
	if on, known := m.be.SecureBoot(); known && !on {
		parts = append(parts, panel("Secure Boot is off", "", textIn(w, "Turn Secure Boot on in the firmware settings first. The boot chain only protects the computer when it is on."), w, kWarn))
	}
	return compose(parts...)
}

// ---------------------------------------------------------------- keyboard

type keyboardPage struct {
	pick    *picker
	testing bool
	test    textinput.Model
}

func (*keyboardPage) name() string { return "keyboard" }
func (p *keyboardPage) enter(m *model) tea.Cmd {
	p.pick = newPicker(m.be.Keymaps(), 12, true)
	p.pick.selectValue(m.a.Locale.Keymap)
	p.testing = false
	return nil
}
func (p *keyboardPage) hints() string {
	if p.testing {
		return "enter: use this layout    esc: choose again"
	}
	return "type to search    up/down: move    enter: choose    esc: back"
}

func (p *keyboardPage) update(m *model, msg tea.Msg) (bool, bool, tea.Cmd) {
	k, ok := msg.(tea.KeyMsg)
	if p.testing {
		if ok {
			switch k.String() {
			case "enter":
				return true, false, nil
			case "esc":
				p.testing = false
				return false, false, nil
			}
		}
		var c tea.Cmd
		p.test, c = p.test.Update(msg)
		return false, false, c
	}
	if !ok {
		return false, false, nil
	}
	switch k.String() {
	case "esc":
		return false, true, nil
	case "enter":
		c, has := p.pick.current()
		if !has {
			return false, false, nil
		}
		m.a.Locale.Keymap = c.Value
		m.be.ApplyKeymap(c.Value)
		p.test = textinput.New()
		p.test.Prompt = ""
		p.test.Placeholder = "type here to try the layout"
		p.test.Width = 44
		p.testing = true
		return false, false, p.test.Focus()
	}
	p.pick.key(k)
	return false, false, nil
}

func (p *keyboardPage) view(m *model, w int) string {
	if p.testing {
		c, _ := p.pick.current()
		lead := leadText(w, "Try the keys you will use in your passphrase, especially symbols and accented letters.")
		return compose(lead, panel("Try the keys", "", kvLine("layout", c.Label, 8)+"\n\n"+"  "+p.test.View(), w, kFocus))
	}
	lead := leadText(w, "The layout is also used for the passphrase you type when the computer starts, so choose the one you are typing on now.")
	p.pick.Rows = m.fit(strings.Count(lead, "\n")+1+1+6, 1)
	p.pick.scroll()
	return compose(lead, panel("Keyboard layout", "", p.pick.view(w-6), w, kFocus))
}

// ---------------------------------------------------------------- disk

type diskPage struct {
	pick    *picker
	all     []disks.Disk
	err     error
	loading bool
}

type disksMsg struct {
	ds  []disks.Disk
	err error
}

func (*diskPage) name() string { return "disk" }
func (p *diskPage) enter(m *model) tea.Cmd {
	p.loading = true
	be, ctx := m.be, m.ctx
	return func() tea.Msg { ds, err := be.Disks(ctx); return disksMsg{ds, err} }
}
func (p *diskPage) hints() string {
	return "up/down: move    enter: choose    r: look again    esc: back"
}

func (p *diskPage) update(m *model, msg tea.Msg) (bool, bool, tea.Cmd) {
	switch t := msg.(type) {
	case disksMsg:
		p.loading, p.err, p.all = false, t.err, nil
		var items []Choice
		for _, d := range t.ds {
			if d.Medium {
				continue
			}
			p.all = append(p.all, d)
			lab := fmt.Sprintf("%-14s %8s  %s", strings.TrimPrefix(d.Path, "/dev/"), d.Human(), d.Model)
			if d.Removable {
				lab += "  (removable)"
			}
			if d.Mounted {
				lab += "  (in use)"
			}
			items = append(items, Choice{Value: d.Path, Label: lab})
		}
		p.pick = newPicker(items, 8, false)
		p.pick.selectValue(m.a.Disk.Device)
	case tea.KeyMsg:
		switch t.String() {
		case "esc":
			return false, true, nil
		case "r":
			return false, false, p.enter(m)
		case "enter":
			if p.pick == nil {
				return false, false, nil
			}
			c, ok := p.pick.current()
			if !ok {
				return false, false, nil
			}
			d := p.byPath(c.Value)
			if d.Mounted {
				return false, false, nil
			}
			m.a.Disk.Device = c.Value
			return true, false, nil
		default:
			if p.pick != nil {
				p.pick.key(t)
			}
		}
	}
	return false, false, nil
}

func (p *diskPage) byPath(path string) disks.Disk {
	d, _ := disks.Find(p.all, path)
	return d
}

func (p *diskPage) view(m *model, w int) string {
	lead := leadText(w,
		"The whole disk is erased and set up again: a small EFI partition, a small boot partition, and one encrypted volume with the rest.",
		"There is no way to keep what is on it, or to choose another layout.")
	switch {
	case p.loading:
		return compose(lead, panel("Disks", "", styMuted.Render(spin(m.tick)+" looking for disks..."), w, kFocus))
	case p.err != nil:
		return compose(lead, panel("Disks", "", styBad.Render(clip("could not list the disks: "+p.err.Error(), w-6))+"\n\n"+styTitle.Render("r")+" try again", w, kBad))
	case p.pick == nil || len(p.pick.shown) == 0:
		return compose(lead, panel("Disks", "", textIn(w, "No disk found that quarkos can be installed on (it must be at least 18 GiB, and not the one the installer started from).")+"\n\n"+styTitle.Render("r")+" look again", w, kWarn))
	}
	p.pick.Rows = m.fit(strings.Count(lead, "\n")+1+1+4, 11)
	p.pick.scroll()
	note := itoa(len(p.pick.shown)) + " found"
	parts := []string{lead, panel("Disks", note, p.pick.view(w-6), w, kFocus)}
	if c, ok := p.pick.current(); ok {
		d := p.byPath(c.Value)
		lines := []string{kvLine("path", d.Path, 10)}
		if d.Serial != "" {
			lines = append(lines, kvLine("serial", d.Serial, 10))
		}
		switch {
		case d.Mounted:
			lines = append(lines, "", styBad.Render("Something on this disk is in use, it cannot be erased from here."))
		case len(d.Content) > 0:
			lines = append(lines, kvLine("now has", styWarn.Render(clip(strings.Join(d.Content, ", "), w-6-10)), 10), "", styWarn.Render("Everything on this disk will be erased."))
		default:
			lines = append(lines, kvLine("now has", "nothing recognised", 10), "", styWarn.Render("Everything on this disk will be erased."))
		}
		parts = append(parts, panel("Selected disk", "", strings.Join(lines, "\n"), w, kMuted))
	}
	return compose(parts...)
}

var spinFrames = []string{"|", "/", "-", "\\"}

func spin(t int) string { return spinFrames[(t/2)%len(spinFrames)] }

// ---------------------------------------------------------------- account

type accountPage struct {
	f        form
	checking bool
}

func (*accountPage) name() string { return "account" }
func (p *accountPage) enter(m *model) tea.Cmd {
	user := newField("User name", "lower case letters, digits, - and _", false, 31)
	pw := newField("Password", "", true, 128)
	pw2 := newField("Password again", "", true, 128)
	user.set(m.a.User.Name)
	user.validate = policy.Username
	pw.validate = func(s string) error {
		if err := policy.Password(s, user.value()); err != nil {
			return err
		}
		return m.be.CheckPassword(m.ctx, s, user.value())
	}
	pw2.validate = func(s string) error {
		if s != pw.value() {
			return fmt.Errorf("the two passwords are not the same")
		}
		return nil
	}
	p.f = form{fields: []*field{user, pw, pw2}}
	return p.f.focusCur()
}
func (*accountPage) hints() string { return "enter: next    up: previous field    esc: back" }

func (p *accountPage) update(m *model, msg tea.Msg) (bool, bool, tea.Cmd) {
	if k, ok := msg.(tea.KeyMsg); ok && k.String() == "esc" {
		return false, true, nil
	}
	done, cmd := p.f.update(msg)
	p.f.fields[2].trackMatch(p.f.fields[1], "passwords")
	pw := p.f.fields[1]
	if n := len([]rune(pw.value())); n < policy.MinPassword {
		pw.hint = fmt.Sprintf("%d of at least %d characters: length matters more than symbols", n, policy.MinPassword)
	} else {
		pw.hint = "long enough"
	}
	if done {
		m.a.User.Name = p.f.fields[0].value()
		m.a.User.Password = pw.value()
		return true, false, cmd
	}
	return false, false, cmd
}

func (p *accountPage) view(m *model, w int) string {
	lead := leadText(w,
		"This is the only account on the computer. It is the administrator: it installs and changes the system by asking for its own password.",
		"The root account is disabled.")
	return compose(lead, panel("Your account", "", p.f.view(), w, kFocus))
}

// ---------------------------------------------------------------- disk encryption

// The stages of the page: how the disk unlocks (only when there is a TPM 2.0 and Secure Boot is
// on), the passphrase, the PIN (TPM with a PIN), and the recovery key. The passphrase is a key of
// the disk in every mode.
const (
	cryptHow = iota
	cryptPass
	cryptPIN
	cryptKey
)

type cryptPage struct {
	f        form
	pinForm  form
	how      *picker
	stage    int
	tpm      bool // the choice is offered: a TPM 2.0 and Secure Boot
	userPass string
}

func (*cryptPage) name() string { return "encryption" }

func (p *cryptPage) enter(m *model) tea.Cmd {
	p.userPass = m.a.User.Password
	sb, _ := m.be.SecureBoot()
	p.tpm = m.be.TPM2() && sb
	p.how = newPicker([]Choice{
		{Value: answers.UnlockPassphrase, Label: "The passphrase", Desc: "typed at every start"},
		{Value: answers.UnlockTPMPIN, Label: "The TPM and a PIN", Desc: "a short PIN at every start (recommended)"},
		{Value: answers.UnlockTPM, Label: "The TPM alone", Desc: "nothing to type at start"},
	}, 3, false)
	if m.a.Encryption.Unlock != "" {
		p.how.selectValue(m.a.Encryption.Unlock)
	}
	p.stage = cryptPass
	if p.tpm {
		p.stage = cryptHow
	}
	return p.startPass(m)
}

// startPass builds the passphrase form (its wording depends on the choice made before it).
func (p *cryptPage) startPass(m *model) tea.Cmd {
	label := "Disk passphrase"
	if p.usesTPM(m) {
		label = "Recovery passphrase"
	}
	pass := newField(label, "", true, 256)
	pass2 := newField(label+" again", "", true, 256)
	pass.validate = func(s string) error {
		if err := policy.Password(s, ""); err != nil {
			return err
		}
		if s == p.userPass {
			return fmt.Errorf("it must differ from your login password")
		}
		return m.be.CheckPassword(m.ctx, s, "")
	}
	pass2.validate = func(s string) error {
		if s != pass.value() {
			return fmt.Errorf("the two passphrases are not the same")
		}
		return nil
	}
	p.f = form{fields: []*field{pass, pass2}}
	if p.stage == cryptPass {
		return p.f.focusCur()
	}
	return nil
}

func (p *cryptPage) usesTPM(m *model) bool { return m.a.Encryption.UsesTPM() }

func (p *cryptPage) startPIN(m *model) tea.Cmd {
	pin := newField("PIN", "", true, policy.MaxPIN)
	pin2 := newField("PIN again", "", true, policy.MaxPIN)
	pin.validate = func(s string) error { return policy.PIN(s, m.a.Encryption.Passphrase) }
	pin2.validate = func(s string) error {
		if s != pin.value() {
			return fmt.Errorf("the two PINs are not the same")
		}
		return nil
	}
	p.pinForm = form{fields: []*field{pin, pin2}}
	return p.pinForm.focusCur()
}

func (p *cryptPage) hints() string {
	switch p.stage {
	case cryptHow:
		return "up/down: move    enter: choose    esc: back"
	case cryptKey:
		return "y: make one    n: no recovery key    esc: back"
	}
	return "enter: next    up: previous field    esc: back"
}

func (p *cryptPage) update(m *model, msg tea.Msg) (bool, bool, tea.Cmd) {
	k, isKey := msg.(tea.KeyMsg)
	switch p.stage {
	case cryptHow:
		if !isKey {
			return false, false, nil
		}
		switch k.String() {
		case "esc":
			return false, true, nil
		case "enter":
			c, _ := p.how.current()
			m.a.Encryption.Unlock = c.Value
			m.a.Encryption.PIN = ""
			p.stage = cryptPass
			return false, false, p.startPass(m)
		default:
			p.how.key(k)
		}
		return false, false, nil
	case cryptKey:
		if !isKey {
			return false, false, nil
		}
		switch k.String() {
		case "y", "Y", "enter":
			m.a.Encryption.RecoveryKey = true
			return true, false, nil
		case "n", "N":
			m.a.Encryption.RecoveryKey = false
			return true, false, nil
		case "esc":
			p.stage = cryptPass
			if m.a.Encryption.Unlock == answers.UnlockTPMPIN {
				p.stage = cryptPIN
			}
		}
		return false, false, nil
	case cryptPIN:
		if isKey && k.String() == "esc" {
			p.stage = cryptPass
			return false, false, p.f.focusCur()
		}
		pin := p.pinForm.fields[0]
		done, cmd := p.pinForm.update(msg)
		p.pinForm.fields[1].trackMatch(pin, "PINs")
		if n := len([]rune(pin.value())); n < policy.MinPIN {
			pin.hint = fmt.Sprintf("%d of at least %d characters", n, policy.MinPIN)
		} else {
			pin.hint = "long enough"
		}
		if done {
			m.a.Encryption.PIN = pin.value()
			p.stage = cryptKey
		}
		return false, false, cmd
	}
	if isKey && k.String() == "esc" {
		if p.tpm {
			p.stage = cryptHow
			return false, false, nil
		}
		return false, true, nil
	}
	pass := p.f.fields[0]
	done, cmd := p.f.update(msg)
	p.f.fields[1].trackMatch(pass, "passphrases")
	if n := len([]rune(pass.value())); n < policy.MinPassword {
		pass.hint = fmt.Sprintf("%d of at least %d characters", n, policy.MinPassword)
	} else {
		pass.hint = "long enough"
	}
	if done {
		m.a.Encryption.Passphrase = pass.value()
		if m.a.Encryption.Unlock == answers.UnlockTPMPIN {
			p.stage = cryptPIN
			return false, false, p.startPIN(m)
		}
		p.stage = cryptKey
	}
	return false, false, cmd
}

func (p *cryptPage) view(m *model, w int) string {
	switch p.stage {
	case cryptHow:
		lead := leadText(w,
			"The disk is always encrypted. This is how it is unlocked when the computer starts.",
			"With the TPM, the computer's own security chip hands over the key, but only while Secure Boot is on and unchanged. You choose a passphrase next in every case: it is the key that works when the TPM will not.")
		why := panel("What each one means", "", textIn(w,
			"Passphrase: you type it at every start. Safest if you are fine with typing it.\n"+
				"TPM and a PIN: the chip checks the boot first, then a short PIN is typed. Someone who takes the computer cannot open the disk without it.\n"+
				"TPM alone: nothing to type, but a thief who edits the boot files reaches your files, and only the login password stands in the way."), w, kMuted)
		return compose(lead, panel("Unlock the disk with", "", p.how.view(w-6), w, kFocus), why)
	case cryptPIN:
		lead := leadText(w, "The PIN is typed after the computer starts and before the disk opens. The TPM counts wrong tries and locks itself, so a PIN can be shorter than a passphrase, but not much shorter.")
		return compose(lead, panel("PIN", "", p.pinForm.view(), w, kFocus))
	case cryptKey:
		lead := leadText(w,
			"A recovery key is a second way to unlock the disk if you ever forget the passphrase. It is shown once, at the end of the installation.",
			"Write it down and keep it somewhere other than this computer.")
		return compose(lead, panel("Recovery key", "", "Make a recovery key?  "+styBold.Render("[Y/n]"), w, kFocus))
	}
	var lead string
	if p.usesTPM(m) {
		lead = leadText(w, "The recovery passphrase unlocks the disk when the TPM will not: after a change in the firmware or the Secure Boot keys, or in another computer. Choose one you can keep, and that you do not use anywhere else.")
	} else {
		lead = leadText(w, "The disk is always encrypted. The passphrase is asked every time the computer starts, so choose one you can type without looking, and that you do not use anywhere else.")
	}
	warn := styWarn.Render("A forgotten passphrase cannot be recovered.")
	title := "Disk passphrase"
	if p.usesTPM(m) {
		title = "Recovery passphrase"
	}
	nextText := "After this page you can ask for a recovery key: a long code you keep on paper, that unlocks the disk if the passphrase is forgotten."
	if m.a.Encryption.Unlock == answers.UnlockTPMPIN {
		nextText = "Next you choose the PIN. After that you can ask for a recovery key: a long code you keep on paper, that unlocks the disk if the passphrase is forgotten."
	}
	next := panel("Next", "", styMuted.Render(textIn(w, nextText)), w, kMuted)
	if !p.tpm {
		why := "Disk unlock by the TPM is not offered: this computer has no TPM 2.0, or Secure Boot is off."
		next = compose(next, panel("TPM", "", styMuted.Render(textIn(w, why)), w, kMuted))
	}
	return compose(lead+"\n\n"+warn, panel(title, "", p.f.view(), w, kFocus), next)
}

// ---------------------------------------------------------------- host name

type hostPage struct{ f form }

func (*hostPage) name() string { return "host name" }
func (p *hostPage) enter(m *model) tea.Cmd {
	h := newField("Host name", "lower case letters, digits and -", false, 63)
	h.set(m.a.Host.Name)
	h.validate = policy.Hostname
	p.f = form{fields: []*field{h}}
	return p.f.focusCur()
}
func (*hostPage) hints() string { return "enter: next    esc: back" }
func (p *hostPage) update(m *model, msg tea.Msg) (bool, bool, tea.Cmd) {
	if k, ok := msg.(tea.KeyMsg); ok && k.String() == "esc" {
		return false, true, nil
	}
	done, cmd := p.f.update(msg)
	if done {
		m.a.Host.Name = p.f.fields[0].value()
	}
	return done, false, cmd
}
func (p *hostPage) view(m *model, w int) string {
	lead := leadText(w, "It shows on the network and in the terminal prompt.")
	return compose(lead, panel("Name of this computer", "", p.f.view(), w, kFocus))
}

// ---------------------------------------------------------------- time zone

type zonePage struct{ pick *picker }

func (*zonePage) name() string { return "time zone" }
func (p *zonePage) enter(m *model) tea.Cmd {
	p.pick = newPicker(m.be.Timezones(), 12, true)
	p.pick.selectValue(m.a.Locale.Timezone)
	return nil
}
func (*zonePage) hints() string {
	return "type to search    up/down: move    enter: choose    esc: back"
}
func (p *zonePage) update(m *model, msg tea.Msg) (bool, bool, tea.Cmd) {
	k, ok := msg.(tea.KeyMsg)
	if !ok {
		return false, false, nil
	}
	switch k.String() {
	case "esc":
		return false, true, nil
	case "enter":
		if c, ok := p.pick.current(); ok {
			m.a.Locale.Timezone = c.Value
			return true, false, nil
		}
	default:
		p.pick.key(k)
	}
	return false, false, nil
}
func (p *zonePage) view(m *model, w int) string {
	lead := leadText(w, "Type part of a city or country name, for example \"amsterdam\".")
	p.pick.Rows = m.fit(strings.Count(lead, "\n")+1+1+6, 1)
	p.pick.scroll()
	return compose(lead, panel("Time zone", "", p.pick.view(w-6), w, kFocus))
}

var _ = context.Background
