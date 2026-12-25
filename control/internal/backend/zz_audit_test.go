package backend

import (
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

// M3: a job name with a line break is refused, so it cannot add a unit directive or close the
// heredoc and run as root.
func TestJobNameRejectsControlChars(t *testing.T) {
	base := DefaultJob()
	base.ID = "home"
	base.Endpoint = "s3.example.com"
	base.Bucket = "bucket"
	for _, name := range []string{"a\nQUARKOS_EOF\nid>/tmp/x\n#", "a\rb", "a\x7fb", "tab\tb"} {
		j := base
		j.Name = name
		if err := j.Validate(); err == nil {
			t.Errorf("name %q was accepted", name)
		}
	}
	j := base
	j.Name = "Home folder (laptop)"
	if err := j.Validate(); err != nil {
		t.Errorf("an ordinary name was refused: %v", err)
	}
}

// M2: when systemd-creds fails, the old plain key file is kept and no credential is written.
func TestEncryptStepKeepsOldKeyOnFailure(t *testing.T) {
	d := t.TempDir()
	old := filepath.Join(d, "home.env")
	tmp := filepath.Join(d, "tmp.env")
	dest := filepath.Join(d, "home.cred")
	if err := os.WriteFile(old, []byte("RESTIC_PASSWORD=only-copy\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	os.WriteFile(tmp, []byte("x"), 0o600)
	bin := t.TempDir()
	os.WriteFile(filepath.Join(bin, "systemd-creds"), []byte("#!/bin/sh\nexit 1\n"), 0o755)
	s := EncryptStep("home", tmp, old)
	// point the real credential path at the temp dir for the test
	script := strings.ReplaceAll(s.Script, CredentialFile("home"), dest)
	script = strings.ReplaceAll(script, filepath.Dir(CredentialFile("home")), d)
	c := exec.Command("sh", "-c", "set -e\n"+script)
	c.Env = append(os.Environ(), "PATH="+bin+":"+os.Getenv("PATH"))
	_ = c.Run()
	if _, err := os.Stat(old); err != nil {
		t.Errorf("the old plain key file was removed after a failed encrypt")
	}
	if _, err := os.Stat(dest); err == nil {
		t.Errorf("a credential file was made although encrypt failed")
	}
}
