package backend

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func backupDir(t *testing.T) {
	d := t.TempDir()
	old := BackupDir
	BackupDir = func() string { return d }
	t.Cleanup(func() { BackupDir = old })
}

func goodJob() BackupJob {
	j := DefaultJob()
	j.ID, j.Endpoint, j.Bucket, j.Prefix = "home", "s3.eu-central-1.amazonaws.com", "my-backups-2026", "laptop"
	return j
}

func TestBackupJobValidation(t *testing.T) {
	if err := goodJob().Validate(); err != nil {
		t.Fatal(err)
	}
	for name, mut := range map[string]func(*BackupJob){
		"bad id":       func(j *BackupJob) { j.ID = "Home Folder" },
		"no name":      func(j *BackupJob) { j.Name = " " },
		"no paths":     func(j *BackupJob) { j.Paths = nil },
		"relative":     func(j *BackupJob) { j.Paths = []string{"Documents"} },
		"url endpoint": func(j *BackupJob) { j.Endpoint = "https://s3.example.com" },
		"bucket caps":  func(j *BackupJob) { j.Bucket = "MyBucket" },
		"prefix up":    func(j *BackupJob) { j.Prefix = "../x" },
		"time":         func(j *BackupJob) { j.Time = "25:00" },
		"keep nothing": func(j *BackupJob) { j.KeepDaily, j.KeepWeekly, j.KeepMonthly = 0, 0, 0 },
	} {
		j := goodJob()
		mut(&j)
		if j.Validate() == nil {
			t.Errorf("%s should be refused", name)
		}
	}
	if goodJob().Repo() != "s3:https://s3.eu-central-1.amazonaws.com/my-backups-2026/laptop" {
		t.Fatal(goodJob().Repo())
	}
}

func TestBackupJobsAndSecretsOnDisk(t *testing.T) {
	backupDir(t)
	j := goodJob()
	if err := SaveJobs([]BackupJob{j}); err != nil {
		t.Fatal(err)
	}
	if got := LoadJobs(); len(got) != 1 || got[0].Bucket != j.Bucket {
		t.Fatalf("%+v", got)
	}
	if id := NewJobID(LoadJobs(), "Home"); id != "home-2" && id != "home" {
		t.Fatalf("%s", id)
	}
	if NewJobID(LoadJobs(), "Home") == "home" {
		t.Fatal("an id that exists must not be reused")
	}
	CredentialDir = t.TempDir()
	if HasSecrets("home") {
		t.Fatal("no secrets yet")
	}
	// the plain file of an earlier version still works until it is moved
	legacy := filepath.Join(BackupDir(), "home.env")
	os.WriteFile(legacy, []byte("AWS_ACCESS_KEY_ID=AK\nAWS_SECRET_ACCESS_KEY=SK\nRESTIC_PASSWORD=pw\n"), 0o600)
	if !HasSecrets("home") || !HasLegacySecrets("home") || HasCredential("home") {
		t.Fatal("a job with the plain file has keys, and is told apart from one with the encrypted store")
	}
	env := strings.Join(j.Env(), "\n")
	if !strings.Contains(env, "RESTIC_REPOSITORY=s3:https://") || !strings.Contains(env, "AWS_SECRET_ACCESS_KEY=SK") {
		t.Fatal("restic gets everything through the environment, never the command line")
	}
	os.Remove(legacy)
	// the service gets the decrypted keys in $CREDENTIALS_DIRECTORY
	cd := t.TempDir()
	os.WriteFile(filepath.Join(cd, CredentialName), []byte("AWS_ACCESS_KEY_ID=AK2\nAWS_SECRET_ACCESS_KEY=SK2\nRESTIC_PASSWORD=pw2\n"), 0o400)
	t.Setenv("CREDENTIALS_DIRECTORY", cd)
	env = strings.Join(j.Env(), "\n")
	if !strings.Contains(env, "AWS_ACCESS_KEY_ID=AK2") || !strings.Contains(env, "RESTIC_PASSWORD=pw2") {
		t.Fatalf("the credential of the service is used: %s", env)
	}
	t.Setenv("CREDENTIALS_DIRECTORY", "")
	// the encrypted file exists: that is all that can be told from outside the service
	os.WriteFile(CredentialFile("home"), []byte("encrypted"), 0o600)
	if !HasCredential("home") || !HasSecrets("home") || HasLegacySecrets("home") {
		t.Fatal("the encrypted store counts as keys set")
	}
}

func TestSecretsAreValidatedAndWrittenOnlyToATemporaryFile(t *testing.T) {
	t.Setenv("XDG_RUNTIME_DIR", t.TempDir())
	if (Secrets{AccessKey: "a", SecretKey: "b"}).Validate() == nil {
		t.Fatal("all three are needed")
	}
	if (Secrets{AccessKey: "a", SecretKey: "b", Password: "x\ny"}).Validate() == nil {
		t.Fatal("a line break would corrupt the file")
	}
	p, err := WriteSecretsTemp("home", Secrets{AccessKey: "AK", SecretKey: "SK", Password: "pw"})
	if err != nil {
		t.Fatal(err)
	}
	if st, _ := os.Stat(p); st.Mode().Perm() != 0o600 || !strings.HasPrefix(p, os.Getenv("XDG_RUNTIME_DIR")) {
		t.Fatalf("the temporary file is private and in the runtime folder (memory): %v %s", st.Mode(), p)
	}
	if _, err := WriteSecretsTemp("home", Secrets{AccessKey: "AK"}); err == nil {
		t.Fatal("incomplete keys are not written")
	}
	if pw := GeneratePassword(); len(pw) != 40 || pw == GeneratePassword() {
		t.Fatalf("a generated password is 40 characters and different every time: %q", pw)
	}
}

func TestEncryptAndScheduleStepsNeverShowTheKeys(t *testing.T) {
	CredentialDir = "/var/lib/quarkos/backup"
	j := goodJob()
	enc := EncryptStep("home", "/run/user/1000/quarkos-backup-home.env", "/home/u/.config/quarkos/backup/home.env")
	for _, want := range []string{"systemd-creds encrypt --name=restic-env", "/var/lib/quarkos/backup/home.cred", "chmod 0600", "rm -f '/run/user/1000/quarkos-backup-home.env'", "rm -f '/home/u/.config/quarkos/backup/home.env'"} {
		if !strings.Contains(enc.Script, want) {
			t.Errorf("the encrypt step lacks %q:\n%s", want, enc.Script)
		}
	}
	if strings.Contains(enc.Body, "AKIA") || strings.Contains(enc.Body, "RESTIC_PASSWORD") {
		t.Error("what the popup shows must not carry a key")
	}
	steps, err := ScheduleSteps(j, "hcosta", true)
	if err != nil || len(steps) != 2 {
		t.Fatal(steps, err)
	}
	if !strings.Contains(steps[0].Script, "/etc/systemd/system/quarkos-backup-home.service") || !strings.Contains(steps[1].Script, "systemctl enable --now 'quarkos-backup-home.timer'") {
		t.Fatalf("%s\n%s", steps[0].Script, steps[1].Script)
	}
	off, _ := ScheduleSteps(j, "hcosta", false)
	if !strings.Contains(off[1].Script, "systemctl disable --now") {
		t.Fatal("paused means disabled")
	}
	rm := RemoveSteps(j)[0].Script
	if !strings.Contains(rm, "quarkos-backup-home.timer") || !strings.Contains(rm, "home.cred") {
		t.Fatalf("removing a job removes the units and the encrypted keys:\n%s", rm)
	}
}

func TestServiceScriptsStartTheServiceWithTheEncryptedKeys(t *testing.T) {
	CredentialDir = "/var/lib/quarkos/backup"
	j := goodJob()
	r := j.ResticScript("/usr/bin/quarkos-control", "hcosta", "ls", "-l", "e5f6a7b8")
	for _, want := range []string{"run0 --background= systemd-run", "--pipe --wait --collect", "-p User='hcosta'", "-p LoadCredentialEncrypted=restic-env:'/var/lib/quarkos/backup/home.cred'", "backup' 'restic' 'home' '--' 'ls' '-l' 'e5f6a7b8'"} {
		if !strings.Contains(r, want) {
			t.Errorf("restic script lacks %q:\n%s", want, r)
		}
	}
	if sc := j.ServiceScript(); !strings.Contains(sc, "systemctl start --wait") || !strings.Contains(sc, "quarkos-backup-home.service") || !strings.Contains(sc, "journalctl") {
		t.Fatalf("%s", sc)
	}
	if !strings.Contains(j.SnapshotsScript("/usr/bin/quarkos-control", "u"), "'backup' 'snapshots' 'home'") {
		t.Fatal("the list of snapshots is made by the service")
	}
}

func TestRecoveryCardHasWhatNeedsKeepingElsewhere(t *testing.T) {
	card := strings.Join(RecoveryCard(goodJob(), Secrets{AccessKey: "AK", SecretKey: "SK", Password: "pw"}), "\n")
	for _, want := range []string{"s3:https://s3.eu-central-1.amazonaws.com/my-backups-2026/laptop", "access key  AK", "secret key  SK", "password    pw", "restic -r s3:"} {
		if !strings.Contains(card, want) {
			t.Errorf("the recovery card lacks %q", want)
		}
	}
}

func TestResticArguments(t *testing.T) {
	j := goodJob()
	b := strings.Join(j.BackupArgs(), " ")
	if !strings.HasPrefix(b, "backup --tag quarkos-control --one-file-system") || !strings.Contains(b, "--exclude .cache") || !strings.HasSuffix(b, strings.Join(j.Paths, " ")) {
		t.Fatal(b)
	}
	f := strings.Join(j.ForgetArgs(false), " ")
	if !strings.Contains(f, "--keep-daily 7 --keep-weekly 4 --keep-monthly 12") || strings.Contains(f, "--prune") || !strings.Contains(strings.Join(j.ForgetArgs(true), " "), "--prune") {
		t.Fatal(f)
	}
	for _, a := range append(j.BackupArgs(), j.ForgetArgs(true)...) {
		if strings.Contains(a, "AKIA") || strings.Contains(a, "password") {
			t.Fatal("no secret on a command line")
		}
	}
}

func TestSnapshotsAndSchedule(t *testing.T) {
	ss, err := ParseSnapshots(`[{"short_id":"e5f6a7b8","time":"2026-12-12T02:00:11Z","hostname":"quarkos","paths":["/home/u"],"tags":["quarkos-control"],"summary":{"files_new":20,"data_added":300000000,"total_files_processed":184000,"total_bytes_processed":9000000000}},{"short_id":"a1b2c3d4","time":"2026-12-13T02:00:09Z","hostname":"quarkos","paths":["/home/u"]}]`)
	if err != nil || len(ss) != 2 || ss[0].ID != "a1b2c3d4" || ss[0].Summary != nil || ss[1].Summary.DataAdded != 300000000 {
		t.Fatalf("%+v %v", ss, err)
	}
	j := goodJob()
	svc, tm := j.ServiceUnit("hcosta"), j.TimerUnit()
	if !strings.Contains(svc, "ExecStart=/usr/bin/quarkos-control backup run home") || !strings.Contains(svc, "User=hcosta") || !strings.Contains(svc, "LoadCredentialEncrypted=restic-env:") || !strings.Contains(svc, "NoNewPrivileges=yes") || !strings.Contains(svc, "ConditionACPower=true") || !strings.Contains(tm, "OnCalendar=*-*-* 02:00:00") || !strings.Contains(tm, "Persistent=true") {
		t.Fatalf("%s\n%s", svc, tm)
	}
	j.OnlyOnAC = false
	if strings.Contains(j.ServiceUnit("hcosta"), "ConditionACPower") {
		t.Fatal("only when asked")
	}
	s := ParseSchedule("UnitFileState=enabled\nNextElapseUSecRealtime=1797200400000000\n", "Result=success\nInactiveEnterTimestampUSec=1797114009000000\n")
	if !s.Enabled || s.Result != "success" || s.Next.IsZero() || s.Last.UnixMicro() != 1797114009000000 {
		t.Fatalf("%+v", s)
	}
	if ParseSchedule("UnitFileState=disabled\nNextElapseUSecRealtime=0\n", "").Enabled {
		t.Fatal("disabled")
	}
	_ = time.Now
}

func TestRunBackupSequence(t *testing.T) {
	backupDir(t)
	j := goodJob()
	SaveJobs([]BackupJob{j})
	cd := t.TempDir()
	os.WriteFile(filepath.Join(cd, CredentialName), []byte("AWS_ACCESS_KEY_ID=AK\nAWS_SECRET_ACCESS_KEY=SK\nRESTIC_PASSWORD=pw\n"), 0o400)
	t.Setenv("CREDENTIALS_DIRECTORY", cd)
	t.Setenv("XDG_STATE_HOME", t.TempDir())
	bin := t.TempDir()
	log := filepath.Join(bin, "calls")
	// a restic that logs what it was asked and the environment it got; "cat config" fails until "init"
	// has run
	script := "#!/bin/sh\necho \"$* | repo=$RESTIC_REPOSITORY key=$AWS_ACCESS_KEY_ID pw=$RESTIC_PASSWORD\" >> " + log + "\n" +
		"if [ \"$1\" = cat ] && [ ! -f " + bin + "/inited ]; then exit 1; fi\nif [ \"$1\" = init ]; then touch " + bin + "/inited; fi\nif [ \"$1\" = snapshots ]; then echo '[]'; fi\nexit 0\n"
	os.WriteFile(filepath.Join(bin, "restic"), []byte(script), 0o755)
	t.Setenv("PATH", bin+":"+os.Getenv("PATH"))
	var out strings.Builder
	// a Sunday
	if err := RunBackup("home", &out, time.Date(2026, 12, 13, 2, 0, 0, 0, time.UTC)); err != nil {
		t.Fatal(err, out.String())
	}
	b, _ := os.ReadFile(log)
	lines := strings.Split(strings.TrimSpace(string(b)), "\n")
	if len(lines) != 5 || !strings.HasPrefix(lines[4], "snapshots --json") || !strings.HasPrefix(lines[0], "cat config") || !strings.HasPrefix(lines[1], "init") || !strings.HasPrefix(lines[2], "backup --tag quarkos-control") || !strings.HasPrefix(lines[3], "forget") || !strings.Contains(lines[3], "--prune") {
		t.Fatalf("a new repository is created, then backed up, then thinned out and pruned on a Sunday:\n%s", b)
	}
	if !strings.Contains(lines[2], "repo=s3:https://s3.eu-central-1.amazonaws.com/my-backups-2026/laptop key=AK pw=pw") {
		t.Fatalf("restic got its settings through the environment: %s", lines[2])
	}
	if strings.Contains(out.String(), "pw") && strings.Contains(out.String(), "SK") {
		t.Fatal("the output must not carry the secrets")
	}
	os.Remove(log)
	// a Monday
	if err := RunBackup("home", &out, time.Date(2026, 12, 14, 2, 0, 0, 0, time.UTC)); err != nil {
		t.Fatal(err)
	}
	b, _ = os.ReadFile(log)
	if strings.Contains(string(b), "init") || strings.Contains(string(b), "--prune") {
		t.Fatalf("an existing repository is not initialised again, and prune is for Sundays:\n%s", b)
	}
	if err := RunBackup("nope", &out, time.Now()); err == nil || !strings.Contains(err.Error(), "no backup job") {
		t.Fatal("an unknown job is an error")
	}
	if _, err := os.Stat(snapshotsCachePath("home")); err != nil {
		t.Fatal("the list of snapshots is kept after a backup, for the interface that cannot decrypt the keys")
	}
	t.Setenv("CREDENTIALS_DIRECTORY", "")
	if err := RunBackup("home", &out, time.Now()); err == nil || !strings.Contains(err.Error(), "not set") {
		t.Fatalf("no keys, no backup: %v", err)
	}
}
