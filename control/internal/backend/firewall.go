package backend

import (
	"encoding/json"
	"fmt"
	"net/netip"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strconv"
	"strings"
)

// The Firewall section. quarkos has one nftables table ("inet quarkos") whose input chain drops
// everything that is not allowed; its base rules are in /etc/nftables/quarkos.nft and include every
// file of /etc/nftables/user.d/. A rule you add here is one such file: a line of JSON in a comment
// (what you chose, in your words) and the nftables lines made from it. Pausing comments the lines
// out and keeps the file; removing deletes it. Every change is checked with `nft -c` before
// anything is loaded, and nothing outgoing is ever filtered.

const (
	UserRulesDir = "/etc/nftables/user.d"
	NftMain      = "/etc/sysconfig/nftables.conf"
	NftBase      = "/etc/nftables/quarkos.nft"
)

// Rule is one allow rule for incoming traffic, as a person describes it.
type Rule struct {
	ID     string `json:"-"` // the file name without .nft
	Name   string `json:"name"`
	Proto  string `json:"proto"` // tcp, udp or both
	Port   string `json:"port"`  // 22 or 8000-8100
	From   string `json:"from"`  // local, any, or an IPv4 address or network
	Paused bool   `json:"paused"`
}

var nameOK = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9 ._()/+-]{0,39}$`)

// Validate says what is wrong with the rule, in words.
func (r Rule) Validate() error {
	if !nameOK.MatchString(r.Name) {
		return fmt.Errorf("the name is 1 to 40 letters, digits, spaces and . _ ( ) / + -, and starts with a letter or digit")
	}
	if r.Proto != "tcp" && r.Proto != "udp" && r.Proto != "both" {
		return fmt.Errorf("the protocol is tcp, udp or both")
	}
	lo, hi, err := parsePorts(r.Port)
	if err != nil {
		return err
	}
	_ = lo
	_ = hi
	switch r.From {
	case "local", "any":
	default:
		if _, err := netip.ParsePrefix(r.From); err != nil {
			a, err2 := netip.ParseAddr(r.From)
			if err2 != nil || !a.Is4() {
				return fmt.Errorf("\"from\" is local, anywhere, or an IPv4 address or network like 192.168.5.0/24")
			}
		} else if !netip.MustParsePrefix(r.From).Addr().Is4() {
			return fmt.Errorf("\"from\" is local, anywhere, or an IPv4 address or network like 192.168.5.0/24")
		}
	}
	return nil
}

func parsePorts(s string) (int, int, error) {
	bad := fmt.Errorf("the port is a number from 1 to 65535, or a range like 8000-8100")
	a, b, isRange := strings.Cut(strings.TrimSpace(s), "-")
	lo, err := strconv.Atoi(a)
	if err != nil || lo < 1 || lo > 65535 {
		return 0, 0, bad
	}
	hi := lo
	if isRange {
		hi, err = strconv.Atoi(b)
		if err != nil || hi < lo || hi > 65535 {
			return 0, 0, bad
		}
	}
	return lo, hi, nil
}

// Describe is the port and the source as the list shows them.
func (r Rule) Describe() (port, from string) {
	p := r.Proto
	if p == "both" {
		p = "tcp,udp"
	}
	switch r.From {
	case "local":
		from = "local network"
	case "any":
		from = "anywhere"
	default:
		from = r.From
	}
	return p + " " + r.Port, from
}

var privateV4 = "{ 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16, 169.254.0.0/16 }"
var privateV6 = "{ fe80::/10, fc00::/7 }"

// Lines are the nftables rules for it.
func (r Rule) Lines() []string {
	protos := []string{r.Proto}
	if r.Proto == "both" {
		protos = []string{"tcp", "udp"}
	}
	var out []string
	for _, p := range protos {
		base := fmt.Sprintf("%s dport %s", p, r.Port)
		tail := fmt.Sprintf("counter accept comment \"%s\"", r.Name)
		switch r.From {
		case "any":
			out = append(out, base+" "+tail)
		case "local":
			out = append(out, "ip saddr "+privateV4+" "+base+" "+tail, "ip6 saddr "+privateV6+" "+base+" "+tail)
		default:
			out = append(out, "ip saddr "+r.From+" "+base+" "+tail)
		}
	}
	return out
}

const ruleHeader = "# quarkos-control rule: "

// Render is the file content.
func (r Rule) Render() string {
	j, _ := json.Marshal(r)
	var b strings.Builder
	b.WriteString(ruleHeader + string(j) + "\n")
	for _, l := range r.Lines() {
		if r.Paused {
			b.WriteString("# paused: " + l + "\n")
		} else {
			b.WriteString(l + "\n")
		}
	}
	return b.String()
}

// ParseRule reads a file of ours; false for any other file in the folder.
func ParseRule(id, content string) (Rule, bool) {
	first, _, _ := strings.Cut(content, "\n")
	j, ok := strings.CutPrefix(first, ruleHeader)
	if !ok {
		return Rule{}, false
	}
	var r Rule
	if err := json.Unmarshal([]byte(j), &r); err != nil || r.Validate() != nil {
		return Rule{}, false
	}
	r.ID = id
	return r, true
}

// RulesDir is overridable for tests.
var RulesDir = UserRulesDir

// ListRules returns our rules (oldest first) and the names of other files in the folder, which are
// left alone.
func ListRules() (rules []Rule, foreign []string) {
	ents, _ := os.ReadDir(RulesDir)
	for _, e := range ents {
		if e.IsDir() || !strings.HasSuffix(e.Name(), ".nft") {
			continue
		}
		id := strings.TrimSuffix(e.Name(), ".nft")
		b, err := os.ReadFile(filepath.Join(RulesDir, e.Name()))
		if err != nil {
			continue
		}
		if r, ok := ParseRule(id, string(b)); ok {
			rules = append(rules, r)
		} else {
			foreign = append(foreign, e.Name())
		}
	}
	sort.Slice(rules, func(i, j int) bool { return rules[i].ID < rules[j].ID })
	return
}

var slugBad = regexp.MustCompile(`[^a-z0-9]+`)

// NewRuleID is the file name for a new rule: a number after the last one, then the name.
func NewRuleID(existing []Rule, name string) string {
	n := 10
	for _, r := range existing {
		if v, err := strconv.Atoi(strings.SplitN(r.ID, "-", 2)[0]); err == nil && v >= n {
			n = v + 10
		}
	}
	slug := strings.Trim(slugBad.ReplaceAllString(strings.ToLower(name), "-"), "-")
	if slug == "" {
		slug = "rule"
	}
	if len(slug) > 30 {
		slug = slug[:30]
	}
	return fmt.Sprintf("%02d-%s", n, slug)
}

func rulePath(id string) string { return filepath.Join(UserRulesDir, id+".nft") }

// checkAndReload is the end of every firewall change: ask nft to check the whole configuration,
// undo with undo if it refuses, else load it.
func checkAndReload(undo string) string {
	return fmt.Sprintf("if ! nft -c -f %s; then\n%sexit 1\nfi\nsystemctl reload nftables.service\n", shq(NftMain), undo)
}

// SaveRuleStep writes (adds or changes) a rule, checked before it is loaded.
func SaveRuleStep(r Rule, existed bool) AdminStep {
	p := rulePath(r.ID)
	title := "Add firewall rule: " + r.Name
	if existed {
		title = "Change firewall rule: " + r.Name
	}
	f, nw, bak := shq(p), shq(p+".new"), shq(p+".bak")
	script := fmt.Sprintf("umask 022\ninstall -d -m 0755 %s\nif [ -e %s ]; then cp -p %s %s; fi\ncat > %s <<'QUARKOS_EOF'\n%sQUARKOS_EOF\nmv %s %s\n",
		shq(UserRulesDir), f, f, bak, nw, r.Render(), nw, f)
	undo := fmt.Sprintf("if [ -e %s ]; then mv %s %s; else rm -f %s; fi\necho 'nft refused the rule, nothing was changed' >&2\n", bak, bak, f, f)
	script += checkAndReload(undo) + fmt.Sprintf("rm -f %s\n", bak)
	return AdminStep{Title: title, File: p, Body: r.Render(), Script: script}
}

// RemoveRuleStep deletes the file and reloads.
func RemoveRuleStep(r Rule) AdminStep {
	p := rulePath(r.ID)
	f, rm := shq(p), shq(p+".removed")
	script := fmt.Sprintf("mv %s %s\n", f, rm) + checkAndReload(fmt.Sprintf("mv %s %s\n", rm, f)) + fmt.Sprintf("rm -f %s\n", rm)
	return AdminStep{Title: "Remove firewall rule: " + r.Name, File: p, Body: "(the file is removed)\n", Script: script}
}

// ---- the base rules, in words ----

// Builtin is one rule of the image's own file, described for people.
type Builtin struct {
	Name, Port, From, Raw string
}

var builtinNames = []struct{ match, name, port, from string }{
	{"ct state invalid", "Invalid packets are dropped", "any", "any"},
	{"ct state { established", "Replies to your own traffic", "any", "established"},
	{`iifname "lo"`, "This computer itself (loopback)", "any", "lo"},
	{`iifname "podman*"`, "Containers (podman)", "any", "podman*"},
	{"nd-router-advert", "IPv6 neighbour discovery", "icmpv6", "local link"},
	{"icmpv6 type", "IPv6 error messages", "icmpv6", "any"},
	{"icmp type", "Error messages (ICMP)", "icmp", "any"},
	{"sport 67", "DHCP replies", "udp 68", "dhcp server"},
	{"sport 547", "DHCPv6 replies", "udp 546", "dhcp server"},
}

// ParseBase reads the input chain of quarkos.nft: its policy and its rules in words.
func ParseBase(conf string) (policy string, rules []Builtin) {
	in := false
	for _, l := range strings.Split(conf, "\n") {
		t := strings.TrimSpace(l)
		switch {
		case strings.HasPrefix(t, "chain input"):
			in = true
		case !in || t == "" || strings.HasPrefix(t, "#") || strings.HasPrefix(t, "include"):
		case strings.HasPrefix(t, "type filter"):
			if i := strings.Index(t, "policy "); i >= 0 {
				policy = strings.TrimSuffix(strings.Fields(t[i:])[1], ";")
			}
		case t == "}":
			in = false
		default:
			b := Builtin{Name: t, Port: "?", From: "?", Raw: t}
			for _, n := range builtinNames {
				if strings.Contains(t, n.match) {
					b = Builtin{n.name, n.port, n.from, t}
					break
				}
			}
			rules = append(rules, b)
		}
	}
	return
}

// BasePath is overridable for tests.
var BasePath = NftBase

func ReadBase() (string, []Builtin) {
	b, err := os.ReadFile(BasePath)
	if err != nil {
		return "", nil
	}
	return ParseBase(string(b))
}

// ---- listening ports ----

// Listener is a socket waiting for connections from the network (not only from this computer).
type Listener struct {
	Proto string `json:"proto"`
	Addr  string `json:"addr"`
	Port  int    `json:"port"`
}

// ParseListeners reads `ss -H -tuln`: sockets that are not bound to the loopback address.
func ParseListeners(out string) []Listener {
	var ls []Listener
	seen := map[string]bool{}
	for _, l := range strings.Split(out, "\n") {
		f := strings.Fields(l)
		if len(f) < 5 {
			continue
		}
		local := f[4]
		i := strings.LastIndex(local, ":")
		if i < 0 {
			continue
		}
		host, ps := strings.Trim(local[:i], "[]"), local[i+1:]
		if host == "127.0.0.1" || host == "::1" || strings.HasPrefix(host, "127.") || strings.HasPrefix(host, "127.0.0.53") {
			continue
		}
		port, err := strconv.Atoi(ps)
		if err != nil {
			continue
		}
		proto := strings.TrimSuffix(f[0], "6")
		key := proto + ps
		if seen[key] {
			continue
		}
		seen[key] = true
		ls = append(ls, Listener{Proto: proto, Addr: host, Port: port})
	}
	sort.Slice(ls, func(i, j int) bool { return ls[i].Port < ls[j].Port })
	return ls
}

func ReadListeners() []Listener {
	out, err := run("ss", "-H", "-tuln")
	if err != nil {
		return nil
	}
	return ParseListeners(out)
}

// Covers says whether an allow rule lets that port in.
func (r Rule) Covers(l Listener) bool {
	if r.Paused || (r.Proto != "both" && r.Proto != l.Proto) {
		return false
	}
	lo, hi, err := parsePorts(r.Port)
	return err == nil && l.Port >= lo && l.Port <= hi
}
