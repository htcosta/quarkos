package ui

import (
	"context"
	"fmt"
	"os"
	"time"

	tea "github.com/charmbracelet/bubbletea"

	"quarkos/installer/internal/answers"
)

// Run shows the interface and, when the person finishes, does what they chose (restart, power off,
// or leave a shell).
func Run(ctx context.Context, c Config) error {
	a := answers.Defaults()
	if c.Image != "" {
		a.Image.Source = c.Image
	}
	p := tea.NewProgram(New(ctx, c.Backend, a), tea.WithAltScreen())
	m, err := p.Run()
	if err != nil {
		return err
	}
	switch Exit(m) {
	case "reboot":
		return leave(ctx, "Restarting...", c.Backend.Reboot)
	case "poweroff":
		return leave(ctx, "Powering off...", c.Backend.Poweroff)
	case "shell":
		fmt.Fprintln(os.Stderr, "Leaving the installer. Run quarkos-install to start it again.")
	}
	return nil
}

// leave starts the restart or the power off and then waits for it. systemctl only queues the
// shutdown and returns at once: if this program returned too, the live session would go on to a
// shell, which does not stop when the shutdown asks it to, and the shutdown would wait for it.
// Waiting here, the shutdown ends this program (SIGTERM) like any other service.
func leave(ctx context.Context, msg string, do func() error) error {
	fmt.Fprint(os.Stdout, "\033[2J\033[H"+msg+"\n")
	if err := do(); err != nil {
		return err
	}
	select {
	case <-ctx.Done():
	case <-time.After(2 * time.Minute):
	}
	return nil
}
