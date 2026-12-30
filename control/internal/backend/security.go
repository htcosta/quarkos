package backend

import (
	"context"
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"time"
)

// The Security section: a list of things that are true of this machine right now, and the three
// checks quarkos can run: its own audit of the hardening (quarkos check audit), a scan of
// everything installed for known vulnerabilities (grype) and a scan of the home folder for
// credentials left lying around (betterleaks). The two scans are the ones the login summary
// (quarkos status) already runs twice a day; this section reads their results and can start them
// now.

// PostureItem is one line of "this machine, right now".
type PostureItem struct {
	Name   string `json:"name"`
	Detail string `json:"detail"`
	State  string `json:"state"` // ok, warn, bad, unknown
}

func readFile(p string) string { b, _ := os.ReadFile(p); return string(b) }

// ParseSecureBoot reads the EFI variable: four bytes of attributes, then 1 when Secure Boot is on.
func ParseSecureBoot(b []byte) (on, known bool) {
	if len(b) < 5 {
		return false, false
	}
	return b[4] == 1, true
}

// ParseLockdown reads /sys/kernel/security/lockdown ("none [integrity] confidentiality").
func ParseLockdown(s string) string {
	if i := strings.Index(s, "["); i >= 0 {
		if j := strings.Index(s[i:], "]"); j > 0 {
			return s[i+1 : i+j]
		}
	}
	return ""
}

// HasCrypt is true when `lsblk -J -o NAME,TYPE` lists a crypt device (the unlocked LUKS volume).
func HasCrypt(js string) bool {
	var v struct {
		Blockdevices []json.RawMessage `json:"blockdevices"`
	}
	if json.Unmarshal([]byte(js), &v) != nil {
		return strings.Contains(js, `"crypt"`)
	}
	return strings.Contains(js, `"type":"crypt"`) || strings.Contains(js, `"type": "crypt"`)
}

func unitActive(name string) bool {
	out, _ := run("systemctl", "is-active", name)
	return strings.TrimSpace(out) == "active"
}

// ReadPosture checks this machine. It needs no administrator.
func ReadPosture() []PostureItem {
	var ps []PostureItem
	add := func(name, detail, state string) { ps = append(ps, PostureItem{name, detail, state}) }

	if b, err := os.ReadFile(filepath.Join(SysRoot, "firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c")); err != nil {
		add("Secure Boot", "not readable (no UEFI, or a virtual machine)", "unknown")
	} else if on, known := ParseSecureBoot(b); !known {
		add("Secure Boot", "unknown", "unknown")
	} else if on {
		d := "on"
		if l := ParseLockdown(readFile(filepath.Join(SysRoot, "kernel/security/lockdown"))); l != "" {
			d += ", kernel lockdown: " + l
		}
		add("Secure Boot", d, "ok")
	} else {
		add("Secure Boot", "OFF in the firmware", "bad")
	}

	enf := strings.TrimSpace(readFile(filepath.Join(SysRoot, "fs/selinux/enforce")))
	pol := ""
	for _, l := range strings.Split(readFile("/etc/selinux/config"), "\n") {
		if v, ok := strings.CutPrefix(l, "SELINUXTYPE="); ok {
			pol = v
		}
	}
	switch enf {
	case "1":
		add("SELinux", "enforcing, policy "+pol, "ok")
	case "0":
		add("SELinux", "PERMISSIVE: it logs but blocks nothing", "bad")
	default:
		add("SELinux", "not active", "bad")
	}

	if out, err := run("lsblk", "-J", "-o", "NAME,TYPE"); err == nil && HasCrypt(out) {
		add("Disk", "encrypted (LUKS)", "ok")
	} else {
		add("Disk", "no encrypted volume found", "warn")
	}

	if pol, _ := ReadBase(); pol == "drop" && unitActive("nftables.service") {
		add("Firewall", "active, incoming blocked unless allowed", "ok")
	} else if pol == "" {
		if _, err := os.ReadFile(BasePath); err != nil && !os.IsNotExist(err) {
			add("Firewall", "the rules file cannot be read by you ("+err.Error()+"): the firewall may well be fine", "warn")
		} else {
			add("Firewall", "no rules file", "bad")
		}
	} else {
		add("Firewall", "not active", "bad")
	}

	if unitActive("usbguard.service") {
		add("USB guard", "on", "ok")
	} else {
		add("USB guard", "not running: any USB device is accepted", "bad")
	}

	// bootupd refuses to update the boot loader when the firmware does not trust Microsoft's 2023
	// Secure Boot certificate: the unit then fails at every boot
	if out, _ := run("systemctl", "is-failed", "bootloader-update.service"); strings.TrimSpace(out) == "failed" {
		add("Boot loader", "updates are blocked: bootloader-update.service failed, usually because the firmware lacks the 2023 Secure Boot certificate (see Hardware: firmware)", "warn")
	}

	// /etc against the baseline taken after the install (quarkos check etc, a root timer)
	switch d := ReadEtcDrift(); {
	case !d.Known:
		add("/etc", "no scan yet (a timer runs it after the start)", "unknown")
	case d.Watched > 0:
		add("/etc", strconv.Itoa(d.Changed)+" changed since the install, "+strconv.Itoa(d.Watched)+" in places that matter", "bad")
	case d.Changed > 0:
		add("/etc", strconv.Itoa(d.Changed)+" changed since the install", "warn")
	default:
		add("/etc", "no change since the install", "ok")
	}

	if out, _ := run("systemctl", "--failed", "--no-legend", "--plain"); strings.TrimSpace(out) == "" {
		add("Services", "none failed", "ok")
	} else {
		n := len(strings.Split(strings.TrimSpace(out), "\n"))
		add("Services", strconv.Itoa(n)+" failed (systemctl --failed)", "warn")
	}
	return ps
}

// the audit

// AuditResult is one run of quarkos check audit.
type AuditResult struct {
	At    time.Time `json:"at"`
	OK    int       `json:"ok"`
	Fail  int       `json:"fail"`
	Skip  int       `json:"skip"`
	Fails []string  `json:"fails"` // "section: what failed"
}

var (
	auditLine = regexp.MustCompile(`^\s+(OK|FAIL|SKIP)\s+(.*)$`)
	auditSum  = regexp.MustCompile(`^(\d+) OK, (\d+) FAIL, (\d+) SKIP`)
)

// ParseAudit reads the output of quarkos check audit.
func ParseAudit(out string) AuditResult {
	var r AuditResult
	section := ""
	for _, l := range strings.Split(out, "\n") {
		switch {
		case auditSum.MatchString(l):
			g := auditSum.FindStringSubmatch(l)
			r.OK, _ = strconv.Atoi(g[1])
			r.Fail, _ = strconv.Atoi(g[2])
			r.Skip, _ = strconv.Atoi(g[3])
		case auditLine.MatchString(l):
			g := auditLine.FindStringSubmatch(l)
			if g[1] == "FAIL" {
				r.Fails = append(r.Fails, section+": "+g[2])
			}
		case strings.TrimSpace(l) != "" && !strings.HasPrefix(l, " "):
			section = strings.TrimSpace(l)
		}
	}
	return r
}

// ControlStateDir is overridable for tests.
var ControlStateDir = func() string { return filepath.Dir(StatePath()) }

func auditPath() string { return filepath.Join(ControlStateDir(), "audit.json") }

func LoadAudit() (AuditResult, bool) {
	var r AuditResult
	b, err := os.ReadFile(auditPath())
	if err != nil || json.Unmarshal(b, &r) != nil {
		return r, false
	}
	return r, true
}

// RunAudit runs quarkos check audit as the person at the keyboard (checks that need root say
// SKIP) and keeps the result.
func RunAudit() (AuditResult, error) {
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Minute)
	defer cancel()
	// exit status 1 means "something failed": the output is still the answer
	out, err := exec.CommandContext(ctx, "/usr/bin/quarkos", "check", "audit", "--plain").Output()
	if len(out) == 0 && err != nil {
		return AuditResult{}, err
	}
	r := ParseAudit(string(out))
	r.At = time.Now()
	if b, e := json.MarshalIndent(r, "", "  "); e == nil {
		_ = writeFileAtomic(auditPath(), append(b, '\n'), 0o600)
	}
	return r, nil
}

// the scans

// Incident is one finding of a scan, in the words of the login summary's state file.
type Incident struct {
	Kind   string `json:"kind"`   // vulnerability or secret
	ID     string `json:"id"`     // CVE id, or the rule that matched
	Level  string `json:"level"`  // High, Critical, or ""
	What   string `json:"what"`   // package, or file
	Where  string `json:"where"`  // path
	Detail string `json:"detail"` // fix state, or line number
}

// ScanState is what quarkos-motd-gather found.
type ScanState struct {
	At             time.Time  `json:"at"`
	GrypeAvailable string     `json:"grype_available"` // true, false, pending, failed
	High           int        `json:"high"`
	Critical       int        `json:"critical"`
	SecretsAvail   string     `json:"secrets_available"`
	Secrets        int        `json:"secrets"`
	Incidents      []Incident `json:"incidents"`
}

// MotdStatePath is overridable for tests.
var MotdStatePath = func() string {
	base := os.Getenv("XDG_STATE_HOME")
	if base == "" {
		base = filepath.Join(os.Getenv("HOME"), ".local", "state")
	}
	return filepath.Join(base, "quarkos", "motd")
}

// ParseScanState reads the key=value lines and [section] blocks of the state file.
func ParseScanState(s string) ScanState {
	var st ScanState
	section := ""
	for _, l := range strings.Split(s, "\n") {
		l = strings.TrimRight(l, "\r")
		if strings.HasPrefix(l, "[") && strings.HasSuffix(l, "]") {
			section = l[1 : len(l)-1]
			continue
		}
		if section == "" {
			k, v, ok := strings.Cut(l, "=")
			if !ok {
				continue
			}
			n, _ := strconv.Atoi(v)
			switch k {
			case "scan_timestamp":
				st.At, _ = time.Parse(time.RFC3339, v)
			case "grype_available":
				st.GrypeAvailable = v
			case "grype_high":
				st.High = n
			case "grype_critical":
				st.Critical = n
			case "secrets_available":
				st.SecretsAvail = v
			case "secrets_findings":
				st.Secrets = n
			}
			continue
		}
		f := strings.Split(l, "\t")
		switch section {
		case "grype_incidents": // id, severity, name, path, fix state
			if len(f) >= 5 {
				st.Incidents = append(st.Incidents, Incident{Kind: "vulnerability", ID: f[0], Level: f[1], What: f[2], Where: f[3], Detail: f[4]})
			}
		case "secrets_incidents": // file, rule, line
			if len(f) >= 3 {
				st.Incidents = append(st.Incidents, Incident{Kind: "secret", ID: f[1], What: f[0], Where: f[0], Detail: "line " + f[2]})
			}
		}
	}
	return st
}

func LoadScanState() (ScanState, bool) {
	b, err := os.ReadFile(MotdStatePath())
	if err != nil {
		return ScanState{}, false
	}
	return ParseScanState(string(b)), true
}

// RunScans runs both scans now (the same script the daily timer runs, told to ignore how recent its
// last results are). It takes minutes.
func RunScans() error {
	cmd := exec.Command("/usr/libexec/quarkos/quarkos-motd-gather")
	cmd.Env = append(os.Environ(), "QUARKOS_MOTD_SCAN_MAX_AGE=0")
	return cmd.Run()
}
