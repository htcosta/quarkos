package backend

import (
	"context"
	"crypto/rand"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"time"
)

// The Backup section: restic to an S3 bucket, nothing else. A job is a small JSON file entry in the
// home folder. The keys of the bucket and the repository password (the encryption key of the
// backup) are NOT kept in a file you can read: they are encrypted with systemd-creds into
// /var/lib/quarkos/backup/<job>.cred, with the machine's own key, which only root can read. A
// system timer starts a system service that runs as you and has
// LoadCredentialEncrypted=: systemd decrypts the file for that service alone, in memory, and the
// service runs `quarkos-control backup run JOB`, which reads the plain text from
// $CREDENTIALS_DIRECTORY and hands it to restic in its environment. The Run key starts the same
// service, and check, prune and restore start the same kind of service, so all of them do exactly
// the same thing.

// BackupJob is one thing that is backed up to one repository.
type BackupJob struct {
	ID       string   `json:"id"`
	Name     string   `json:"name"`
	Paths    []string `json:"paths"`
	Excludes []string `json:"excludes"`
	// s3.eu-central-1.amazonaws.com, or the host of any S3-compatible service
	Endpoint    string `json:"endpoint"`
	Bucket      string `json:"bucket"`
	Prefix      string `json:"prefix"`
	Time        string `json:"time"` // HH:MM, every day
	OnlyOnAC    bool   `json:"only_on_ac"`
	KeepDaily   int    `json:"keep_daily"`
	KeepWeekly  int    `json:"keep_weekly"`
	KeepMonthly int    `json:"keep_monthly"`
}

// DefaultJob is what "new job" starts from.
func DefaultJob() BackupJob {
	home := os.Getenv("HOME")
	return BackupJob{Name: "Home folder", Paths: []string{home}, Excludes: []string{".cache", "node_modules", ".local/share/containers", ".local/share/mise"},
		Time: "02:00", OnlyOnAC: true, KeepDaily: 7, KeepWeekly: 4, KeepMonthly: 12}
}

var (
	idOK   = regexp.MustCompile(`^[a-z0-9][a-z0-9-]{0,30}$`)
	timeOK = regexp.MustCompile(`^([01]\d|2[0-3]):[0-5]\d$`)
	hostOK = regexp.MustCompile(`^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?(:\d{1,5})?$`)
	bktOK  = regexp.MustCompile(`^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$`)
	preOK  = regexp.MustCompile(`^[A-Za-z0-9._/-]{0,100}$`)
)

// Validate says what is wrong, in words.
func (j BackupJob) Validate() error {
	switch {
	case !idOK.MatchString(j.ID):
		return errors.New("the job has no valid short name")
	case strings.TrimSpace(j.Name) == "" || len(j.Name) > 40:
		return errors.New("give the job a name of up to 40 characters")
	case strings.ContainsFunc(j.Name, func(r rune) bool { return r < 0x20 || r == 0x7f }):
		// the name goes into the unit text and a heredoc, so a line break would add a unit
		// directive or close the heredoc early and run as root
		return errors.New("the name cannot contain control characters")
	case len(j.Paths) == 0:
		return errors.New("choose at least one folder to back up")
	case !hostOK.MatchString(j.Endpoint):
		return errors.New("the endpoint is a host name like s3.eu-central-1.amazonaws.com, without https://")
	case !bktOK.MatchString(j.Bucket):
		return errors.New("the bucket name is 3 to 63 lowercase letters, digits, dots and dashes")
	case !preOK.MatchString(j.Prefix) || strings.Contains(j.Prefix, ".."):
		return errors.New("the prefix is letters, digits and . _ - /")
	case !timeOK.MatchString(j.Time):
		return errors.New("the time is HH:MM, like 02:00")
	case j.KeepDaily < 0 || j.KeepWeekly < 0 || j.KeepMonthly < 0 || j.KeepDaily+j.KeepWeekly+j.KeepMonthly == 0:
		return errors.New("keep at least one snapshot: a number of daily, weekly or monthly ones")
	}
	for _, p := range j.Paths {
		if !strings.HasPrefix(p, "/") {
			return fmt.Errorf("%q is not a full path (it starts with /)", p)
		}
	}
	return nil
}

// Repo is the restic repository address.
func (j BackupJob) Repo() string {
	r := "s3:https://" + j.Endpoint + "/" + j.Bucket
	if p := strings.Trim(j.Prefix, "/"); p != "" {
		r += "/" + p
	}
	return r
}

// BackupDir is overridable for tests.
var BackupDir = func() string {
	base := os.Getenv("XDG_CONFIG_HOME")
	if base == "" {
		base = filepath.Join(os.Getenv("HOME"), ".config")
	}
	return filepath.Join(base, "quarkos", "backup")
}

func jobsPath() string { return filepath.Join(BackupDir(), "jobs.json") }

func LoadJobs() []BackupJob {
	var js []BackupJob
	if b, err := os.ReadFile(jobsPath()); err == nil {
		_ = json.Unmarshal(b, &js)
	}
	return js
}

func SaveJobs(js []BackupJob) error {
	b, _ := json.MarshalIndent(js, "", "  ")
	return writeFileAtomic(jobsPath(), append(b, '\n'), 0o600)
}

// NewJobID makes a short name that no job has.
func NewJobID(js []BackupJob, name string) string {
	slug := strings.Trim(slugBad.ReplaceAllString(strings.ToLower(name), "-"), "-")
	if slug == "" {
		slug = "backup"
	}
	if len(slug) > 24 {
		slug = slug[:24]
	}
	id := slug
	for n := 2; ; n++ {
		taken := false
		for _, j := range js {
			if j.ID == id {
				taken = true
			}
		}
		if !taken {
			return id
		}
		id = slug + "-" + strconv.Itoa(n)
	}
}

// secrets

type Secrets struct{ AccessKey, SecretKey, Password string }

func (s Secrets) Complete() bool { return s.AccessKey != "" && s.SecretKey != "" && s.Password != "" }

// CredentialName is the name of the credential inside the service; the encrypted file carries it,
// so it cannot be used under another name.
const CredentialName = "restic-env"

// CredentialDir is overridable for tests. It is in /var, which an image update and a rollback keep
// (/etc would be the one of one deployment).
var CredentialDir = "/var/lib/quarkos/backup"

func CredentialFile(id string) string { return filepath.Join(CredentialDir, id+".cred") }

// legacySecretsPath is where the keys were kept in plain text before they were encrypted: a file of
// the home folder, mode 0600.
func legacySecretsPath(id string) string { return filepath.Join(BackupDir(), id+".env") }

// HasCredential is true when the keys of the job are in the encrypted store (only the existence of
// the file can be told: only the service can read it).
func HasCredential(id string) bool {
	_, err := os.Stat(CredentialFile(id))
	return err == nil
}

// HasLegacySecrets is true for a job that still has its keys in the plain file: it works, and
// Backup offers to move them.
func HasLegacySecrets(id string) bool {
	s, ok := LoadSecrets(id)
	return ok && s.Complete()
}

func HasSecrets(id string) bool { return HasCredential(id) || HasLegacySecrets(id) }

// ParseSecrets reads the KEY=VALUE lines of the credential (or of the old plain file).
func ParseSecrets(text string) Secrets {
	var s Secrets
	for _, l := range strings.Split(text, "\n") {
		k, v, _ := strings.Cut(strings.TrimSpace(l), "=")
		switch k {
		case "AWS_ACCESS_KEY_ID":
			s.AccessKey = v
		case "AWS_SECRET_ACCESS_KEY":
			s.SecretKey = v
		case "RESTIC_PASSWORD":
			s.Password = v
		}
	}
	return s
}

// LoadSecrets reads the OLD plain file (it only exists for a job that was made before the keys were
// encrypted).
func LoadSecrets(id string) (Secrets, bool) {
	b, err := os.ReadFile(legacySecretsPath(id))
	if err != nil {
		return Secrets{}, false
	}
	return ParseSecrets(string(b)), true
}

// runtimeSecrets is what restic gets: the credential that systemd decrypted for this service, or
// the old plain file of a job that was not moved yet.
func runtimeSecrets(id string) (Secrets, bool) {
	if d := os.Getenv("CREDENTIALS_DIRECTORY"); d != "" {
		if b, err := os.ReadFile(filepath.Join(d, CredentialName)); err == nil {
			s := ParseSecrets(string(b))
			return s, s.Complete()
		}
	}
	s, ok := LoadSecrets(id)
	return s, ok && s.Complete()
}

func (s Secrets) env() string {
	return fmt.Sprintf("AWS_ACCESS_KEY_ID=%s\nAWS_SECRET_ACCESS_KEY=%s\nRESTIC_PASSWORD=%s\n", s.AccessKey, s.SecretKey, s.Password)
}

// Validate refuses what would corrupt the file: a line break in a key or the password.
func (s Secrets) Validate() error {
	if !s.Complete() {
		return errors.New("the access key, the secret key and the repository password are all needed")
	}
	for _, v := range []string{s.AccessKey, s.SecretKey, s.Password} {
		if strings.ContainsAny(v, "\n\r") {
			return errors.New("a key or password cannot contain a line break")
		}
	}
	return nil
}

// WriteSecretsTemp puts the keys in a file of the user's runtime folder (memory, mode 0600) for the
// one administrator step that encrypts them; the step removes it and the interface removes it
// again, whatever happened.
func WriteSecretsTemp(id string, s Secrets) (string, error) {
	if err := s.Validate(); err != nil {
		return "", err
	}
	dir := os.Getenv("XDG_RUNTIME_DIR")
	if dir == "" {
		dir = os.TempDir()
	}
	p := filepath.Join(dir, "quarkos-backup-"+id+".env")
	return p, writeFileAtomic(p, []byte(s.env()), 0o600)
}

// GeneratePassword is a repository password of 40 characters that nobody has to invent.
func GeneratePassword() string {
	b := make([]byte, 30)
	if _, err := rand.Read(b); err != nil {
		panic(err)
	}
	return base64.RawURLEncoding.EncodeToString(b)
}

// EncryptStep encrypts the keys of a job with the machine's key (systemd-creds: the TPM too where
// there is a TPM 2.0), from the temporary file, into the credential file, and removes the temporary
// file. oldPlain, when it is not empty, is the plain file of an earlier version, removed once the
// new one is there.
func EncryptStep(id, tmp, oldPlain string) AdminStep {
	dest := CredentialFile(id)
	// One command per line. AdminCommand runs under `set -e`, where a command that fails in the
	// middle of an && chain does not stop the shell, so a failed encrypt in an && chain would let
	// the next step (removing the old plain key file) run and the only copy of the repository
	// password could be lost. The old file is removed only after the new credential is really there.
	sc := fmt.Sprintf("install -d -m 0755 %s\n", shq(filepath.Dir(dest)))
	sc += fmt.Sprintf("systemd-creds encrypt --name=%s %s %s\n", CredentialName, shq(tmp), shq(dest))
	sc += fmt.Sprintf("chmod 0600 %s\n", shq(dest))
	sc += fmt.Sprintf("rm -f %s\n", shq(tmp))
	body := "(encrypted with this machine's key: the keys and the password are not written anywhere in plain text)\n"
	if oldPlain != "" {
		sc += fmt.Sprintf("test -s %s\n", shq(dest))
		sc += fmt.Sprintf("rm -f %s\n", shq(oldPlain))
		body += "(the old plain file of the keys is removed)\n"
	}
	return AdminStep{Title: "Keep the keys and the repository password encrypted with this machine's key", File: dest, Body: body, Script: sc}
}

// RecoveryCard is what to keep somewhere else: the keys, the password and the command that restores
// without this machine.
func RecoveryCard(j BackupJob, s Secrets) []string {
	return []string{
		"Keep this in your password manager now. It is not shown again, and without the repository password the backup cannot be opened by anyone.",
		"",
		"repository  " + j.Repo(),
		"access key  " + s.AccessKey,
		"secret key  " + s.SecretKey,
		"password    " + s.Password,
		"",
		"To restore on any machine that has restic:",
		"  export AWS_ACCESS_KEY_ID=...  AWS_SECRET_ACCESS_KEY=...  RESTIC_PASSWORD=...",
		"  restic -r " + j.Repo() + " restore latest --target ~/Restored",
	}
}

// Env is the environment restic needs for the job.
func (j BackupJob) Env() []string {
	e := append(os.Environ(), "RESTIC_REPOSITORY="+j.Repo(), "RESTIC_CACHE_DIR="+filepath.Join(os.Getenv("HOME"), ".cache", "restic"))
	if s, ok := runtimeSecrets(j.ID); ok {
		e = append(e, "AWS_ACCESS_KEY_ID="+s.AccessKey, "AWS_SECRET_ACCESS_KEY="+s.SecretKey, "RESTIC_PASSWORD="+s.Password)
	}
	return e
}

// restic

func (j BackupJob) BackupArgs() []string {
	a := []string{"backup", "--tag", "quarkos-control", "--one-file-system"}
	for _, x := range j.Excludes {
		if strings.TrimSpace(x) != "" {
			a = append(a, "--exclude", x)
		}
	}
	return append(a, j.Paths...)
}

func (j BackupJob) ForgetArgs(prune bool) []string {
	a := []string{"forget", "--tag", "quarkos-control", "--group-by", "host,paths"}
	if j.KeepDaily > 0 {
		a = append(a, "--keep-daily", strconv.Itoa(j.KeepDaily))
	}
	if j.KeepWeekly > 0 {
		a = append(a, "--keep-weekly", strconv.Itoa(j.KeepWeekly))
	}
	if j.KeepMonthly > 0 {
		a = append(a, "--keep-monthly", strconv.Itoa(j.KeepMonthly))
	}
	if prune {
		a = append(a, "--prune")
	}
	return a
}

// RunBackup is `quarkos-control backup run JOB`: init the repository when it does not exist yet,
// back up, apply the retention (and prune on Sundays). Output goes to the terminal or the journal.
func RunBackup(id string, out io.Writer, now time.Time) error {
	var job *BackupJob
	for _, j := range LoadJobs() {
		if j.ID == id {
			j := j
			job = &j
		}
	}
	if job == nil {
		return fmt.Errorf("there is no backup job called %q", id)
	}
	if err := job.Validate(); err != nil {
		return err
	}
	if _, ok := runtimeSecrets(id); !ok {
		return errors.New("the keys and the repository password are not set for this job (or this was not started as the backup service, which is what hands over the encrypted keys)")
	}
	do := func(args ...string) error {
		fmt.Fprintf(out, "$ restic %s\n", strings.Join(args, " "))
		c := exec.Command("restic", args...)
		c.Env, c.Stdout, c.Stderr = job.Env(), out, out
		return c.Run()
	}
	probe := exec.Command("restic", "cat", "config")
	probe.Env = job.Env()
	if err := probe.Run(); err != nil {
		fmt.Fprintln(out, "The repository does not answer as an existing one: trying to create it.")
		if err := do("init"); err != nil {
			return fmt.Errorf("could not create the repository: %w", err)
		}
	}
	if err := do(job.BackupArgs()...); err != nil {
		return err
	}
	if err := do(job.ForgetArgs(now.Weekday() == time.Sunday)...); err != nil {
		return err
	}
	// the list of snapshots for quarkos-control, which cannot decrypt the keys itself: made here,
	// where they are available (a failure here is not a failed backup)
	if err := RefreshSnapshots(*job); err != nil {
		fmt.Fprintln(out, "The list of snapshots could not be saved:", err)
	}
	return nil
}

// ResticExec runs restic for a job with its settings and keys in the environment, standard input
// and output as they are (`quarkos-control backup restic JOB -- args`, which is what check, prune,
// restore and the listing of a snapshot start as a service that has the keys).
func ResticExec(id string, args []string, in io.Reader, out, errw io.Writer) error {
	for _, j := range LoadJobs() {
		if j.ID == id {
			if _, ok := runtimeSecrets(id); !ok {
				return errors.New("the keys are not available: start this as the backup service, which hands them over")
			}
			c := exec.Command("restic", args...)
			c.Env, c.Stdin, c.Stdout, c.Stderr = j.Env(), in, out, errw
			return c.Run()
		}
	}
	return fmt.Errorf("there is no backup job called %q", id)
}

// the list of snapshots: kept for the interface, made by the service

// StateDir is overridable for tests.
var StateDir = func() string {
	base := os.Getenv("XDG_STATE_HOME")
	if base == "" {
		base = filepath.Join(os.Getenv("HOME"), ".local", "state")
	}
	return filepath.Join(base, "quarkos", "backup")
}

func snapshotsCachePath(id string) string { return filepath.Join(StateDir(), id+"-snapshots.json") }

// RefreshSnapshots asks restic (so it needs the keys) and keeps the answer.
func RefreshSnapshots(j BackupJob) error {
	ctx, cancel := context.WithTimeout(context.Background(), 120*time.Second)
	defer cancel()
	c := exec.CommandContext(ctx, "restic", "snapshots", "--json")
	c.Env = j.Env()
	out, err := c.Output()
	if err != nil {
		return err
	}
	if _, err := ParseSnapshots(string(out)); err != nil {
		return err
	}
	return writeFileAtomic(snapshotsCachePath(j.ID), out, 0o600)
}

// SnapshotsAge says when the list was made (zero when there is none).
func SnapshotsAge(j BackupJob) time.Time {
	if st, err := os.Stat(snapshotsCachePath(j.ID)); err == nil {
		return st.ModTime()
	}
	return time.Time{}
}

// Snapshot is one entry of `restic snapshots --json`.
type Snapshot struct {
	ID      string    `json:"short_id"`
	Time    time.Time `json:"time"`
	Host    string    `json:"hostname"`
	Paths   []string  `json:"paths"`
	Tags    []string  `json:"tags"`
	Summary *struct {
		FilesNew   int   `json:"files_new"`
		DataAdded  int64 `json:"data_added"`
		TotalFiles int   `json:"total_files_processed"`
		TotalBytes int64 `json:"total_bytes_processed"`
	} `json:"summary"`
}

// ParseSnapshots reads the JSON, newest first.
func ParseSnapshots(js string) ([]Snapshot, error) {
	var ss []Snapshot
	if err := json.Unmarshal([]byte(js), &ss); err != nil {
		return nil, err
	}
	sort.Slice(ss, func(i, j int) bool { return ss[i].Time.After(ss[j].Time) })
	return ss, nil
}

// ReadSnapshots reads the list that the last backup (or a refresh) kept: no keys are needed to look
// at it.
func ReadSnapshots(j BackupJob) ([]Snapshot, error) {
	b, err := os.ReadFile(snapshotsCachePath(j.ID))
	if err != nil {
		return nil, errors.New("no list yet: it is made after every backup, or by the refresh key")
	}
	return ParseSnapshots(string(b))
}

// the schedule: a system timer and a system service that runs as you and is handed the
// decrypted keys ----

// SystemUnitDir is where the units are written. It is /etc: after `bootc rollback` the older
// deployment's /etc has no such units, and the job (in your home folder) and the encrypted keys (in
// /var) are still there, so enabling the schedule again writes them back.
const SystemUnitDir = "/etc/systemd/system"

func (j BackupJob) UnitName() string { return "quarkos-backup-" + j.ID }

// ServiceUnit is the unit for the account that owns the job. LoadCredentialEncrypted makes systemd
// decrypt the keys for this service alone.
func (j BackupJob) ServiceUnit(user string) string {
	cond := ""
	if j.OnlyOnAC {
		cond = "ConditionACPower=true\n"
	}
	return fmt.Sprintf(`# Written by quarkos-control (Backup). Edit the job there.
[Unit]
Description=Back up "%s" with restic
After=network-online.target
Wants=network-online.target
%s
[Service]
Type=oneshot
User=%s
LoadCredentialEncrypted=%s:%s
ExecStart=/usr/bin/quarkos-control backup run %s
Nice=19
IOSchedulingClass=idle
NoNewPrivileges=yes
PrivateTmp=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictNamespaces=yes
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6
LockPersonality=yes
SystemCallArchitectures=native
`, j.Name, cond, user, CredentialName, CredentialFile(j.ID), j.ID)
}

func (j BackupJob) TimerUnit() string {
	return fmt.Sprintf(`# Written by quarkos-control (Backup). Edit the job there.
[Unit]
Description=Back up "%s" every day at %s

[Timer]
OnCalendar=*-*-* %s:00
Persistent=true
RandomizedDelaySec=10min

[Install]
WantedBy=timers.target
`, j.Name, j.Time, j.Time)
}

// ScheduleSteps writes the two units and enables the timer (or disables it, when paused): one
// administrator command.
func ScheduleSteps(j BackupJob, user string, enabled bool) ([]AdminStep, error) {
	if err := j.Validate(); err != nil {
		return nil, err
	}
	verb := "disable"
	if enabled {
		verb = "enable"
	}
	svc := WriteFileStep("Write the backup service of "+j.Name, filepath.Join(SystemUnitDir, j.UnitName()+".service"), j.ServiceUnit(user), "")
	tmr := WriteFileStep("Write the daily timer of "+j.Name, filepath.Join(SystemUnitDir, j.UnitName()+".timer"), j.TimerUnit(),
		fmt.Sprintf("systemctl daemon-reload\nsystemctl %s --now %s\n", verb, shq(j.UnitName()+".timer")))
	return []AdminStep{svc, tmr}, nil
}

// RemoveSteps stops the timer and deletes the units and the encrypted keys of a job.
func RemoveSteps(j BackupJob) []AdminStep {
	files := []string{filepath.Join(SystemUnitDir, j.UnitName()+".service"), filepath.Join(SystemUnitDir, j.UnitName()+".timer"), CredentialFile(j.ID)}
	var q []string
	for _, f := range files {
		q = append(q, shq(f))
	}
	return []AdminStep{{Title: "Remove the schedule and the encrypted keys of " + j.Name, Body: strings.Join(files, "\n") + "\n(removed)\n",
		Script: fmt.Sprintf("systemctl disable --now %s 2>/dev/null || true\nrm -f %s\nsystemctl daemon-reload\n", shq(j.UnitName()+".timer"), strings.Join(q, " "))}}
}

// ServiceScript starts the backup service and waits for it, then shows the end of its log. It is
// shell for the terminal; run0 asks for the password.
func (j BackupJob) ServiceScript() string {
	inner := fmt.Sprintf("systemctl start --wait %[1]s; rc=$?; journalctl -u %[1]s -n 40 --no-pager -o cat; exit $rc", shq(j.UnitName()+".service"))
	return "run0 --background= sh -c " + shq(inner)
}

// viaService is shell that runs `quarkos-control <sub...>` as a service that is handed the
// decrypted keys of the job, with the terminal attached (so a listing can go to a pager and a
// restore can print). run0 asks for the password.
func (j BackupJob) viaService(self, user string, sub ...string) string {
	var q []string
	for _, a := range sub {
		q = append(q, shq(a))
	}
	return fmt.Sprintf("run0 --background= systemd-run --quiet --pipe --wait --collect -p User=%s -p LoadCredentialEncrypted=%s:%s -p Nice=19 %s %s",
		shq(user), CredentialName, shq(CredentialFile(j.ID)), shq(self), strings.Join(q, " "))
}

// ResticScript runs restic for the job with its keys. self is the path of quarkos-control.
func (j BackupJob) ResticScript(self, user string, args ...string) string {
	return j.viaService(self, user, append([]string{"backup", "restic", j.ID, "--"}, args...)...)
}

// SnapshotsScript makes the list of snapshots that the interface shows.
func (j BackupJob) SnapshotsScript(self, user string) string {
	return j.viaService(self, user, "backup", "snapshots", j.ID)
}

// RemoveLegacyUserUnits stops and deletes the user timer and service that an earlier version made
// for the job (the schedule is a system timer now).
func RemoveLegacyUserUnits(j BackupJob) {
	_, _ = run("systemctl", "--user", "disable", "--now", j.UnitName()+".timer")
	base := os.Getenv("XDG_CONFIG_HOME")
	if base == "" {
		base = filepath.Join(os.Getenv("HOME"), ".config")
	}
	dir := filepath.Join(base, "systemd", "user")
	_ = os.Remove(filepath.Join(dir, j.UnitName()+".service"))
	_ = os.Remove(filepath.Join(dir, j.UnitName()+".timer"))
	_, _ = run("systemctl", "--user", "daemon-reload")
}

// RemoveLegacySecrets deletes the plain file of the keys (after they were encrypted).
func RemoveLegacySecrets(id string) { _ = os.Remove(legacySecretsPath(id)) }

// Schedule is what the timer and the last run look like.
type Schedule struct {
	Enabled bool      `json:"enabled"`
	Next    time.Time `json:"next"`
	Last    time.Time `json:"last"`
	Result  string    `json:"result"` // success, exit-code, ... ("" never ran)
}

// ParseSchedule reads `systemctl --user show` of the timer and the service (key=value lines of
// both, concatenated).
func ParseSchedule(timer, service string) Schedule {
	var s Schedule
	us := func(v string) time.Time {
		n, err := strconv.ParseInt(strings.TrimSpace(v), 10, 64)
		if err != nil || n <= 0 {
			return time.Time{}
		}
		return time.UnixMicro(n)
	}
	for _, l := range strings.Split(timer, "\n") {
		k, v, _ := strings.Cut(l, "=")
		switch k {
		case "UnitFileState":
			s.Enabled = v == "enabled"
		case "NextElapseUSecRealtime":
			s.Next = us(v)
		}
	}
	for _, l := range strings.Split(service, "\n") {
		k, v, _ := strings.Cut(l, "=")
		switch k {
		case "Result":
			s.Result = v
		case "InactiveEnterTimestampUSec":
			s.Last = us(v)
		}
	}
	return s
}

func ReadSchedule(j BackupJob) Schedule {
	tOut, _ := run("systemctl", "show", j.UnitName()+".timer", "-p", "UnitFileState", "-p", "NextElapseUSecRealtime", "--no-pager")
	sOut, _ := run("systemctl", "show", j.UnitName()+".service", "-p", "Result", "-p", "InactiveEnterTimestampUSec", "--no-pager")
	return ParseSchedule(tOut, sOut)
}

// Host is the host name part of a repository endpoint, for display.
func (j BackupJob) EndpointHost() string {
	u, err := url.Parse("https://" + j.Endpoint)
	if err != nil {
		return j.Endpoint
	}
	return u.Hostname()
}
