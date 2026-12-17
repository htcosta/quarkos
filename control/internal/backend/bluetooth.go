package backend

import (
	"bufio"
	"context"
	"errors"
	"io"
	"os/exec"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"
)

// Device is a Bluetooth device BlueZ knows about: paired earlier, or just seen by a scan.
type Device struct {
	MAC       string `json:"mac"`
	Name      string `json:"name"`
	Paired    bool   `json:"paired"`
	Trusted   bool   `json:"trusted"`
	Connected bool   `json:"connected"`
}

// BtStatus is the adapter.
type BtStatus struct {
	Present     bool `json:"present"`
	Powered     bool `json:"powered"`
	Discovering bool `json:"discovering"`
}

var deviceLine = regexp.MustCompile(`^Device ([0-9A-Fa-f:]{17}) (.*)$`)

func parseDeviceLines(out string) map[string]string {
	m := map[string]string{}
	for _, line := range strings.Split(out, "\n") {
		if g := deviceLine.FindStringSubmatch(strings.TrimSpace(line)); g != nil {
			m[strings.ToUpper(g[1])] = g[2]
		}
	}
	return m
}

// unnamed reports BlueZ's placeholder for a device that never sent a name: its address with dashes.
func unnamed(name, mac string) bool {
	return name == "" || strings.EqualFold(name, strings.ReplaceAll(mac, ":", "-"))
}

// MergeDevices builds the device list from the four `bluetoothctl devices [filter]` outputs.
// Devices that never announced a name are left out: they are almost always other people's phones
// and beacons, and cannot be told apart anyway.
func MergeDevices(all, paired, trusted, connected string) []Device {
	pa, tr, co := parseDeviceLines(paired), parseDeviceLines(trusted), parseDeviceLines(connected)
	var devs []Device
	for mac, name := range parseDeviceLines(all) {
		_, isPaired := pa[mac]
		_, isConn := co[mac]
		if unnamed(name, mac) && !isPaired && !isConn {
			continue
		}
		_, isTrusted := tr[mac]
		devs = append(devs, Device{MAC: mac, Name: name, Paired: isPaired, Trusted: isTrusted, Connected: isConn})
	}
	sort.Slice(devs, func(i, j int) bool {
		a, b := devs[i], devs[j]
		if a.Connected != b.Connected {
			return a.Connected
		}
		if a.Paired != b.Paired {
			return a.Paired
		}
		if !strings.EqualFold(a.Name, b.Name) {
			return strings.ToLower(a.Name) < strings.ToLower(b.Name)
		}
		return a.MAC < b.MAC
	})
	return devs
}

func ParseBtShow(out string) BtStatus {
	st := BtStatus{}
	for _, line := range strings.Split(out, "\n") {
		l := strings.TrimSpace(line)
		switch {
		case strings.HasPrefix(l, "Controller "):
			st.Present = true
		case l == "Powered: yes":
			st.Powered = true
		case l == "Discovering: yes":
			st.Discovering = true
		}
	}
	return st
}

// ErrNoBluez is what a Bluetooth query reports when BlueZ does not answer: bluetooth.service only
// starts when an adapter exists, and without it bluetoothctl waits for BlueZ forever instead of
// failing.
const ErrNoBluez = "Bluetooth is not available (no adapter, or bluetooth.service is not running)"

// btQuick runs a bluetoothctl query that BlueZ answers at once. It gets a few seconds, and a
// timeout is reported as ErrNoBluez instead of "bluetoothctl timed out" after the 30 s default.
func btQuick(args ...string) (string, error) {
	ctx, cancel := context.WithTimeout(context.Background(), btQueryTimeout)
	defer cancel()
	out, err := Run(ctx, "", "bluetoothctl", args...)
	if err != nil && ctx.Err() != nil {
		return out, errors.New(ErrNoBluez)
	}
	return out, err
}

var btQueryTimeout = 5 * time.Second

func BtStatusNow() BtStatus {
	out, err := btQuick("show")
	if err != nil {
		return BtStatus{}
	}
	return ParseBtShow(out)
}

func ListDevices() ([]Device, error) {
	all, err := btQuick("devices")
	if err != nil {
		return nil, err
	}
	paired, _ := btQuick("devices", "Paired")
	trusted, _ := btQuick("devices", "Trusted")
	connected, _ := btQuick("devices", "Connected")
	return MergeDevices(all, paired, trusted, connected), nil
}

// ScanBluetooth discovers devices for the given number of seconds. New devices appear in
// ListDevices while it runs.
func ScanBluetooth(seconds int) error {
	ctx, cancel := context.WithTimeout(context.Background(), time.Duration(seconds+10)*time.Second)
	defer cancel()
	_, err := Run(ctx, "", "bluetoothctl", "--timeout", itoa(seconds), "scan", "on")
	return err
}

func itoa(n int) string { return strconv.Itoa(n) }

func SetBtPower(on bool) error {
	state := "off"
	if on {
		_, _ = run("rfkill", "unblock", "bluetooth")
		state = "on"
	}
	_, err := btQuick("power", state)
	return err
}

func ConnectDevice(mac string) error {
	out, err := run("bluetoothctl", "connect", mac)
	return btResult(out, err, "Connection successful")
}

func DisconnectDevice(mac string) error {
	out, err := run("bluetoothctl", "disconnect", mac)
	return btResult(out, err, "Successful disconnected")
}

// ForgetDevice unpairs and removes the device from BlueZ.
func ForgetDevice(mac string) error {
	out, err := run("bluetoothctl", "remove", mac)
	return btResult(out, err, "Device has been removed")
}

func btResult(out string, err error, ok string) error {
	if err != nil {
		return err
	}
	if strings.Contains(out, ok) {
		return nil
	}
	for _, line := range strings.Split(out, "\n") {
		if strings.Contains(line, "Failed") || strings.Contains(line, "not available") || strings.Contains(line, "No default controller") {
			return errors.New(strings.TrimSpace(stripANSI(line)))
		}
	}
	return nil
}

var ansi = regexp.MustCompile(`\x1b\[[0-9;?]*[a-zA-Z]|\x01|\x02`)

func stripANSI(s string) string { return ansi.ReplaceAllString(s, "") }

// PairEvent is something a pairing session wants the user to see or answer.
type PairEvent struct {
	Kind string // log, confirm (yes/no), pin (text answer), display (show this code), done, fail
	Text string
}

// PairSession drives one interactive `bluetoothctl`: it registers an agent, pairs, trusts and
// connects, and turns the agent's questions into events. Pairing needs a running agent to answer
// "confirm passkey" and PIN requests, which the one-shot bluetoothctl commands do not provide.
type PairSession struct {
	Events chan PairEvent
	stdin  io.WriteCloser
	cmd    *exec.Cmd
	mu     sync.Mutex
	closed bool
	mac    string
}

var (
	reConfirm = regexp.MustCompile(`Confirm passkey (\d+)`)
	reDisplay = regexp.MustCompile(`(?:Passkey|PIN code): (\S+)`)
	reEnter   = regexp.MustCompile(`Enter (?:PIN code|passkey)`)
	reAuth    = regexp.MustCompile(`Authorize service|Request authorization`)
)

// ClassifyPairLine decides what one line of bluetoothctl output means; exported for tests.
func ClassifyPairLine(line string) (PairEvent, bool) {
	line = strings.TrimSpace(stripANSI(line))
	if line == "" {
		return PairEvent{}, false
	}
	switch {
	case reConfirm.MatchString(line):
		return PairEvent{"confirm", "Does the device show the code " + reConfirm.FindStringSubmatch(line)[1] + "?"}, true
	case reEnter.MatchString(line):
		return PairEvent{"pin", "Enter the code the device asks for"}, true
	case reAuth.MatchString(line):
		return PairEvent{"confirm", "Allow the device to connect?"}, true
	case strings.HasPrefix(line, "[agent]") && reDisplay.MatchString(line):
		return PairEvent{"display", "Type " + reDisplay.FindStringSubmatch(line)[1] + " on the device"}, true
	case strings.Contains(line, "Pairing successful"):
		return PairEvent{"paired", "Paired"}, true
	case strings.Contains(line, "Connection successful"):
		return PairEvent{"done", "Connected"}, true
	case strings.Contains(line, "Failed to pair"), strings.Contains(line, "Failed to connect"), strings.Contains(line, "not available"),
		strings.Contains(line, "No default controller"), strings.Contains(line, "AuthenticationFailed"), strings.Contains(line, "AuthenticationCanceled"):
		return PairEvent{"fail", line}, true
	}
	return PairEvent{}, false
}

// StartPair pairs with mac. Read Events until a "done" or "fail"; answer "confirm" and "pin" events
// with Reply.
func StartPair(mac string) (*PairSession, error) {
	cmd := exec.Command("bluetoothctl")
	stdin, err := cmd.StdinPipe()
	if err != nil {
		return nil, err
	}
	stdout, err := cmd.StdoutPipe()
	if err != nil {
		return nil, err
	}
	cmd.Stderr = cmd.Stdout
	if err := cmd.Start(); err != nil {
		return nil, err
	}
	ps := &PairSession{Events: make(chan PairEvent, 32), stdin: stdin, cmd: cmd, mac: mac}
	go func() {
		sc := bufio.NewScanner(stdout)
		paired := false
		for sc.Scan() {
			ev, ok := ClassifyPairLine(sc.Text())
			if !ok {
				continue
			}
			if ev.Kind == "paired" && !paired {
				paired = true
				ps.send("trust " + mac)
				ps.send("connect " + mac)
			}
			ps.Events <- ev
			if ev.Kind == "done" || ev.Kind == "fail" {
				ps.Close()
				return
			}
		}
		ps.Events <- PairEvent{"fail", "bluetoothctl ended"}
		ps.Close()
	}()
	go func() { // overall limit: a device that never answers must not leave the dialog open for ever
		time.Sleep(75 * time.Second)
		ps.mu.Lock()
		closed := ps.closed
		ps.mu.Unlock()
		if !closed {
			ps.Events <- PairEvent{"fail", "timed out"}
			ps.Close()
		}
	}()
	ps.send("agent on")
	ps.send("default-agent")
	ps.send("pair " + mac)
	return ps, nil
}

func (p *PairSession) send(line string) {
	p.mu.Lock()
	defer p.mu.Unlock()
	if !p.closed {
		_, _ = io.WriteString(p.stdin, line+"\n")
	}
}

// Reply answers a "confirm" ("yes"/"no") or "pin" event.
func (p *PairSession) Reply(text string) { p.send(text) }

// Close ends the session; the pairing stays if it had succeeded.
func (p *PairSession) Close() {
	p.mu.Lock()
	if p.closed {
		p.mu.Unlock()
		return
	}
	p.closed = true
	_, _ = io.WriteString(p.stdin, "quit\n")
	p.stdin.Close()
	p.mu.Unlock()
	go func() {
		done := make(chan struct{})
		go func() { _ = p.cmd.Wait(); close(done) }()
		select {
		case <-done:
		case <-time.After(3 * time.Second):
			_ = p.cmd.Process.Kill()
		}
	}()
}
