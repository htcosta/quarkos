// quarkos-control (qctl): one terminal interface for the dashboard, Wi-Fi, Bluetooth, network, VPN,
// firewall, sound, displays, power, security, SELinux, logs, hardware, updates and backup.
//
//	quarkos-control [section]        open the interface on that section
//	quarkos-control session          the session menu: lock, log out, suspend, restart, shut down
//	quarkos-control apply            put back the power profile and sound devices it remembers
//	quarkos-control backup run JOB   run a backup job now (the systemd timer runs the same command)
//	quarkos-control dump <area>      print what the backend sees as JSON (for debugging)
package main

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"strings"
	"time"

	tea "github.com/charmbracelet/bubbletea"

	"quarkos/control/internal/backend"
	"quarkos/control/internal/ui"
)

var version = "dev"

func main() {
	args := os.Args[1:]
	cmd := ""
	if len(args) > 0 {
		cmd = args[0]
	}
	switch cmd {
	case "-v", "--version", "version":
		fmt.Println("quarkos-control", version)
	case "-h", "--help", "help":
		fmt.Print(usage)
	case "session":
		p := tea.NewProgram(ui.NewSession(), tea.WithAltScreen())
		if _, err := p.Run(); err != nil {
			fmt.Fprintln(os.Stderr, "quarkos-control:", err)
			os.Exit(1)
		}
	case "apply":
		done, err := backend.Apply()
		for _, d := range done {
			fmt.Println("restored", d)
		}
		if err != nil {
			fmt.Fprintln(os.Stderr, "quarkos-control apply:", err)
			os.Exit(1)
		}
	case "backup":
		if len(args) == 1 {
			openUI(cmd) // `quarkos-control backup` is also the section of that name
			return
		}
		if len(args) == 3 && args[1] == "run" {
			if err := backend.RunBackup(args[2], os.Stdout, time.Now()); err != nil {
				fmt.Fprintln(os.Stderr, "quarkos-control backup:", err)
				os.Exit(1)
			}
			return
		}
		if len(args) >= 3 && args[1] == "restic" {
			rest := args[3:]
			if len(rest) > 0 && rest[0] == "--" {
				rest = rest[1:]
			}
			if err := backend.ResticExec(args[2], rest, os.Stdin, os.Stdout, os.Stderr); err != nil {
				fmt.Fprintln(os.Stderr, "quarkos-control backup restic:", err)
				var ee *exec.ExitError
				if errors.As(err, &ee) {
					os.Exit(ee.ExitCode())
				}
				os.Exit(1)
			}
			return
		}
		if len(args) == 3 && args[1] == "snapshots" {
			for _, j := range backend.LoadJobs() {
				if j.ID == args[2] {
					if err := backend.RefreshSnapshots(j); err != nil {
						fmt.Fprintln(os.Stderr, "quarkos-control backup snapshots:", err)
						os.Exit(1)
					}
					return
				}
			}
			fmt.Fprintln(os.Stderr, "quarkos-control backup snapshots: no such job")
			os.Exit(1)
		}
		fmt.Fprint(os.Stderr, usage)
		os.Exit(2)
	case "dump":
		if len(args) < 2 {
			fmt.Fprint(os.Stderr, usage)
			os.Exit(2)
		}
		dump(args[1])
	default:
		openUI(cmd)
	}
}

func openUI(section string) {
	p := tea.NewProgram(ui.New(section), tea.WithAltScreen(), tea.WithMouseCellMotion())
	if _, err := p.Run(); err != nil {
		fmt.Fprintln(os.Stderr, "quarkos-control:", err)
		os.Exit(1)
	}
}

const usage = `quarkos-control (qctl): the control center of the machine in one terminal interface

  quarkos-control [section]            open it, on that section (dashboard wifi bluetooth network vpn firewall traffic sound displays
                                       power security selinux logs hardware updates backup trash)
  quarkos-control session              the session menu: lock, log out, suspend, restart, shut down
  quarkos-control apply                restore the remembered power profile and sound devices
  quarkos-control backup run JOB       run a backup job now (the timer runs the same command)
  quarkos-control backup restic JOB -- ARGS   restic for the job (the keys come from the service that systemd hands them to: use it through the Backup section)
  quarkos-control dump wifi|bluetooth|screens|vpn|power|sound|state|logs
`

func dump(area string) {
	var v any
	var err error
	switch area {
	case "wifi":
		var nets []backend.Network
		nets, err = backend.ScanWifi(false)
		v = map[string]any{"status": backend.WifiStatusNow(), "networks": nets}
	case "bluetooth", "bt":
		var devs []backend.Device
		devs, err = backend.ListDevices()
		v = map[string]any{"status": backend.BtStatusNow(), "devices": devs}
	case "screens":
		v, err = backend.ListOutputs()
	case "vpn":
		v, err = backend.VPNClients()
	case "power":
		var ps []backend.Profile
		ps, err = backend.ListProfiles()
		v = map[string]any{"profiles": ps, "battery": backend.ReadBattery()}
	case "sound":
		v, err = backend.ReadAudio()
	case "state":
		v = backend.LoadState()
	case "backup-unit":
		// the system service unit of the first job (what Backup writes to /etc/systemd/system), for
		// looking at and for trying
		js := backend.LoadJobs()
		if len(js) == 0 {
			fmt.Fprintln(os.Stderr, "no backup job")
			os.Exit(1)
		}
		u := os.Getenv("USER")
		fmt.Print(js[0].ServiceUnit(u))
		return
	case "logs":
		// what the Logs section and the dashboard read from the journal, with the peak memory this
		// process needed to read it (a regression check)
		ps, perr := backend.ReadProblems("-24h", nil)
		ds, derr := backend.ReadDenials("-24h")
		// different messages, as the dashboard counts them, and the floods among them (a message that
		// repeated backend.FloodMin times or more)
		errs, warns := 0, 0
		var floods []string
		for _, p := range ps {
			if p.Level <= 3 {
				errs++
			} else {
				warns++
			}
			if p.Flood() {
				floods = append(floods, fmt.Sprintf("%d x %s: %.60s", p.Count, p.Source, p.Message))
			}
		}
		peak := ""
		if b, e := os.ReadFile("/proc/self/status"); e == nil {
			for _, l := range strings.Split(string(b), "\n") {
				if strings.HasPrefix(l, "VmHWM:") {
					peak = strings.TrimSpace(strings.TrimPrefix(l, "VmHWM:"))
				}
			}
		}
		v = map[string]any{"messages": len(ps), "errors": errs, "warnings": warns, "floods": floods, "denials": len(ds), "peak_memory": peak, "problems_error": fmt.Sprint(perr), "denials_error": fmt.Sprint(derr)}
	default:
		fmt.Fprint(os.Stderr, usage)
		os.Exit(2)
	}
	if err != nil {
		fmt.Fprintln(os.Stderr, "quarkos-control:", err)
		os.Exit(1)
	}
	b, _ := json.MarshalIndent(v, "", "  ")
	fmt.Println(string(b))
}
