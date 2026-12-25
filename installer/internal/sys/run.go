// Package sys is how the installer touches the machine: every command goes through a Runner, so the
// same engine can run for real, print what it would do (dry run), or be recorded by a test.
package sys

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"io"
	"os/exec"
	"strings"
	"sync"
)

// Cmd is one command. Stdin carries secrets (passphrases), so it is never logged.
type Cmd struct {
	Name  string
	Args  []string
	Stdin string
	Env   []string
	// Secret marks a command whose output carries a secret (a password hash), so the caller must
	// not write that output to the log.
	Secret bool
	// Stream receives each output line as it appears (bootc prints its progress there)
	Stream func(line string)
}

func (c Cmd) String() string {
	s := c.Name
	if len(c.Args) > 0 {
		s += " " + strings.Join(c.Args, " ")
	}
	if c.Stdin != "" {
		s += "   < (input not shown)"
	}
	return s
}

// Runner runs commands. Run returns the standard output; on failure the error carries the last
// lines of the command's own message.
type Runner interface {
	Run(ctx context.Context, c Cmd) (string, error)
}

// Real runs commands on this machine.
type Real struct{}

func (Real) Run(ctx context.Context, c Cmd) (string, error) {
	cmd := exec.CommandContext(ctx, c.Name, c.Args...)
	if c.Stdin != "" {
		cmd.Stdin = strings.NewReader(c.Stdin)
	}
	cmd.Env = append(cmd.Environ(), c.Env...)
	var out bytes.Buffer
	var errTail tail
	var mu sync.Mutex
	cmd.Stdout = io.MultiWriter(&out, &lineWriter{fn: c.Stream, mu: &mu})
	cmd.Stderr = io.MultiWriter(&errTail, &lineWriter{fn: c.Stream, mu: &mu})
	err := cmd.Run()
	if err != nil {
		msg := strings.TrimSpace(errTail.String())
		if msg == "" {
			msg = strings.TrimSpace(out.String())
		}
		if msg == "" {
			msg = err.Error()
		}
		if ctx.Err() != nil {
			return out.String(), ctx.Err()
		}
		return out.String(), fmt.Errorf("%s: %s", c.Name, lastLines(msg, 6))
	}
	return out.String(), nil
}

func lastLines(s string, n int) string {
	l := strings.Split(strings.TrimRight(s, "\n"), "\n")
	if len(l) > n {
		l = l[len(l)-n:]
	}
	return strings.Join(l, "\n")
}

// tail keeps the last 8 KiB written to it.
type tail struct{ b []byte }

func (t *tail) Write(p []byte) (int, error) {
	t.b = append(t.b, p...)
	if len(t.b) > 8192 {
		t.b = t.b[len(t.b)-8192:]
	}
	return len(p), nil
}
func (t *tail) String() string { return string(t.b) }

// lineWriter splits what it is given into lines for the stream callback (bootc and progress bars
// use \r as well as \n).
type lineWriter struct {
	fn  func(string)
	mu  *sync.Mutex
	buf bytes.Buffer
}

func (w *lineWriter) Write(p []byte) (int, error) {
	if w.fn == nil {
		return len(p), nil
	}
	w.mu.Lock()
	defer w.mu.Unlock()
	w.buf.Write(p)
	for {
		b := w.buf.Bytes()
		i := bytes.IndexAny(b, "\r\n")
		if i < 0 {
			break
		}
		line := strings.TrimSpace(string(b[:i]))
		w.buf.Next(i + 1)
		if line != "" {
			w.fn(line)
		}
	}
	return len(p), nil
}

// Dry prints what would run and pretends it worked. Queries (lsblk, blkid, mokutil...) are still
// answered by the real machine when ReadOnly lists them.
type Dry struct {
	Out      func(string)
	Answers  map[string]string // command name -> canned output
	ReadOnly map[string]bool   // command names that are safe to really run
}

func (d Dry) Run(ctx context.Context, c Cmd) (string, error) {
	if d.ReadOnly[c.Name] {
		return Real{}.Run(ctx, c)
	}
	if d.Out != nil {
		d.Out("would run: " + c.String())
	}
	return d.Answers[c.Name], nil
}

// Recorder is a fake for tests: it records every command and answers from Answers (keyed by "name
// arg0") or by name; Fail makes a command fail.
type Recorder struct {
	mu      sync.Mutex
	Cmds    []Cmd
	Answers map[string]string
	Fail    map[string]error
	// Hook runs after a command is recorded and can make its side effects (create the directories a
	// real bootc would)
	Hook func(Cmd)
	// FailFn makes a command fail by what it is (its arguments, for example) and not only by its
	// name; a nil error lets it through
	FailFn func(Cmd) error
}

func (r *Recorder) Run(ctx context.Context, c Cmd) (string, error) {
	r.mu.Lock()
	defer r.mu.Unlock()
	r.Cmds = append(r.Cmds, c)
	if r.Hook != nil {
		r.Hook(c)
	}
	if r.FailFn != nil {
		if err := r.FailFn(c); err != nil {
			return "", err
		}
	}
	key := c.Name
	if len(c.Args) > 0 {
		key += " " + c.Args[0]
	}
	if err, ok := r.Fail[key]; ok {
		return "", err
	}
	if err, ok := r.Fail[c.Name]; ok {
		return "", err
	}
	if s, ok := r.Answers[key]; ok {
		return s, nil
	}
	return r.Answers[c.Name], nil
}

// Lines returns the recorded commands as text, one per line.
func (r *Recorder) Lines() []string {
	var l []string
	for _, c := range r.Cmds {
		l = append(l, c.String())
	}
	return l
}

var ErrFake = errors.New("fake failure")
