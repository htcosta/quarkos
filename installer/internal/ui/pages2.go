package ui

import (
	"fmt"
	"slices"
	"strings"

	tea "github.com/charmbracelet/bubbletea"

	"quarkos/installer/internal/answers"
	"quarkos/installer/internal/engine"
	"quarkos/installer/internal/policy"
)

// network

const (
	nMenu = iota
	nScan
	nHidden
	nPass
	nConnecting
	nFailed
	nStatic
)

type netPage struct {
	stage   int
	menu    *picker
	nets    *picker
	scanErr error
	wifi    []Wifi
	ssid    string
	hidden  bool
	pass    form
	hid     form
	static  form
	failMsg string
}

type wifiScanMsg struct {
	nets []Wifi
	err  error
}
type wifiConnMsg struct{ err error }

func (*netPage) name() string { return "network" }
func (p *netPage) enter(m *model) tea.Cmd {
	p.stage = nMenu
	p.menu = newPicker([]Choice{
		{Value: "auto", Label: "Wired network", Desc: "automatic (DHCP); nothing to set up"},
		{Value: "wifi", Label: "Wi-Fi", Desc: "choose a network and enter its password"},
		{Value: "static", Label: "Wired network with a fixed address", Desc: "address, gateway and DNS by hand"},
	}, 3, false)
	p.menu.selectValue(m.a.Network.Mode)
	return nil
}
func (p *netPage) hints() string {
	switch p.stage {
	case nMenu:
		return "up/down: move    enter: choose    esc: back"
	case nScan:
		return "up/down: move    enter: choose    r: look again    esc: back"
	case nConnecting:
		return "esc: cancel"
	case nFailed:
		return "enter: type the password again    s: keep it anyway    esc: choose another network"
	}
	return "enter: next    esc: back"
}

func (p *netPage) scan(m *model) tea.Cmd {
	p.stage, p.wifi, p.scanErr = nScan, nil, nil
	p.nets = nil
	be, ctx := m.be, m.ctx
	return func() tea.Msg { n, err := be.WifiScan(ctx); return wifiScanMsg{n, err} }
}

func (p *netPage) update(m *model, msg tea.Msg) (bool, bool, tea.Cmd) {
	switch t := msg.(type) {
	case wifiScanMsg:
		p.scanErr = t.err
		p.wifi = t.nets
		var items []Choice
		for _, n := range t.nets {
			desc := n.Security
			if desc == "" {
				desc = "open"
			}
			items = append(items, Choice{Value: n.SSID, Label: n.SSID, Desc: fmt.Sprintf("%s, signal %d%%", desc, n.Signal)})
		}
		items = append(items, Choice{Value: "\x00hidden", Label: "Hidden network...", Desc: "type its name"})
		p.nets = newPicker(items, 9, false)
		return false, false, nil
	case wifiConnMsg:
		if p.stage != nConnecting {
			return false, false, nil
		}
		if t.err != nil {
			p.stage, p.failMsg = nFailed, t.err.Error()
			return false, false, nil
		}
		m.a.Network.Mode, m.a.Network.WifiSSID, m.a.Network.WifiPassword, m.a.Network.WifiHidden = "wifi", p.ssid, p.pass.fields[0].value(), p.hidden
		return true, false, nil
	}
	k, isKey := msg.(tea.KeyMsg)
	if !isKey {
		return false, false, nil
	}
	switch p.stage {
	case nMenu:
		switch k.String() {
		case "esc":
			return false, true, nil
		case "enter":
			c, _ := p.menu.current()
			switch c.Value {
			case "auto":
				m.a.Network = answers.Network{Mode: "auto"}
				return true, false, nil
			case "wifi":
				return false, false, p.scan(m)
			case "static":
				p.stage = nStatic
				p.initStatic(m)
				return false, false, p.static.focusCur()
			}
		default:
			p.menu.key(k)
		}
	case nScan:
		switch k.String() {
		case "esc":
			p.stage = nMenu
		case "r":
			return false, false, p.scan(m)
		case "enter":
			if p.nets == nil {
				return false, false, nil
			}
			c, ok := p.nets.current()
			if !ok {
				return false, false, nil
			}
			if c.Value == "\x00hidden" {
				n := newField("Network name", "", false, 32)
				n.validate = policy.SSID
				p.hid = form{fields: []*field{n}}
				p.hidden, p.stage = true, nHidden
				return false, false, p.hid.focusCur()
			}
			for _, w := range p.wifi {
				if w.SSID == c.Value && (w.Security == "" || w.Security == "--") {
					p.failMsg = "That network is open (no password). Connect to it after the installation with quarkos-control; the installer only sets up networks with a password."
					p.ssid, p.stage = c.Value, nFailed
					return false, false, nil
				}
				if w.SSID == c.Value && strings.Contains(w.Security, "802.1X") {
					p.failMsg = "That is an enterprise network (802.1X). Set it up after the installation with nmcli; the installer only handles networks with a password."
					p.ssid, p.stage = c.Value, nFailed
					return false, false, nil
				}
			}
			p.ssid, p.hidden = c.Value, false
			return false, false, p.askPass()
		default:
			if p.nets != nil {
				p.nets.key(k)
			}
		}
	case nHidden:
		if k.String() == "esc" {
			p.stage = nScan
			return false, false, nil
		}
		done, cmd := p.hid.update(msg)
		if done {
			p.ssid = p.hid.fields[0].value()
			return false, false, p.askPass()
		}
		return false, false, cmd
	case nPass:
		if k.String() == "esc" {
			p.stage = nScan
			return false, false, nil
		}
		done, cmd := p.pass.update(msg)
		if done {
			p.stage = nConnecting
			be, ctx, ssid, pw, hid := m.be, m.ctx, p.ssid, p.pass.fields[0].value(), p.hidden
			return false, false, tea.Batch(cmd, func() tea.Msg { return wifiConnMsg{be.WifiConnect(ctx, ssid, pw, hid)} })
		}
		return false, false, cmd
	case nConnecting:
		if k.String() == "esc" {
			p.stage = nScan
		}
	case nFailed:
		switch k.String() {
		case "enter":
			if strings.Contains(p.failMsg, "open") || strings.Contains(p.failMsg, "enterprise") {
				p.stage = nScan
				return false, false, nil
			}
			return false, false, p.askPass()
		case "s":
			if strings.Contains(p.failMsg, "open") || strings.Contains(p.failMsg, "enterprise") {
				return false, false, nil
			}
			m.a.Network.Mode, m.a.Network.WifiSSID, m.a.Network.WifiPassword, m.a.Network.WifiHidden = "wifi", p.ssid, p.pass.fields[0].value(), p.hidden
			return true, false, nil
		case "esc":
			p.stage = nScan
		}
	case nStatic:
		if k.String() == "esc" {
			p.stage = nMenu
			return false, false, nil
		}
		done, cmd := p.static.update(msg)
		if done {
			f := p.static.fields
			m.a.Network = answers.Network{Mode: "static", Interface: strings.TrimSpace(f[0].value()), Address: strings.TrimSpace(f[1].value()), Gateway: strings.TrimSpace(f[2].value())}
			for _, d := range strings.Fields(strings.ReplaceAll(f[3].value(), ",", " ")) {
				m.a.Network.DNS = append(m.a.Network.DNS, d)
			}
			return true, false, cmd
		}
		return false, false, cmd
	}
	return false, false, nil
}

func (p *netPage) askPass() tea.Cmd {
	pw := newField("Password of "+p.ssid, "8 to 63 characters", true, 63)
	pw.validate = policy.WifiPassphrase
	p.pass = form{fields: []*field{pw}}
	p.stage = nPass
	return p.pass.focusCur()
}

func (p *netPage) initStatic(m *model) {
	ifc := newField("Interface (empty: any wired interface)", "for example enp0s31f6", false, 15)
	ifc.validate = policy.Interface
	addr := newField("Address", "with the prefix length, for example 192.168.1.20/24", false, 64)
	addr.validate = policy.CIDR
	gw := newField("Gateway", "", false, 64)
	gw.validate = func(s string) error { return policy.Gateway(strings.TrimSpace(s), addr.value()) }
	dns := newField("Network DNS servers (optional)", "separated by spaces; used when DNS protection is off", false, 128)
	dns.validate = func(s string) error {
		for _, d := range strings.Fields(strings.ReplaceAll(s, ",", " ")) {
			if err := policy.DNSServer(d); err != nil {
				return err
			}
		}
		return nil
	}
	p.static = form{fields: []*field{ifc, addr, gw, dns}}
}

func (p *netPage) view(m *model, w int) string {
	switch p.stage {
	case nMenu:
		lead := leadText(w, "The installation itself needs no network. This sets up what the new system connects to on its first start, so it is online straight away.")
		return compose(lead, panel("Network", "", p.menu.view(w-6), w, kFocus))
	case nScan:
		switch {
		case p.nets == nil:
			return panel("Wi-Fi", "", styMuted.Render(spin(m.tick)+" looking for networks..."), w, kFocus)
		case p.scanErr != nil:
			return panel("Wi-Fi", "", styBad.Render(textIn(w, p.scanErr.Error()))+"\n\n"+styTitle.Render("r")+" try again, or "+styTitle.Render("esc")+" to choose another kind of network", w, kBad)
		}
		return panel("Wi-Fi", "", p.nets.view(w-6), w, kFocus)
	case nHidden:
		return panel("Hidden network", "", p.hid.view(), w, kFocus)
	case nPass:
		return panel("Wi-Fi password", "", p.pass.view(), w, kFocus)
	case nConnecting:
		return panel("Wi-Fi", "", styMuted.Render(spin(m.tick)+" connecting to "+p.ssid+"..."), w, kFocus)
	case nFailed:
		return panel("Wi-Fi", "", styBad.Render(textIn(w, p.failMsg)), w, kBad)
	}
	return panel("Wired network, fixed address", "", p.static.view(), w, kFocus)
}

// DNS

type dnsPage struct {
	stage  int // 0 preset, 1 custom servers, 2 mode
	preset *picker
	mode   *picker
	custom form
}

func (*dnsPage) name() string { return "dns" }
func (p *dnsPage) enter(m *model) tea.Cmd {
	p.stage = 0
	p.preset = newPicker([]Choice{
		{Value: "default", Label: "Cloudflare, then Quad9", Desc: "blocks malware and adult sites (1.1.1.3); Quad9 (9.9.9.9) if Cloudflare fails - recommended"},
		{Value: "cloudflare", Label: "Cloudflare", Desc: "no filtering (1.1.1.1)"},
		{Value: "quad9", Label: "Quad9", Desc: "blocks known malware (9.9.9.9)"},
		{Value: "custom", Label: "My own servers", Desc: "type their addresses"},
	}, 4, false)
	p.preset.selectValue(m.a.DNS.Preset)
	p.mode = newPicker([]Choice{
		{Value: "strict", Label: "Strict", Desc: "a lookup fails rather than go out unencrypted - recommended"},
		{Value: "opportunistic", Label: "Opportunistic", Desc: "encrypted when possible, plain when port 853 is blocked"},
	}, 2, false)
	p.mode.selectValue(m.a.DNS.Mode)
	return nil
}
func (p *dnsPage) hints() string { return "up/down: move    enter: choose    esc: back" }

func (p *dnsPage) update(m *model, msg tea.Msg) (bool, bool, tea.Cmd) {
	k, ok := msg.(tea.KeyMsg)
	if !ok {
		return false, false, nil
	}
	switch p.stage {
	case 0:
		switch k.String() {
		case "esc":
			return false, true, nil
		case "enter":
			c, _ := p.preset.current()
			m.a.DNS.Preset = c.Value
			if c.Value == "custom" {
				f := newField("DNS servers", "addresses separated by spaces; add #name for the certificate name, for example 9.9.9.9#dns.quad9.net", false, 256)
				f.set(strings.Join(m.a.DNS.Servers, " "))
				f.validate = func(s string) error {
					if len(strings.Fields(s)) == 0 {
						return fmt.Errorf("give at least one server")
					}
					for _, d := range strings.Fields(s) {
						if err := policy.DNSServer(d); err != nil {
							return err
						}
					}
					return nil
				}
				p.custom = form{fields: []*field{f}}
				p.stage = 1
				return false, false, p.custom.focusCur()
			}
			p.stage = 2
		default:
			p.preset.key(k)
		}
	case 1:
		if k.String() == "esc" {
			p.stage = 0
			return false, false, nil
		}
		done, cmd := p.custom.update(msg)
		if done {
			m.a.DNS.Servers = strings.Fields(p.custom.fields[0].value())
			p.stage = 2
		}
		return false, false, cmd
	case 2:
		switch k.String() {
		case "esc":
			p.stage = 0
		case "enter":
			c, _ := p.mode.current()
			m.a.DNS.Mode = c.Value
			return true, false, nil
		default:
			p.mode.key(k)
		}
	}
	return false, false, nil
}

func (p *dnsPage) view(m *model, w int) string {
	switch p.stage {
	case 0:
		lead := leadText(w, "Every name lookup goes to these servers over an encrypted connection (DNS over TLS), never to the network's own server.", "You can change this later with quarkos system dns.")
		return compose(lead, panel("DNS servers", "", p.preset.view(w-6), w, kFocus))
	case 1:
		return panel("Your DNS servers", "", p.custom.view(), w, kFocus)
	}
	lead := leadText(w, "What happens when the encrypted connection to the DNS server does not work, for example on a hotel or airport network.")
	return compose(lead, panel("DNS protection", "", p.mode.view(w-6), w, kFocus))
}

// time servers

type timePage struct {
	stage  int // 0 choose, 1 servers, 2 nts?
	pick   *picker
	custom form
}

func (*timePage) name() string { return "time servers" }
func (p *timePage) enter(m *model) tea.Cmd {
	p.stage = 0
	p.pick = newPicker([]Choice{
		{Value: "default", Label: "The default servers", Desc: "Cloudflare, PTB (Germany) and time.nl (Netherlands), all authenticated (NTS) - recommended"},
		{Value: "custom", Label: "My own servers", Desc: "for a company network with its own time server"},
	}, 2, false)
	if len(m.a.Time.Servers) > 0 {
		p.pick.selectValue("custom")
	}
	return nil
}
func (p *timePage) hints() string {
	if p.stage == 2 {
		return "y: authenticated (NTS)    n: plain NTP    esc: back"
	}
	return "up/down: move    enter: choose    esc: back"
}

func (p *timePage) update(m *model, msg tea.Msg) (bool, bool, tea.Cmd) {
	k, ok := msg.(tea.KeyMsg)
	if !ok {
		return false, false, nil
	}
	switch p.stage {
	case 0:
		switch k.String() {
		case "esc":
			return false, true, nil
		case "enter":
			c, _ := p.pick.current()
			if c.Value == "default" {
				m.a.Time.Servers, m.a.Time.NTS = nil, true
				return true, false, nil
			}
			f := newField("Time servers", "host names or addresses separated by spaces", false, 256)
			f.set(strings.Join(m.a.Time.Servers, " "))
			f.validate = func(s string) error {
				if len(strings.Fields(s)) == 0 {
					return fmt.Errorf("give at least one server")
				}
				for _, d := range strings.Fields(s) {
					if err := policy.TimeServer(d); err != nil {
						return err
					}
				}
				return nil
			}
			p.custom = form{fields: []*field{f}}
			p.stage = 1
			return false, false, p.custom.focusCur()
		default:
			p.pick.key(k)
		}
	case 1:
		if k.String() == "esc" {
			p.stage = 0
			return false, false, nil
		}
		done, cmd := p.custom.update(msg)
		if done {
			m.a.Time.Servers = strings.Fields(p.custom.fields[0].value())
			p.stage = 2
		}
		return false, false, cmd
	case 2:
		switch k.String() {
		case "y", "Y", "enter":
			m.a.Time.NTS = true
			return true, false, nil
		case "n", "N":
			m.a.Time.NTS = false
			return true, false, nil
		case "esc":
			p.stage = 1
		}
	}
	return false, false, nil
}

func (p *timePage) view(m *model, w int) string {
	switch p.stage {
	case 0:
		lead := leadText(w, "The clock is only trusted when the servers can be authenticated, so nobody on the network can set it wrong.")
		return compose(lead, panel("Time servers", "", p.pick.view(w-6), w, kFocus))
	case 1:
		return panel("Your time servers", "", p.custom.view(), w, kFocus)
	}
	lead := leadText(w, "Do your servers support NTS (Network Time Security)? If you do not know, say no: plain NTP is not authenticated, but it works everywhere.")
	return compose(lead, panel("Authenticated time", "", "Use NTS?  "+styBold.Render("[Y/n]"), w, kFocus))
}

// optional software

const (
	swPick = iota // which recipes
	swExt         // which Brave extensions of the password managers
)

type softwarePage struct {
	stage int
	pick  *checklist
	ext   *checklist
}

func (*softwarePage) name() string { return "software" }
func (p *softwarePage) enter(m *model) tea.Cmd {
	p.stage = swPick
	var items []Choice
	for _, r := range answers.Recipes {
		items = append(items, Choice{Value: r.Name, Label: r.Title, Desc: r.Desc})
	}
	p.pick = newChecklist(items, len(items), m.a.Software.Recipes)
	return nil
}
func (p *softwarePage) hints() string {
	if p.stage == swPick {
		return "up/down: move    space: tick    enter: next (nothing ticked: skip)    esc: back"
	}
	return "up/down: move    space: tick    enter: next    esc: back"
}

// startExtensions builds the second question. It offers every extension, whatever was ticked: an
// extension works without its command line program.
func (p *softwarePage) startExtensions(m *model) {
	var items []Choice
	// an app and its CLI share one extension: offered once
	offered := map[string]bool{}
	for _, r := range answers.Recipes {
		label := strings.TrimSuffix(r.Title, " CLI")
		if r.Extension && !offered[label] {
			offered[label] = true
			items = append(items, Choice{Value: r.Name, Label: label, Desc: "install its official extension in Brave"})
		}
	}
	p.ext = newChecklist(items, len(items), m.a.Software.BraveExtensions)
}

func (p *softwarePage) update(m *model, msg tea.Msg) (bool, bool, tea.Cmd) {
	k, ok := msg.(tea.KeyMsg)
	if !ok {
		return false, false, nil
	}
	if p.stage == swExt {
		switch k.String() {
		case "esc":
			p.stage = swPick
		case "enter":
			m.a.Software.BraveExtensions = p.ext.values()
			return true, false, nil
		default:
			p.ext.key(k)
		}
		return false, false, nil
	}
	switch k.String() {
	case "esc":
		return false, true, nil
	case "enter":
		m.a.Software.Recipes = p.pick.values()
		p.startExtensions(m)
		p.stage = swExt
	default:
		p.pick.key(k)
	}
	return false, false, nil
}

func (p *softwarePage) view(m *model, w int) string {
	if p.stage == swExt {
		lead := leadText(w, "The official extensions of the password managers, for Brave. You do not need the command line program for one. A Brave policy installs what you tick here from the Chrome Web Store.")
		return compose(lead, panel("Brave extensions", "", p.ext.view(w-6), w, kFocus))
	}
	lead := leadText(w,
		"All of this is optional and is not part of the system image. It is downloaded from the vendors and checked at the end of the installation, so it needs a network connection.",
		"Tick nothing to skip. Anything left out can be installed later:",
		"quarkos recipes install NAME")
	return compose(lead, panel("Software", "", p.pick.view(w-6), w, kFocus))
}

// summary

type summaryPage struct {
	confirm  form
	problems []string
	disk     string
}

func (*summaryPage) name() string { return "summary" }
func (p *summaryPage) enter(m *model) tea.Cmd {
	p.problems = m.be.Problems(m.ctx, m.a)
	p.disk = m.a.Disk.Device
	f := newField("To erase "+p.disk+" and install, type its name", "", false, 40)
	f.validate = func(s string) error {
		s = strings.TrimSpace(s)
		if s == p.disk || "/dev/"+s == p.disk {
			return nil
		}
		return fmt.Errorf("that is not the disk name; type %s", p.disk)
	}
	p.confirm = form{fields: []*field{f}}
	return p.confirm.focusCur()
}
func (p *summaryPage) hints() string {
	if len(p.problems) > 0 {
		return "esc: back and fix"
	}
	return "enter: erase the disk and install    esc: back"
}
func (p *summaryPage) update(m *model, msg tea.Msg) (bool, bool, tea.Cmd) {
	if k, ok := msg.(tea.KeyMsg); ok && k.String() == "esc" {
		return false, true, nil
	}
	if len(p.problems) > 0 {
		return false, false, nil
	}
	done, cmd := p.confirm.update(msg)
	return done, false, cmd
}
func (p *summaryPage) view(m *model, w int) string {
	lead := leadText(w, "Read this once more. Nothing has been written to a disk yet.")
	if panelPad == 0 {
		lead = "" // a short console has no room for it
	}
	var rows []string
	for _, l := range m.a.Summary() {
		k, v, _ := strings.Cut(l, "  ")
		// a long value (the software list) goes on under itself, not off the edge of the panel
		for i, part := range wrap(strings.TrimSpace(v), w-6-16) {
			if i == 0 {
				rows = append(rows, kvLine(k, part, 16))
			} else {
				rows = append(rows, strings.Repeat(" ", 16)+part)
			}
		}
	}
	choices := panel("Your choices", "", strings.Join(rows, "\n"), w, kMuted)
	if len(p.problems) > 0 {
		var ps []string
		for _, x := range p.problems {
			ps = append(ps, strings.Join(wrap("- "+x, w-6), "\n"))
		}
		return compose(lead, choices, panel("Something is not right", "", styBad.Render(strings.Join(ps, "\n")), w, kBad))
	}
	sep := "\n\n"
	if panelPad == 0 {
		sep = "\n"
	}
	erase := styWarn.Bold(true).Render("Everything on "+p.disk+" is erased and cannot be recovered.") + sep + p.confirm.view()
	return compose(lead, choices, panel("Erase and install", "", erase, w, kWarn))
}

// installing

type progressMsg struct{ p Progress }
type installDoneMsg struct {
	res engine.Result
	err error
}

type installPage struct {
	ch       chan tea.Msg
	n, total int
	names    []string
	line     string
	err      error
	showLog  bool
	log      []string
	started  int // tick the install began, for the elapsed time
}

var installSteps = []string{"Checking the machine", "Verifying the system image", "Partitioning", "Encrypting the system volume", "Creating file systems", "Unpacking the system image", "Installing the system", "Setting up this machine", "Finishing"}

func (*installPage) name() string { return "install" }
func (p *installPage) enter(m *model) tea.Cmd {
	p.ch = make(chan tea.Msg, 512)
	p.n, p.total, p.names, p.line, p.err, p.showLog = 0, engine.Steps, nil, "", nil, false
	p.started = m.tick
	be, ctx, a, ch := m.be, m.ctx, m.a, p.ch
	go func() {
		res, err := be.Install(ctx, a, func(pr Progress) { ch <- progressMsg{pr} })
		ch <- installDoneMsg{res, err}
	}()
	return p.wait()
}
func (p *installPage) wait() tea.Cmd { ch := p.ch; return func() tea.Msg { return <-ch } }
func (p *installPage) hints() string {
	if p.err != nil {
		return "r: try again    l: show the log    q: leave the installer (a shell)"
	}
	return "ctrl+c: cancel (the disk is left unfinished)"
}

func (p *installPage) update(m *model, msg tea.Msg) (bool, bool, tea.Cmd) {
	switch t := msg.(type) {
	case progressMsg:
		if t.p.N > 0 {
			p.n, p.total = t.p.N, t.p.Total
			for len(p.names) < p.n {
				p.names = append(p.names, "")
			}
			p.names[p.n-1] = t.p.Name
		}
		if t.p.Line != "" {
			p.line = t.p.Line
		}
		return false, false, p.wait()
	case installDoneMsg:
		if t.err != nil {
			p.err = t.err
			return false, false, nil
		}
		m.result = t.res
		return true, false, nil
	case tea.KeyMsg:
		if p.err == nil {
			return false, false, nil
		}
		switch t.String() {
		case "r":
			return false, false, p.enter(m)
		case "l":
			p.showLog = !p.showLog
			p.log = m.be.LogTail(14)
		case "q":
			m.exit = "shell"
		}
	}
	return false, false, nil
}

func (p *installPage) view(m *model, w int) string {
	lead := leadText(w, "Installing quarkos. Do not switch the computer off and do not remove the installation medium.")
	var rows []string
	for i := 0; i < p.total; i++ {
		name := installSteps[i%len(installSteps)]
		if i < len(p.names) && p.names[i] != "" {
			name = p.names[i]
		}
		switch {
		case p.err != nil && i == p.n-1:
			rows = append(rows, styBad.Render("[!] "+name))
		case i < p.n-1:
			rows = append(rows, styGood.Render("[x]")+" "+name)
		case i == p.n-1:
			rows = append(rows, styTitle.Render("> "+name)+"  "+styMuted.Render(spin(m.tick)))
		default:
			rows = append(rows, styMuted.Render("[ ] "+name))
		}
	}
	bar := w - 6
	done := 0
	if p.total > 0 && p.n > 1 {
		done = (p.n - 1) * bar / p.total
	}
	if p.err != nil {
		rows = append(rows, "", styBad.Render(strings.Repeat("█", done))+styMuted.Render(strings.Repeat("░", bar-done)))
	} else {
		rows = append(rows, "", styAccent.Render(strings.Repeat("█", done))+styMuted.Render(strings.Repeat("░", bar-done)))
	}
	note := fmt.Sprintf("step %d of %d   %d:%02d", p.n, p.total, (m.tick-p.started)*150/1000/60, (m.tick-p.started)*150/1000%60)
	if p.n == 0 {
		note = ""
	}
	kindOf := kFocus
	if p.err != nil {
		kindOf = kBad
	}
	progress := panel("Progress", note, strings.Join(rows, "\n"), w, kindOf)
	if p.err != nil {
		var ee []string
		ee = append(ee, styBad.Render(strings.Join(wrap(p.err.Error(), w-6), "\n")), "", "The disk was left as it was before this step.")
		if p.showLog {
			ee = append(ee, "")
			for _, l := range p.log {
				ee = append(ee, styMuted.Render(clip(l, w-6)))
			}
		}
		return compose(progress, panel("The installation failed", "", strings.Join(ee, "\n"), w, kBad))
	}
	logLine := styMuted.Render("starting...")
	if p.line != "" {
		logLine = styMuted.Render(clip(p.line, w-6))
	}
	return compose(lead, progress, panel("Log", "last line", logLine, w, kMuted))
}

// done

type donePage struct{}

func (*donePage) name() string           { return "done" }
func (*donePage) enter(m *model) tea.Cmd { return nil }
func (*donePage) hints() string          { return "r or enter: restart    p: power off" }
func (*donePage) update(m *model, msg tea.Msg) (bool, bool, tea.Cmd) {
	if k, ok := msg.(tea.KeyMsg); ok {
		switch k.String() {
		case "enter", "r":
			m.exit = "reboot"
		case "p":
			m.exit = "poweroff"
		}
	}
	return false, false, nil
}
func (*donePage) view(m *model, w int) string {
	var parts []string
	if rk := m.result.RecoveryKey; rk != "" {
		parts = append(parts, panel("Recovery key", "shown once", textIn(w, "Write it down and keep it away from this computer.")+"\n\n"+styBold.Render(rk), w, kWarn))
	}
	done := styGood.Bold(true).Render("The installation finished without errors.") + "\n\n" +
		textIn(w, "Remove the installation medium, then restart the computer (or power off). "+unlockAtStart(m.result.Unlock)+" Then the login screen shows. Log in as "+m.a.User.Name+".")
	parts = append(parts, panel("quarkos is installed", "", done, w, kGood))
	if msgs := m.result.SoftwareMessages(); len(msgs) > 0 {
		parts = append(parts, panel("Software not installed", "the system itself is complete", textIn(w, softwareNote(m.result)), w, kWarn))
	}
	set := kvLine("disk", m.a.Disk.Device+", encrypted, "+unlockName(m.result.Unlock), 12) + "\n" +
		kvLine("account", m.a.User.Name+" (administrator)", 12) + "\n" +
		kvLine("computer", m.a.Host.Name, 12) + "\n"
	if inst := installedSoftware(m.a.Software, m.result); inst != "" {
		set += kvLine("software", inst, 12) + "\n"
	}
	set += kvLine("log", "/var/log/quarkos-install.log", 12)
	parts = append(parts, panel("What was set up", "", set, w, kMuted))
	return compose(parts...)
}

// softwareNote is what the last page says about software that was not installed. One piece of
// software gets the engine's own sentence; several share one, so the panel stays short.
func softwareNote(r engine.Result) string {
	msgs := r.SoftwareMessages()
	if len(r.SoftwareFailed) < 2 {
		return strings.Join(msgs, " ")
	}
	var titles []string
	for _, n := range r.SoftwareFailed {
		if rc, ok := answers.FindRecipe(n); ok {
			n = rc.Title
		}
		titles = append(titles, n)
	}
	note := strings.Join(titles, ", ") + " could not be installed (no network?). Install each one later: quarkos recipes install NAME, where NAME is " + strings.Join(r.SoftwareFailed, ", ") + "."
	// the messages of the extensions follow those of the programs
	return strings.Join(append([]string{note}, msgs[len(r.SoftwareFailed):]...), " ")
}

// installedSoftware is the titles of the chosen software and extensions that did get installed.
func installedSoftware(s answers.Software, r engine.Result) string {
	without := func(l, failed []string) []string {
		return slices.DeleteFunc(slices.Clone(l), func(n string) bool { return slices.Contains(failed, n) })
	}
	return answers.Software{Recipes: without(s.Recipes, r.SoftwareFailed),
		BraveExtensions: without(s.BraveExtensions, r.ExtensionsFailed)}.Summary()
}

// unlockAtStart is what the computer does at its first start, in words.
func unlockAtStart(mode string) string {
	switch mode {
	case answers.UnlockTPM:
		return "The disk opens by itself at the start (the TPM hands over the key); if it ever asks for a passphrase, that is the recovery passphrase you chose."
	case answers.UnlockTPMPIN:
		return "The computer asks for your PIN as it starts (the TPM hands over the key after it); if it asks for a passphrase instead, that is the recovery passphrase you chose."
	}
	return "The computer asks for the disk passphrase as it starts."
}

func unlockName(mode string) string {
	switch mode {
	case answers.UnlockTPM:
		return "unlocked by the TPM"
	case answers.UnlockTPMPIN:
		return "unlocked by the TPM and a PIN"
	}
	return "unlocked by the passphrase"
}
