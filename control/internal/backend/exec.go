// Package backend wraps the tools the system already uses (NetworkManager, BlueZ, sway,
// power-profiles-daemon, WirePlumber) and parses their output. Nothing here talks to a daemon
// directly: the tools stay the single source of truth, so what quarkos-control shows and what a
// script or another tool does can never disagree.
package backend

import (
	"bufio"
	"bytes"
	"context"
	"errors"
	"os/exec"
	"strings"
	"time"
)

// Run executes a command and returns its standard output. It is a variable so tests can replace it.
// On failure the error text is the command's own message (stderr, or stdout when stderr is empty),
// not just "exit status 1".
var Run = func(ctx context.Context, stdin, name string, args ...string) (string, error) {
	if _, hasDeadline := ctx.Deadline(); !hasDeadline {
		var cancel context.CancelFunc
		ctx, cancel = context.WithTimeout(ctx, 30*time.Second)
		defer cancel()
	}
	cmd := exec.CommandContext(ctx, name, args...)
	if stdin != "" {
		cmd.Stdin = strings.NewReader(stdin)
	}
	var out, errb bytes.Buffer
	cmd.Stdout, cmd.Stderr = &out, &errb
	if err := cmd.Run(); err != nil {
		msg := strings.TrimSpace(errb.String())
		if msg == "" {
			msg = strings.TrimSpace(out.String())
		}
		if msg == "" {
			msg = err.Error()
		}
		if errors.Is(ctx.Err(), context.DeadlineExceeded) {
			msg = name + " timed out"
		}
		return out.String(), errors.New(firstLine(msg))
	}
	return out.String(), nil
}

func run(name string, args ...string) (string, error) {
	return Run(context.Background(), "", name, args...)
}

func firstLine(s string) string {
	if i := strings.IndexByte(s, '\n'); i >= 0 {
		return s[:i]
	}
	return s
}

// RunLines runs a command and hands each line of its standard output to fn as it arrives, keeping
// none of it: the journal can answer with hundreds of thousands of lines (a Bluetooth controller
// that fails every few milliseconds did), and holding them all took 400 MB. A line longer than a
// megabyte is skipped. It is a variable so tests can replace it. The error is the command's own
// message, as for Run; a command that exits with a status after printing is not an error here when
// the caller says so with ok.
var RunLines = func(ctx context.Context, name string, args []string, fn func(line []byte)) error {
	if _, hasDeadline := ctx.Deadline(); !hasDeadline {
		var cancel context.CancelFunc
		ctx, cancel = context.WithTimeout(ctx, 30*time.Second)
		defer cancel()
	}
	cmd := exec.CommandContext(ctx, name, args...)
	var errb bytes.Buffer
	cmd.Stderr = &errb
	stdout, err := cmd.StdoutPipe()
	if err != nil {
		return err
	}
	if err := cmd.Start(); err != nil {
		return err
	}
	r := bufio.NewReaderSize(stdout, 64<<10)
	var long []byte
	skipping := false
	for {
		line, isPrefix, rerr := r.ReadLine()
		if rerr != nil {
			break
		}
		if !isPrefix && long == nil && !skipping {
			fn(line)
			continue
		}
		// part of a long line: gathered up to a megabyte, dropped beyond that
		if !skipping {
			long = append(long, line...)
			if len(long) > 1<<20 {
				skipping, long = true, nil
			}
		}
		if !isPrefix {
			if !skipping && long != nil {
				fn(long)
			}
			long, skipping = nil, false
		}
	}
	if err := cmd.Wait(); err != nil {
		msg := strings.TrimSpace(errb.String())
		if msg == "" {
			msg = err.Error()
		}
		if errors.Is(ctx.Err(), context.DeadlineExceeded) {
			msg = name + " timed out"
		}
		return errors.New(firstLine(msg))
	}
	return nil
}
