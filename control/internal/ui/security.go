package ui

import (
	"fmt"
	"strings"
	"time"

	tea "github.com/charmbracelet/bubbletea"
	"github.com/charmbracelet/lipgloss"

	"quarkos/control/internal/backend"
)

type (
	secLoadMsg struct {
		posture []backend.PostureItem
		audit   backend.AuditResult
		haveA   bool
		scan    backend.ScanState
		haveS   bool
		etc     backend.EtcDrift
	}
	secAuditMsg struct {
		r   backend.AuditResult
		err error
	}
	secScanMsg struct{ err error }
	secEtcMsg  struct{ err error }
	secTickMsg struct{ gen int }
)

type secTab struct {
	posture    []backend.PostureItem
	audit      backend.AuditResult
	haveA      bool
	scan       backend.ScanState
	haveS      bool
	etc        backend.EtcDrift
	auditSince time.Time // zero when not running
	scanSince  time.Time
	cur        listCursor
	gen        int
	focused    bool
}

func newSecurity() *secTab { return &secTab{} }

func (t *secTab) Title() string     { return "Security" }
func (t *secTab) SelfPaneled() bool { return true }
func (t *secTab) Capturing() bool   { return false }
func (t *secTab) Init() tea.Cmd     { return t.load() }

func (t *secTab) Badge() (string, lipgloss.Style) {
	bad := 0
	for _, p := range t.posture {
		if p.State == "bad" {
			bad++
		}
	}
	switch {
	case bad > 0:
		return fmt.Sprintf("%d bad", bad), styBad
	case t.haveA && t.audit.Fail > 0:
		return fmt.Sprintf("%d fail", t.audit.Fail), styBad
	case t.haveS && t.scan.Critical > 0:
		return fmt.Sprintf("%d crit", t.scan.Critical), styBad
	case t.etc.Watched > 0:
		return fmt.Sprintf("%d etc", t.etc.Watched), styBad
	case t.haveS && t.scan.High > 0:
		return fmt.Sprintf("%d high", t.scan.High), styWarn
	case t.etc.Changed > 0:
		return fmt.Sprintf("%d etc", t.etc.Changed), styWarn
	case t.haveS && t.scan.Secrets > 0:
		return fmt.Sprintf("%d leak", t.scan.Secrets), styWarn
	}
	return "", styMuted
}

func (t *secTab) load() tea.Cmd {
	return func() tea.Msg {
		a, okA := backend.LoadAudit()
		s, okS := backend.LoadScanState()
		return secLoadMsg{backend.ReadPosture(), a, okA, s, okS, backend.ReadEtcDrift()}
	}
}

func (t *secTab) tick() tea.Cmd {
	gen := t.gen
	return tea.Tick(5*time.Second, func(time.Time) tea.Msg { return secTickMsg{gen} })
}

// finding is one row of the list at the bottom.
type finding struct{ tag, style, text, detail string }

func (t *secTab) findings() []finding {
	var fs []finding
	if t.haveA {
		for _, f := range t.audit.Fails {
			fs = append(fs, finding{"AUDIT", "bad", f, "quarkos check audit says this hardening check failed"})
		}
	}
	for _, f := range t.etc.Files {
		st, tag, what := "warn", "ETC", "changed or new"
		if f.Watched {
			st = "bad"
		}
		if f.Removed {
			what = "removed"
		}
		detail := "/etc/" + f.Path + " " + what + " since the baseline taken after the install"
		if f.Watched {
			detail += ", in a place that matters (PAM, units, kernel settings, SELinux, firewall, accounts...)"
		}
		fs = append(fs, finding{tag, st, "/etc/" + f.Path + "  " + what, detail + ". a accepts the present state."})
	}
	if t.haveS {
		for _, in := range t.scan.Incidents {
			switch in.Kind {
			case "vulnerability":
				st := "warn"
				if in.Level == "Critical" {
					st = "bad"
				}
				fs = append(fs, finding{strings.ToUpper(in.Level), st, in.ID + "  " + in.What, "fix: " + in.Detail + "   " + in.Where})
			default:
				fs = append(fs, finding{"SECRET", "warn", in.What, in.ID + ", " + in.Detail + " (the value is not stored)"})
			}
		}
	}
	return fs
}

func (t *secTab) Update(msg tea.Msg) (tab, tea.Cmd) {
	switch m := msg.(type) {
	case focusMsg:
		t.focused, t.gen = true, m.gen
		return t, tea.Batch(t.load(), t.tick())
	case blurMsg:
		t.focused = false
	case secTickMsg:
		if t.focused && m.gen == t.gen {
			return t, tea.Batch(t.load(), t.tick())
		}
	case secLoadMsg:
		t.posture, t.audit, t.haveA, t.scan, t.haveS, t.etc = m.posture, m.audit, m.haveA, m.scan, m.haveS, m.etc
		t.cur.clamp(len(t.findings()), 8)
	case secAuditMsg:
		t.auditSince = time.Time{}
		if m.err != nil {
			return t, fail(fmt.Errorf("the audit could not run: %v", m.err))
		}
		t.audit, t.haveA = m.r, true
		return t, status(fmt.Sprintf("Audit finished: %d ok, %d failed, %d skipped.", m.r.OK, m.r.Fail, m.r.Skip))
	case secScanMsg:
		t.scanSince = time.Time{}
		if m.err != nil {
			return t, tea.Batch(t.load(), fail(fmt.Errorf("the scans did not finish: %v", m.err)))
		}
		return t, tea.Batch(t.load(), status("The vulnerability and secrets scans finished."))
	case secEtcMsg:
		if m.err != nil {
			return t, tea.Batch(t.load(), fail(fmt.Errorf("/etc was not accepted: %v", m.err)))
		}
		return t, tea.Batch(t.load(), status("The present state of /etc is the new baseline."))
	case tea.KeyMsg:
		return t.key(m.String())
	}
	return t, nil
}

func (t *secTab) key(k string) (tab, tea.Cmd) {
	n := len(t.findings())
	switch {
	case isUp(k):
		t.cur.move(-1, n, 8)
	case isDown(k):
		t.cur.move(1, n, 8)
	case k == "r":
		return t, t.load()
	case k == "c":
		if !t.auditSince.IsZero() {
			return t, status("The audit is already running.")
		}
		t.auditSince = time.Now()
		return t, func() tea.Msg { r, err := backend.RunAudit(); return secAuditMsg{r, err} }
	case k == "a":
		if t.etc.Changed == 0 {
			return t, status("Nothing in /etc has changed since the baseline.")
		}
		return t, tea.ExecProcess(backend.EtcDriftAcceptCommand(), func(err error) tea.Msg { return secEtcMsg{err} })
	case k == "s":
		if !t.scanSince.IsZero() {
			return t, status("The scans are already running.")
		}
		t.scanSince = time.Now()
		return t, func() tea.Msg { return secScanMsg{backend.RunScans()} }
	}
	return t, nil
}

func (t *secTab) Help() string {
	return "↑↓ select  ·  c run the audit  ·  s run the scans  ·  m more  ·  a accept the changes in /etc  ·  r refresh"
}

func stateGlyph(s string) string {
	switch s {
	case "ok":
		return styGood.Render("✓")
	case "warn":
		return styWarn.Render(glyphWarn)
	case "bad":
		return styBad.Render("✗")
	}
	return styMuted.Render("?")
}

func (t *secTab) posturePanel(w, h int) string {
	var rows []string
	for _, p := range t.posture {
		rows = append(rows, fit(stateGlyph(p.State)+" "+pad(p.Name, 12)+styMuted.Render(p.Detail), w-4))
	}
	if len(rows) == 0 {
		rows = []string{styMuted.Render("checking...")}
	}
	return panel("This machine, right now", styMuted.Render("checked live"), strings.Join(rows, "\n"), w, h, false)
}

func (t *secTab) scansPanel(w, h int) string {
	ago := func(at time.Time) string { return backend.Ago(at, time.Now()) }
	var rows []string
	// the audit
	switch {
	case !t.auditSince.IsZero():
		rows = append(rows, styMuted.Render(glyphNote)+" "+pad("Audit", 18)+styWarn.Render("running... "+time.Since(t.auditSince).Round(time.Second).String()))
	case !t.haveA:
		rows = append(rows, styMuted.Render(glyphNote+" "+pad("Audit", 18)+"never run here, c runs it"))
	case t.audit.Fail > 0:
		rows = append(rows, styBad.Render("✗")+" "+pad("Audit", 18)+styBad.Render(fmt.Sprintf("%d failed", t.audit.Fail))+fmt.Sprintf(", %d ok, %d skipped  ", t.audit.OK, t.audit.Skip)+styMuted.Render(ago(t.audit.At)))
	default:
		rows = append(rows, styGood.Render("✓")+" "+pad("Audit", 18)+fmt.Sprintf("%d ok, 0 failed, %d skipped  ", t.audit.OK, t.audit.Skip)+styMuted.Render(ago(t.audit.At)))
	}
	// /etc against the baseline taken after the install (quarkos check etc)
	switch {
	case !t.etc.Known:
		rows = append(rows, styMuted.Render(glyphNote+" "+pad("/etc", 18)+"no scan yet (a timer runs it after the start)"))
	case t.etc.Watched > 0:
		rows = append(rows, styBad.Render("✗")+" "+pad("/etc", 18)+styBad.Render(fmt.Sprintf("%d changed, %d in places that matter", t.etc.Changed, t.etc.Watched))+"  "+styMuted.Render("a accepts"))
	case t.etc.Changed > 0:
		rows = append(rows, styWarn.Render(glyphWarn)+" "+pad("/etc", 18)+styWarn.Render(fmt.Sprintf("%d changed", t.etc.Changed))+"  "+styMuted.Render("a accepts"))
	default:
		rows = append(rows, styGood.Render("✓")+" "+pad("/etc", 18)+"no change since the install")
	}
	// grype
	switch {
	case !t.scanSince.IsZero():
		rows = append(rows, styMuted.Render(glyphNote)+" "+pad("Vulnerabilities", 18)+styWarn.Render("scanning... "+time.Since(t.scanSince).Round(time.Second).String()))
	case !t.haveS || t.scan.GrypeAvailable == "false" || t.scan.GrypeAvailable == "":
		rows = append(rows, styMuted.Render(glyphNote+" "+pad("Vulnerabilities", 18)+"no result yet, s scans now"))
	case t.scan.Critical > 0:
		rows = append(rows, styBad.Render("✗")+" "+pad("Vulnerabilities", 18)+styBad.Render(fmt.Sprintf("%d critical", t.scan.Critical))+fmt.Sprintf(", %d high  ", t.scan.High)+styMuted.Render(ago(t.scan.At)))
	case t.scan.High > 0:
		rows = append(rows, styWarn.Render(glyphWarn)+" "+pad("Vulnerabilities", 18)+"0 critical, "+styWarn.Render(fmt.Sprintf("%d high", t.scan.High))+"  "+styMuted.Render(ago(t.scan.At)))
	default:
		rows = append(rows, styGood.Render("✓")+" "+pad("Vulnerabilities", 18)+"0 critical, 0 high  "+styMuted.Render(ago(t.scan.At)))
	}
	// betterleaks
	switch {
	case !t.scanSince.IsZero():
		rows = append(rows, styMuted.Render(glyphNote)+" "+pad("Secrets", 18)+styWarn.Render("scanning..."))
	case !t.haveS || t.scan.SecretsAvail == "" || t.scan.SecretsAvail == "false":
		rows = append(rows, styMuted.Render(glyphNote+" "+pad("Secrets", 18)+"no result yet, s scans now"))
	case t.scan.SecretsAvail == "failed":
		rows = append(rows, styWarn.Render(glyphWarn)+" "+pad("Secrets", 18)+styWarn.Render("the last scan failed"))
	case t.scan.Secrets > 0:
		rows = append(rows, styWarn.Render(glyphWarn)+" "+pad("Secrets", 18)+styWarn.Render(fmt.Sprintf("%d in your home folder", t.scan.Secrets))+"  "+styMuted.Render(ago(t.scan.At)))
	default:
		rows = append(rows, styGood.Render("✓")+" "+pad("Secrets", 18)+"0 found  "+styMuted.Render(ago(t.scan.At)))
	}
	rows = append(rows, "", styMuted.Render("/etc: the files that differ from the image since the install (quarkos check etc)."),
		styMuted.Render("Audit: the hardening of the image. Vulnerabilities (grype): everything installed against"),
		styMuted.Render("the known-vulnerability list. Secrets (betterleaks): keys and tokens left in your home folder."),
		styMuted.Render("The two scans read many files: they run at low priority, daily, and when you press s."))
	for i := range rows {
		rows[i] = fit(rows[i], w-4)
	}
	return panel("Checks", styMuted.Render("c audit  s scans"), strings.Join(rows, "\n"), w, h, false)
}

func (t *secTab) findingsPanel(w, h int) string {
	fs := t.findings()
	var rows []string
	if len(fs) == 0 {
		msg := "Nothing to report from the last audit and scans."
		if !t.haveA && !t.haveS {
			msg = "No results yet. c runs the audit, s runs the scans."
		}
		rows = []string{styGood.Render(msg)}
	} else {
		vis := max(h-2-2, 1)
		s, e := t.cur.window(len(fs), vis)
		for i := s; i < e; i++ {
			f := fs[i]
			tag := styWarn.Render(pad(f.tag, 9))
			if f.style == "bad" {
				tag = styBad.Render(pad(f.tag, 9))
			}
			sel := i == t.cur.pos
			txt := f.text
			if sel {
				txt = styBold.Render(txt)
			}
			rows = append(rows, fit(marker(sel)+tag+txt, w-4))
		}
		if t.cur.pos < len(fs) {
			rows = append(rows, "", fit(styMuted.Render(fs[t.cur.pos].detail), w-4))
		}
	}
	return panel("Findings", fmt.Sprint(len(fs)), strings.Join(rows, "\n"), w, h, true)
}

func (t *secTab) View(w, h int) string {
	topH := min(max(len(t.posture)+2, 12), h/2)
	var top string
	if w >= 110 {
		lw := (w - 1) * 42 / 100
		top = joinH(1, t.posturePanel(lw, topH), t.scansPanel(w-lw-1, topH))
	} else {
		top = t.posturePanel(w, topH)
	}
	return top + "\n" + t.findingsPanel(w, h-topH)
}
