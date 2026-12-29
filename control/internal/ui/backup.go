package ui

import (
	"fmt"
	"os"
	"os/exec"
	"os/user"
	"path/filepath"
	"strconv"
	"strings"
	"time"

	"github.com/charmbracelet/bubbles/textinput"
	tea "github.com/charmbracelet/bubbletea"
	"github.com/charmbracelet/lipgloss"

	"quarkos/control/internal/backend"
)

type (
	bkLoadMsg struct {
		jobs   []backend.BackupJob
		sched  map[string]backend.Schedule
		has    map[string]bool
		legacy map[string]bool // the keys are still in the old plain file
	}
	bkSnapMsg struct {
		id    string
		snaps []backend.Snapshot
		err   error
	}
	bkDoneMsg struct{ err error }
	bkTickMsg struct{ gen int }
)

const (
	bpJobs = iota
	bpEdit
	bpSnaps
	bpCount
)

// the fields of the edit form, in order
var bkFields = []string{"name", "folders", "leaves out", "endpoint", "bucket", "prefix", "access key", "secret key", "password", "time", "only on mains", "keep (d w m)"}

type bkTab struct {
	jobs     []backend.BackupJob
	sched    map[string]backend.Schedule
	has      map[string]bool
	legacy   map[string]bool
	cur      listCursor
	draft    backend.BackupJob // the form
	isNew    bool
	escAsked bool // the form was asked to close with unsaved changes
	dirty    bool
	sec      backend.Secrets // typed, not saved yet
	field    int
	typing   bool
	input    textinput.Model
	err      string

	snaps    []backend.Snapshot
	snapFor  string
	snapErr  string
	snapBusy bool
	sc       listCursor

	focus   int
	confirm string // "delete", "forget" or ""
	gen     int
	focused bool

	flow adminFlow
	// the file of the user's runtime folder that holds the keys for the one step that encrypts them
	tmp   string
	after func() error // what is done once the administrator step succeeded (save the job, remove it)
	card  []string     // the recovery card: shown once after the keys were encrypted
}

func newBackup() *bkTab {
	in := textinput.New()
	in.Prompt = "> "
	return &bkTab{input: in, sched: map[string]backend.Schedule{}, has: map[string]bool{}}
}

func (t *bkTab) Title() string     { return "Backup" }
func (t *bkTab) SelfPaneled() bool { return true }

// Two panels move with Tab and the arrows: the list of jobs and the snapshots. The edit form is not
// a panel: it opens over the details (e, Enter or n), takes every key while it is open and closes
// with Esc, so the page never opens inside it.
func (t *bkTab) Panels() int { return 2 }
func (t *bkTab) PanelIndex() int {
	if t.focus == bpSnaps {
		return 1
	}
	return 0
}

// Crumb is the part of the way here that this page adds to the top line.
func (t *bkTab) Crumb() string {
	where := "Jobs"
	switch t.focus {
	case bpEdit:
		where = "Edit"
	case bpSnaps:
		where = "Snapshots"
	}
	if j, ok := t.selected(); ok && !t.isNew {
		return where + " › " + j.Name
	}
	return where
}

func (t *bkTab) Capturing() bool {
	return t.typing || t.confirm != "" || t.flow.open || len(t.card) > 0 || t.focus == bpEdit
}
func (t *bkTab) Init() tea.Cmd { return t.load() }

func (t *bkTab) Badge() (string, lipgloss.Style) {
	for _, j := range t.jobs {
		if s := t.sched[j.ID]; s.Result != "" && s.Result != "success" {
			return "failed", styBad
		}
	}
	if len(t.jobs) > 0 {
		return "ok", styGood
	}
	return "", styMuted
}

func (t *bkTab) load() tea.Cmd {
	return func() tea.Msg {
		js := backend.LoadJobs()
		m := bkLoadMsg{jobs: js, sched: map[string]backend.Schedule{}, has: map[string]bool{}, legacy: map[string]bool{}}
		for _, j := range js {
			m.sched[j.ID] = backend.ReadSchedule(j)
			m.has[j.ID] = backend.HasSecrets(j.ID)
			m.legacy[j.ID] = backend.HasLegacySecrets(j.ID) && !backend.HasCredential(j.ID)
		}
		return m
	}
}

func (t *bkTab) loadSnaps(j backend.BackupJob) tea.Cmd {
	t.snapBusy, t.snapFor = true, j.ID
	return func() tea.Msg {
		ss, err := backend.ReadSnapshots(j)
		return bkSnapMsg{j.ID, ss, err}
	}
}

func (t *bkTab) tick() tea.Cmd {
	gen := t.gen
	return tea.Tick(20*time.Second, func(time.Time) tea.Msg { return bkTickMsg{gen} })
}

func (t *bkTab) selected() (backend.BackupJob, bool) {
	if t.isNew {
		return t.draft, true
	}
	if t.cur.pos >= 0 && t.cur.pos < len(t.jobs) {
		return t.jobs[t.cur.pos], true
	}
	return backend.BackupJob{}, false
}

func (t *bkTab) edit(j backend.BackupJob) {
	t.draft, t.dirty, t.sec, t.err, t.isNew = j, false, backend.Secrets{}, "", false
}

func (t *bkTab) Update(msg tea.Msg) (tab, tea.Cmd) {
	switch m := msg.(type) {
	case focusMsg:
		t.focused, t.gen = true, m.gen
		return t, tea.Batch(t.load(), t.tick())
	case blurMsg:
		t.focused = false
	case bkTickMsg:
		if t.focused && m.gen == t.gen {
			return t, tea.Batch(t.load(), t.tick())
		}
	case bkLoadMsg:
		t.jobs, t.sched, t.has, t.legacy = m.jobs, m.sched, m.has, m.legacy
		t.cur.clamp(len(t.jobs), 6)
		if !t.dirty && !t.isNew {
			if j, ok := t.selected(); ok {
				t.draft = j
				if t.snapFor != j.ID && !t.snapBusy && m.has[j.ID] {
					return t, t.loadSnaps(j)
				}
			}
		}
	case bkSnapMsg:
		t.snapBusy = false
		if m.id != t.snapFor {
			return t, nil
		}
		if m.err != nil {
			t.snapErr, t.snaps = m.err.Error(), nil
			return t, nil
		}
		t.snapErr, t.snaps = "", m.snaps
		t.sc.clamp(len(t.snaps), 6)
	case adminDoneMsg:
		if m.owner != "backup" {
			return t, nil
		}
		t.flow.close()
		t.removeTmp()
		if m.err != nil {
			t.after = nil
			return t, fail(m.err)
		}
		cmds := []tea.Cmd{t.load(), status("Done.")}
		if t.after != nil {
			if err := t.after(); err != nil {
				cmds = append(cmds, fail(err))
			}
			t.after = nil
		}
		t.snapFor = ""
		return t, tea.Batch(cmds...)
	case bkDoneMsg:
		cmds := []tea.Cmd{t.load()}
		if j, ok := t.selected(); ok && !t.isNew {
			t.snapFor = ""
			cmds = append(cmds, t.loadSnaps(j))
		}
		if m.err != nil {
			cmds = append(cmds, fail(m.err))
		}
		return t, tea.Batch(cmds...)
	case tea.KeyMsg:
		return t.key(m)
	}
	return t, nil
}

// inTerminal runs a command with the interface suspended, so its output is read, and waits for
// Enter.
func (t *bkTab) inTerminal(j backend.BackupJob, script string) tea.Cmd {
	c := exec.Command("sh", "-c", script+`; rc=$?; echo; printf 'Press Enter to go back to quarkos-control... '; read _; exit $rc`)
	return tea.ExecProcess(c, func(err error) tea.Msg { return bkDoneMsg{err} })
}

func (t *bkTab) key(m tea.KeyMsg) (tab, tea.Cmd) {
	k := m.String()
	if len(t.card) > 0 {
		t.card = nil // any key closes the recovery card
		return t, nil
	}
	if t.flow.open {
		if k == "esc" || k == "n" {
			t.removeTmp()
			t.after = nil
		}
		return t, t.flow.key(k)
	}
	if t.typing {
		switch k {
		case "esc":
			t.typing = false
		case "enter":
			t.finishField(strings.TrimSpace(t.input.Value()))
			t.typing = false
		default:
			var c tea.Cmd
			t.input, c = t.input.Update(m)
			return t, c
		}
		return t, nil
	}
	if t.confirm != "" {
		c := t.confirm
		t.confirm = ""
		if k != "y" {
			return t, nil
		}
		j, _ := t.selected()
		switch c {
		case "delete":
			var keep []backend.BackupJob
			for _, x := range t.jobs {
				if x.ID != j.ID {
					keep = append(keep, x)
				}
			}
			t.snapFor, t.snaps = "", nil
			t.after = func() error {
				backend.RemoveLegacyUserUnits(j)
				backend.RemoveLegacySecrets(j.ID)
				return backend.SaveJobs(keep)
			}
			t.flow.ask("backup", backend.RemoveSteps(j))
		case "forget":
			if t.sc.pos < len(t.snaps) {
				return t, t.inTerminal(j, j.ResticScript(selfPath(), curUser(), "forget", "--prune", t.snaps[t.sc.pos].ID))
			}
		}
		return t, nil
	}
	switch k {
	case "tab", "shift+tab":
		if t.focus == bpEdit { // in the form Tab moves to the next field
			if k == "tab" {
				t.field = min(t.field+1, len(bkFields)-1)
			} else {
				t.field = max(t.field-1, 0)
			}
			return t, nil
		}
		if t.focus == bpJobs {
			t.focus = bpSnaps
		} else {
			t.focus = bpJobs
		}
		return t, nil
	case "esc":
		if t.focus == bpEdit {
			if t.dirty && !t.escAsked {
				t.escAsked = true
				return t, fail(fmt.Errorf("unsaved changes: A saves them, Esc again closes without saving"))
			}
			t.closeForm()
			return t, nil
		}
	case "n":
		d := backend.DefaultJob()
		d.ID = backend.NewJobID(t.jobs, d.Name)
		t.draft, t.isNew, t.dirty, t.sec, t.err = d, true, true, backend.Secrets{}, ""
		t.focus, t.field, t.escAsked = bpEdit, 0, false
		return t, nil
	case "A":
		return t.save()
	case "r":
		return t, t.load()
	}
	switch t.focus {
	case bpJobs:
		return t.jobKey(k)
	case bpEdit:
		return t.formKey(k)
	default:
		return t.snapKey(k)
	}
}

func (t *bkTab) jobKey(k string) (tab, tea.Cmd) {
	j, ok := t.selected()
	switch {
	case isUp(k):
		t.cur.move(-1, len(t.jobs), 6)
		t.isNew = false
		return t, t.pick()
	case isDown(k):
		t.cur.move(1, len(t.jobs), 6)
		t.isNew = false
		return t, t.pick()
	case k == "R" && t.isNew:
		return t, fail(fmt.Errorf("save the new job first (A), then R backs it up"))
	case !ok || t.isNew:
		return t, nil
	case k == "enter" || k == "e":
		t.focus, t.escAsked = bpEdit, false
	case k == "R" || k == "b":
		return t, t.runNow(j)
	case k == "space" || k == " ":
		if !t.has[j.ID] {
			return t, fail(fmt.Errorf("set the keys and the repository password first"))
		}
		steps, err := backend.ScheduleSteps(j, curUser(), !t.sched[j.ID].Enabled)
		if err != nil {
			return t, fail(err)
		}
		t.flow.ask("backup", steps)
	case k == "d":
		t.confirm = "delete"
	case k == "c":
		return t, t.inTerminal(j, j.ResticScript(selfPath(), curUser(), "check"))
	case k == "p":
		return t, t.inTerminal(j, j.ResticScript(selfPath(), curUser(), j.ForgetArgs(true)...))
	case k == "S":
		return t, t.inTerminal(j, j.SnapshotsScript(selfPath(), curUser()))
	case k == "m" && t.legacy[j.ID]:
		return t.migrate(j)
	}
	return t, nil
}

func (t *bkTab) pick() tea.Cmd {
	if t.dirty || t.cur.pos >= len(t.jobs) {
		return nil
	}
	j := t.jobs[t.cur.pos]
	t.draft = j
	t.snaps, t.snapErr, t.snapFor = nil, "", ""
	if t.has[j.ID] {
		return t.loadSnaps(j)
	}
	return nil
}

// runNow starts the backup service (the same thing the timer starts) and shows its log.
func (t *bkTab) runNow(j backend.BackupJob) tea.Cmd {
	if !t.has[j.ID] || t.legacy[j.ID] {
		return fail(fmt.Errorf("the keys must be stored encrypted first (m on a job whose keys are in the old plain file, or save the job again with its keys)"))
	}
	if t.sched[j.ID].Next.IsZero() && !t.sched[j.ID].Enabled {
		return fail(fmt.Errorf("the schedule is not installed: space installs it"))
	}
	return t.inTerminal(j, j.ServiceScript())
}

// selfPath is the program that the service runs: the installed one.
func selfPath() string {
	if p, err := os.Executable(); err == nil && !strings.Contains(p, "go-build") {
		return p
	}
	return "/usr/bin/quarkos-control"
}

func curUser() string {
	if u, err := user.Current(); err == nil {
		return u.Username
	}
	return os.Getenv("USER")
}

func (t *bkTab) removeTmp() {
	if t.tmp != "" {
		_ = os.Remove(t.tmp)
		t.tmp = ""
	}
}

// migrate moves the keys of a job from the old plain file into the encrypted store and installs the
// system schedule in the place of the user timer.
func (t *bkTab) migrate(j backend.BackupJob) (tab, tea.Cmd) {
	sec, ok := backend.LoadSecrets(j.ID)
	if !ok || !sec.Complete() {
		return t, fail(fmt.Errorf("the old keys file is incomplete: save the job again with its keys"))
	}
	tmp, err := backend.WriteSecretsTemp(j.ID, sec)
	if err != nil {
		return t, fail(err)
	}
	t.tmp = tmp
	sch, err := backend.ScheduleSteps(j, curUser(), true)
	if err != nil {
		t.removeTmp()
		return t, fail(err)
	}
	plain := filepath.Join(backend.BackupDir(), j.ID+".env")
	t.after = func() error {
		backend.RemoveLegacyUserUnits(j)
		t.card = backend.RecoveryCard(j, sec)
		return nil
	}
	t.flow.ask("backup", append([]backend.AdminStep{backend.EncryptStep(j.ID, tmp, plain)}, sch...))
	return t, nil
}

func shq(s string) string { return "'" + strings.ReplaceAll(s, "'", `'\''`) + "'" }

func (t *bkTab) snapKey(k string) (tab, tea.Cmd) {
	j, ok := t.selected()
	if !ok || t.isNew {
		return t, nil
	}
	switch {
	case isUp(k):
		t.sc.move(-1, len(t.snaps), 6)
	case isDown(k):
		t.sc.move(1, len(t.snaps), 6)
	case k == "enter" || k == "b":
		if t.sc.pos < len(t.snaps) {
			return t, t.inTerminal(j, j.ResticScript(selfPath(), curUser(), "ls", "-l", t.snaps[t.sc.pos].ID)+" | ${PAGER:-less}")
		}
	case k == "R":
		if t.sc.pos < len(t.snaps) {
			id := t.snaps[t.sc.pos].ID
			target := filepath.Join(os.Getenv("HOME"), "Restored", id)
			return t, t.inTerminal(j, "mkdir -p "+shq(target)+" && "+j.ResticScript(selfPath(), curUser(), "restore", id, "--target", target)+" && echo && echo 'Restored into '"+shq(target)+"' (nothing was overwritten).'")
		}
	case k == "d":
		if t.sc.pos < len(t.snaps) {
			t.confirm = "forget"
		}
	}
	return t, nil
}

// closeForm leaves the edit form for the list of jobs and drops what was typed and not saved.
func (t *bkTab) closeForm() {
	t.focus, t.escAsked = bpJobs, false
	t.isNew, t.dirty, t.sec, t.err = false, false, backend.Secrets{}, ""
	if j, ok := t.selected(); ok {
		t.draft = j
	}
}

func (t *bkTab) formKey(k string) (tab, tea.Cmd) {
	switch {
	case isUp(k):
		t.field = max(t.field-1, 0)
	case isDown(k):
		t.field = min(t.field+1, len(bkFields)-1)
	case k == "u":
		if t.isNew {
			t.isNew = false
			t.focus = bpJobs
		}
		t.dirty, t.sec = false, backend.Secrets{}
		if j, ok := t.selected(); ok {
			t.draft = j
		}
	case k == "enter" || k == " ":
		d := &t.draft
		switch t.field {
		case 10:
			d.OnlyOnAC = !d.OnlyOnAC
			t.dirty = true
			return t, nil
		}
		val := ""
		secret := false
		ph := ""
		switch t.field {
		case 0:
			val = d.Name
		case 1:
			val, ph = strings.Join(d.Paths, " "), "/home/you  /etc/quarkos"
		case 2:
			val, ph = strings.Join(d.Excludes, " "), ".cache node_modules"
		case 3:
			val, ph = d.Endpoint, "s3.eu-central-1.amazonaws.com"
		case 4:
			val, ph = d.Bucket, "my-backups"
		case 5:
			val, ph = d.Prefix, "laptop"
		case 6, 7, 8:
			secret, ph = true, "typed here; stored encrypted, shown once on the recovery card"
			if t.field == 8 && t.isNew {
				ph = "leave empty: a strong one is made and shown once"
			}
		case 9:
			val, ph = d.Time, "02:00"
		case 11:
			val, ph = fmt.Sprintf("%d %d %d", d.KeepDaily, d.KeepWeekly, d.KeepMonthly), "7 4 12"
		}
		t.input.SetValue(val)
		t.input.Placeholder = ph
		if secret {
			t.input.EchoMode = textinput.EchoPassword
		} else {
			t.input.EchoMode = textinput.EchoNormal
		}
		t.input.CursorEnd()
		t.input.Focus()
		t.typing = true
	}
	return t, nil
}

func (t *bkTab) finishField(v string) {
	d := &t.draft
	t.dirty = true
	switch t.field {
	case 0:
		d.Name = v
	case 1:
		d.Paths = strings.Fields(v)
	case 2:
		d.Excludes = strings.Fields(v)
	case 3:
		d.Endpoint = v
	case 4:
		d.Bucket = v
	case 5:
		d.Prefix = v
	case 6:
		t.sec.AccessKey = v
	case 7:
		t.sec.SecretKey = v
	case 8:
		t.sec.Password = v
	case 9:
		d.Time = v
	case 11:
		f := strings.Fields(v)
		if len(f) == 3 {
			d.KeepDaily, _ = strconv.Atoi(f[0])
			d.KeepWeekly, _ = strconv.Atoi(f[1])
			d.KeepMonthly, _ = strconv.Atoi(f[2])
		}
	}
}

func (t *bkTab) save() (tab, tea.Cmd) {
	if !t.dirty {
		return t, status("Nothing to save.")
	}
	j := t.draft
	if err := j.Validate(); err != nil {
		t.err = err.Error()
		return t, fail(err)
	}
	typed := t.sec.AccessKey != "" || t.sec.SecretKey != "" || t.sec.Password != ""
	needKeys := typed || !backend.HasSecrets(j.ID) || t.legacy[j.ID]
	sec := t.sec
	generated := false
	if needKeys {
		// a new job may leave the password empty: one is made, and shown once on the recovery card
		if t.isNew && sec.Password == "" && sec.AccessKey != "" && sec.SecretKey != "" {
			sec.Password, generated = backend.GeneratePassword(), true
		}
		if t.legacy[j.ID] && !typed {
			sec, _ = backend.LoadSecrets(j.ID)
		}
		if err := sec.Validate(); err != nil {
			t.err = err.Error() + " (the keys are stored encrypted and cannot be read back, so a change means typing all three again)"
			return t, fail(fmt.Errorf("%s", t.err))
		}
	}
	t.err = ""
	var all []backend.BackupJob
	replaced := false
	for _, x := range t.jobs {
		if x.ID == j.ID {
			x, replaced = j, true
		}
		all = append(all, x)
	}
	if !replaced {
		all = append(all, j)
	}
	enabled := t.sched[j.ID].Enabled || !replaced
	steps, err := backend.ScheduleSteps(j, curUser(), enabled)
	if err != nil {
		return t, fail(err)
	}
	if needKeys {
		tmp, err := backend.WriteSecretsTemp(j.ID, sec)
		if err != nil {
			return t, fail(err)
		}
		t.tmp = tmp
		plain := ""
		if t.legacy[j.ID] {
			plain = filepath.Join(backend.BackupDir(), j.ID+".env")
		}
		steps = append([]backend.AdminStep{backend.EncryptStep(j.ID, tmp, plain)}, steps...)
	}
	// the job is saved, and the card shown, only after the administrator step has worked
	t.after = func() error {
		t.dirty, t.isNew, t.sec, t.snapFor = false, false, backend.Secrets{}, ""
		t.focus = bpJobs // back to the list: R and space act on the job from there
		if needKeys {
			backend.RemoveLegacyUserUnits(j)
			if typed || generated {
				t.card = backend.RecoveryCard(j, sec)
			}
		}
		return backend.SaveJobs(all)
	}
	t.flow.ask("backup", steps)
	return t, nil
}

func (t *bkTab) Help() string {
	switch {
	case t.typing:
		return "enter accept  ·  esc cancel"
	case t.confirm != "":
		return "y yes  ·  any other key cancels"
	}
	if t.flow.open {
		return "enter ask for the password  ·  esc cancel"
	}
	if len(t.card) > 0 {
		return "any key closes the card"
	}
	switch t.focus {
	case bpEdit:
		return "↑↓ field  ·  enter change  ·  A save  ·  u undo  ·  esc close"
	case bpSnaps:
		return "↑↓ select  ·  enter browse  ·  R restore  ·  m more  ·  d delete this snapshot"
	}
	if j, ok := t.selected(); ok && t.legacy[j.ID] {
		return "m more (it holds the move of the keys into the encrypted store)  ·  R back up now  ·  e edit  ·  space pause or resume  ·  c check  ·  n new  ·  d remove job"
	}
	return "↑↓ select  ·  R back up now  ·  e edit  ·  m more  ·  space pause or resume  ·  c check  ·  n new  ·  p prune  ·  S refresh the list  ·  d remove job"
}

func (t *bkTab) jobsPanel(w, h int) string {
	var rows []string
	for i, j := range t.jobs {
		s := t.sched[j.ID]
		state := styGood.Render(glyphOK + " ")
		note := "next " + s.Next.Format("Jan 02 15:04")
		switch {
		case !s.Enabled:
			state, note = styWarn.Render(glyphWarn+" "), "paused"
		case s.Result != "" && s.Result != "success":
			state, note = styBad.Render("✗ "), "last run failed"
		case s.Next.IsZero():
			note = "scheduled"
		}
		if !t.has[j.ID] {
			state, note = styWarn.Render(glyphWarn+" "), "keys not set"
		} else if t.legacy[j.ID] {
			state, note = styWarn.Render(glyphWarn+" "), "keys in a plain file (m)"
		}
		sel := i == t.cur.pos && !t.isNew
		name := pad(j.Name, max(10, w-4-30))
		if sel && t.focus == bpJobs {
			name = styBold.Render(name)
		}
		rows = append(rows, fit(marker(sel && t.focus == bpJobs)+state+name+styMuted.Render(note), w-4))
	}
	if t.isNew {
		rows = append(rows, styAccent.Render("▸ new job (not saved yet)"))
	}
	if len(rows) == 0 {
		rows = []string{styMuted.Render("No backup job yet. n makes one."), "", styMuted.Render("Only S3 storage is supported (AWS, or any S3-compatible service).")}
	}
	if j, ok := t.selected(); ok && !t.isNew {
		s := t.sched[j.ID]
		last := "never"
		if !s.Last.IsZero() {
			last = backend.Ago(s.Last, time.Now())
		}
		rows = append(rows, "", kv("last run", last+"  "+styMuted.Render(dash(s.Result))))
	}
	return panel("Backup jobs", styMuted.Render("restic, S3 only"), strings.Join(rows, "\n"), w, h, t.focus == bpJobs)
}

// detailPanel is what the selected job is, read only; e opens the form.
func (t *bkTab) detailPanel(w, h int) string {
	j, ok := t.selected()
	if !ok || t.isNew {
		return panel("Job", "", styMuted.Render("Select a job, or n makes one."), w, h, false)
	}
	s := t.sched[j.ID]
	keys := styMuted.Render("not set")
	switch {
	case t.has[j.ID] && t.legacy[j.ID]:
		keys = styWarn.Render("in a plain file (m encrypts it)")
	case t.has[j.ID]:
		keys = "stored encrypted"
	}
	sched := fmt.Sprintf("every day %s", j.Time)
	if j.OnlyOnAC {
		sched += ", mains only"
	}
	if !s.Enabled {
		sched = styWarn.Render("paused")
	} else if !s.Next.IsZero() {
		sched += styMuted.Render("   next " + s.Next.Format("Jan 02 15:04"))
	}
	last := "never"
	if !s.Last.IsZero() {
		last = backend.Ago(s.Last, time.Now())
	}
	rows := []string{
		kv(pad("folders", 9), strings.Join(j.Paths, " ")),
		kv(pad("bucket", 9), j.Bucket+styMuted.Render("  "+j.Endpoint)),
		kv(pad("schedule", 9), sched),
		kv(pad("keep", 9), fmt.Sprintf("%d daily, %d weekly, %d monthly", j.KeepDaily, j.KeepWeekly, j.KeepMonthly)),
		kv(pad("keys", 9), keys),
		kv(pad("last run", 9), last+"  "+styMuted.Render(dash(s.Result))),
		"", styMuted.Render("e edits this job"),
	}
	for i := range rows {
		rows[i] = fit(rows[i], w-4)
	}
	return panel(j.Name, "", strings.Join(rows, "\n"), w, h, false)
}

func (t *bkTab) editPanel(w, h int) string {
	d := t.draft
	secState := func(set bool, typed string) string {
		switch {
		case typed != "":
			return styWarn.Render("typed, not saved yet")
		case set && t.legacy[d.ID]:
			return styWarn.Render("in a plain file in your home folder: m encrypts it")
		case set:
			return styGood.Render("stored encrypted with this machine's key")
		}
		return styMuted.Render("not set")
	}
	has := t.has[d.ID]
	vals := []string{
		d.Name, strings.Join(d.Paths, " "), strings.Join(d.Excludes, " "), d.Endpoint, d.Bucket, d.Prefix,
		secState(has, t.sec.AccessKey), secState(has, t.sec.SecretKey), secState(has, t.sec.Password), d.Time + styMuted.Render("  every day"),
		radio(d.OnlyOnAC, "yes") + "  " + radio(!d.OnlyOnAC, "no"), fmt.Sprintf("%d daily, %d weekly, %d monthly", d.KeepDaily, d.KeepWeekly, d.KeepMonthly),
	}
	var rows []string
	for i, f := range bkFields {
		v := vals[i]
		if t.typing && t.field == i {
			v = t.input.View()
		} else if v == "" {
			v = styMuted.Render("-")
		}
		l := pad(f, 13)
		if t.focus == bpEdit && t.field == i {
			l = styAccent.Bold(true).Render("▌") + styBold.Render(l)
		} else {
			l = " " + styMuted.Render(l)
		}
		rows = append(rows, fit(l+v, w-4))
	}
	if t.err != "" {
		rows = append(rows, styBad.Render(clip(t.err, w-4)))
	}
	title := "Edit: " + d.Name
	if t.dirty {
		title += styWarn.Render("  * not saved")
	}
	return panel(title, "", strings.Join(rows, "\n"), w, h, t.focus == bpEdit)
}

func (t *bkTab) snapsPanel(w, h int) string {
	var rows []string
	j, ok := t.selected()
	switch {
	case !ok || t.isNew:
		rows = []string{styMuted.Render("Snapshots appear here once the job is saved and has run.")}
	case !t.has[j.ID]:
		rows = []string{styMuted.Render("Set the keys and the password first.")}
	case t.snapErr != "" && t.legacy[j.ID]:
		rows = []string{styMuted.Render("The list is made by the backup service once the keys are in the encrypted store (m).")}
	case t.snapBusy:
		rows = []string{styMuted.Render("asking the bucket... (a few seconds)")}
	case t.snapErr != "":
		rows = []string{styWarn.Render(clip(t.snapErr, w-8)), styMuted.Render("If the bucket is new, R (back up now) creates the repository and the list.")}
	case len(t.snaps) == 0:
		rows = []string{styMuted.Render("No snapshot yet. R on the job backs up now.")}
	default:
		rows = append(rows, styMuted.Render("   "+pad("id", 10)+pad("taken", 18)+pad("new data", 12)+pad("files", 10)+"total"))
		s, e := t.sc.window(len(t.snaps), max(h-3, 1))
		for i := s; i < e; i++ {
			sn := t.snaps[i]
			sel := i == t.sc.pos && t.focus == bpSnaps
			id := pad(sn.ID, 10)
			if sel {
				id = styBold.Render(id)
			}
			added, files, total := "-", "-", "-"
			if sn.Summary != nil {
				added, files, total = humanBytes(uint64(sn.Summary.DataAdded)), fmt.Sprint(sn.Summary.TotalFiles), humanBytes(uint64(sn.Summary.TotalBytes))
			}
			rows = append(rows, fit(marker(sel)+id+pad(sn.Time.Local().Format("Jan 02 2006 15:04"), 18)+pad(added, 12)+pad(files, 10)+total, w-4))
		}
	}
	if t.confirm != "" {
		rows = append(rows, "", question(map[string]string{"delete": "Remove this job (the backups in the bucket stay)?", "forget": "Delete this snapshot and free its space?"}[t.confirm]+" [y/N]"))
	}
	note := fmt.Sprint(len(t.snaps))
	if ok && !t.isNew {
		if at := backend.SnapshotsAge(j); !at.IsZero() {
			note += styMuted.Render("  list of " + backend.Ago(at, time.Now()))
		}
	}
	return panel("Snapshots", note, strings.Join(rows, "\n"), w, h, t.focus == bpSnaps)
}

func (t *bkTab) View(w, h int) string {
	if t.flow.open {
		return t.flow.view(w, h)
	}
	if len(t.card) > 0 {
		var rows []string
		for _, l := range t.card {
			switch {
			case strings.HasPrefix(l, "Keep this"):
				for _, w2 := range wrap(l, min(w-4, 100)-6, "") {
					rows = append(rows, styWarn.Bold(true).Render(w2))
				}
			case strings.HasPrefix(l, "password"), strings.HasPrefix(l, "secret key"), strings.HasPrefix(l, "access key"), strings.HasPrefix(l, "repository"):
				k, v, _ := strings.Cut(l, "  ")
				rows = append(rows, styMuted.Render(pad(k, 12))+strings.TrimSpace(v))
			default:
				rows = append(rows, l)
			}
		}
		rows = append(rows, "", styMuted.Render("Any key closes this card."))
		bw := min(w-4, 100)
		return lipgloss.Place(w, h, lipgloss.Center, lipgloss.Center, panel("Recovery card", "", strings.Join(rows, "\n"), bw, min(len(rows)+2, h), true))
	}
	topH := min(max(h*50/100, 13), 15)
	lw := (w - 1) * 38 / 100
	right := t.detailPanel(w-lw-1, topH)
	if t.focus == bpEdit {
		right = t.editPanel(w-lw-1, topH)
	}
	top := joinH(1, t.jobsPanel(lw, topH), right)
	return top + "\n" + t.snapsPanel(w, h-topH)
}
