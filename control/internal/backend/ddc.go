package backend

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"syscall"
	"time"
)

// DDC/CI: the brightness of an external monitor, set over the DDC wires of its cable (VCP feature
// 0x10, "luminance"). A laptop panel has a backlight that brightnessctl drives; a monitor has none,
// it listens on the I2C bus that the graphics driver exposes for the connector.
//
// The bus is the file /dev/i2c-N, and the connector names it: /sys/class/drm/cardX-DP-1/ddc points
// at i2c-N. Opening it takes the udev rule 60-quarkos-ddc.rules (the logged-in user gets access to
// the buses that belong to the graphics card and to nothing else).
const (
	i2cSlave      = 0x0703 // I2C_SLAVE ioctl
	ddcAddr       = 0x37   // the address every DDC/CI monitor listens on
	vcpBrightness = 0x10
)

// ErrNoDDC is returned when the connector has no I2C bus or the monitor does not answer: the
// monitor's own buttons are the only way then.
var ErrNoDDC = errors.New("this monitor does not answer on its DDC wires (DDC/CI may be off in its menu)")

// ddcChecksum is the XOR of the seed (the destination or source address byte) and every byte of the
// message.
func ddcChecksum(seed byte, b []byte) byte {
	c := seed
	for _, x := range b {
		c ^= x
	}
	return c
}

// ddcGetRequest is the message that asks for the value of a VCP feature.
func ddcGetRequest(code byte) []byte {
	m := []byte{0x51, 0x82, 0x01, code}
	return append(m, ddcChecksum(0x6E, m))
}

// ddcSetRequest is the message that sets a VCP feature to v.
func ddcSetRequest(code byte, v uint16) []byte {
	m := []byte{0x51, 0x84, 0x03, code, byte(v >> 8), byte(v)}
	return append(m, ddcChecksum(0x6E, m))
}

// ddcParseReply reads the answer to a get request: 6E 88 02 result code type maxHi maxLo curHi
// curLo checksum.
// A monitor that is not ready answers "6E 80 BE", a message with no data: the caller asks again.
func ddcParseReply(code byte, r []byte) (cur, max int, ready bool, err error) {
	if len(r) >= 3 && r[1] == 0x80 {
		return 0, 0, false, nil
	}
	if len(r) < 11 || r[1] != 0x88 || r[2] != 0x02 {
		return 0, 0, false, fmt.Errorf("unexpected DDC reply % x", r)
	}
	if ddcChecksum(0x50, r[:10]) != r[10] {
		return 0, 0, false, fmt.Errorf("DDC reply with a bad checksum")
	}
	if r[3] != 0 {
		return 0, 0, false, fmt.Errorf("the monitor does not support this setting")
	}
	if r[4] != code {
		return 0, 0, false, fmt.Errorf("the monitor answered for another setting")
	}
	return int(r[8])<<8 | int(r[9]), int(r[6])<<8 | int(r[7]), true, nil
}

// IsInternalOutput tells a laptop panel (backlight) from an external screen (DDC/CI).
func IsInternalOutput(name string) bool {
	n := strings.ToLower(name)
	return strings.HasPrefix(n, "lvds") || strings.HasPrefix(n, "edp") || strings.HasPrefix(n, "dsi")
}

// ddcDrmRoot is where the connectors are listed; a test points it at a fake tree.
var ddcDrmRoot = "/sys/class/drm"

// DDCDevice finds the I2C bus file of a connector ("DP-1" -> "/dev/i2c-6").
func DDCDevice(connector string) (string, bool) {
	links, _ := filepath.Glob(filepath.Join(ddcDrmRoot, "card*-"+connector, "ddc"))
	for _, l := range links {
		t, err := os.Readlink(l)
		if err != nil {
			continue
		}
		b := filepath.Base(t)
		if strings.HasPrefix(b, "i2c-") {
			return "/dev/" + b, true
		}
	}
	return "", false
}

// ddcLock keeps two requests apart: a monitor answers one at a time and wants a pause between them.
var ddcDelay = 50 * time.Millisecond

func openDDC(connector string) (*os.File, error) {
	dev, ok := DDCDevice(connector)
	if !ok {
		return nil, ErrNoDDC
	}
	f, err := os.OpenFile(dev, os.O_RDWR, 0)
	if err != nil {
		if errors.Is(err, os.ErrPermission) {
			return nil, fmt.Errorf("no access to %s (the udev rule 60-quarkos-ddc.rules gives the logged-in user the display buses)", dev)
		}
		return nil, err
	}
	if _, _, e := syscall.Syscall(syscall.SYS_IOCTL, f.Fd(), i2cSlave, ddcAddr); e != 0 {
		f.Close()
		return nil, e
	}
	return f, nil
}

// ReadDDCBrightness returns the monitor's brightness in percent of its own maximum.
func ReadDDCBrightness(connector string) (int, error) {
	f, err := openDDC(connector)
	if err != nil {
		return 0, err
	}
	defer f.Close()
	req := ddcGetRequest(vcpBrightness)
	// the first request after a pause often gets the "not ready" answer; ask again a few times
	for try := 0; try < 6; try++ {
		if _, err := f.Write(req); err != nil {
			return 0, ErrNoDDC
		}
		time.Sleep(100*time.Millisecond + time.Duration(try)*60*time.Millisecond)
		buf := make([]byte, 12)
		n, err := f.Read(buf)
		if err != nil {
			return 0, ErrNoDDC
		}
		cur, max, ready, perr := ddcParseReply(vcpBrightness, buf[:n])
		if perr != nil {
			return 0, perr
		}
		if !ready {
			continue
		}
		if max <= 0 {
			return 0, ErrNoDDC
		}
		return clampPercent(cur * 100 / max), nil
	}
	return 0, ErrNoDDC
}

// SetDDCBrightness sets the monitor's brightness from a percentage of its maximum.
func SetDDCBrightness(connector string, percent int) error {
	percent = clampPercent(percent)
	f, err := openDDC(connector)
	if err != nil {
		return err
	}
	defer f.Close()
	// the setting is relative to the monitor's own maximum, which is not always 100
	max := 100
	req := ddcGetRequest(vcpBrightness)
	for try := 0; try < 6; try++ {
		if _, err := f.Write(req); err != nil {
			return ErrNoDDC
		}
		time.Sleep(100*time.Millisecond + time.Duration(try)*60*time.Millisecond)
		buf := make([]byte, 12)
		n, err := f.Read(buf)
		if err != nil {
			return ErrNoDDC
		}
		_, m, ready, perr := ddcParseReply(vcpBrightness, buf[:n])
		if perr != nil {
			return perr
		}
		if ready {
			if m > 0 {
				max = m
			}
			break
		}
	}
	time.Sleep(ddcDelay)
	if _, err := f.Write(ddcSetRequest(vcpBrightness, uint16(percent*max/100))); err != nil {
		return ErrNoDDC
	}
	time.Sleep(ddcDelay)
	return nil
}

// StepDDCBrightness moves an external monitor's brightness by delta percent points and returns the
// new value.
func StepDDCBrightness(connector string, delta int) (int, error) {
	cur, err := ReadDDCBrightness(connector)
	if err != nil {
		return 0, err
	}
	next := clampPercent(cur + delta)
	if err := SetDDCBrightness(connector, next); err != nil {
		return 0, err
	}
	return next, nil
}

func clampPercent(p int) int {
	if p < 0 {
		return 0
	}
	if p > 100 {
		return 100
	}
	return p
}
