package backend

import (
	"encoding/hex"
	"os"
	"path/filepath"
	"testing"
)

func TestDDCRequests(t *testing.T) {
	// seen on the X220 with a Samsung U32R59x: the request for the brightness (VCP 0x10) ends in 0xAC
	if got := hex.EncodeToString(ddcGetRequest(0x10)); got != "51820110ac" {
		t.Fatalf("get request %s", got)
	}
	// 50% of 100: 51 84 03 10 00 32, checksum 0x6E ^ the six bytes
	got := ddcSetRequest(0x10, 50)
	if hex.EncodeToString(got[:6]) != "518403100032" || got[6] != 0x6E^0x51^0x84^0x03^0x10^0x00^0x32 {
		t.Fatalf("set request %x", got)
	}
}

func TestDDCParseReply(t *testing.T) {
	// the real answer of that monitor: brightness 100 of 100
	r, _ := hex.DecodeString("6e880200100000640064a4")
	cur, max, ready, err := ddcParseReply(0x10, r)
	if err != nil || !ready || cur != 100 || max != 100 {
		t.Fatalf("%d %d %v %v", cur, max, ready, err)
	}
	// "not ready": a message without data, ask again
	r, _ = hex.DecodeString("6e80be0202000020202020")
	if _, _, ready, err := ddcParseReply(0x10, r); ready || err != nil {
		t.Fatalf("null reply should mean ask again: %v %v", ready, err)
	}
	// a damaged answer is an error, not a value
	r, _ = hex.DecodeString("6e880200100000640064a5")
	if _, _, _, err := ddcParseReply(0x10, r); err == nil {
		t.Fatal("a bad checksum was accepted")
	}
	// the monitor does not support the feature (result code 1)
	r, _ = hex.DecodeString("6e880201100000640064a5")
	if _, _, _, err := ddcParseReply(0x10, r); err == nil {
		t.Fatal("an unsupported feature was accepted")
	}
}

func TestInternalOutput(t *testing.T) {
	for n, want := range map[string]bool{"LVDS-1": true, "eDP-1": true, "DSI-1": true, "DP-1": false, "HDMI-A-1": false, "VGA-1": false} {
		if IsInternalOutput(n) != want {
			t.Errorf("%s: want %v", n, want)
		}
	}
}

func TestDDCDevice(t *testing.T) {
	root := t.TempDir()
	if err := os.MkdirAll(filepath.Join(root, "card1-DP-1"), 0o755); err != nil {
		t.Fatal(err)
	}
	// the kernel's links are relative ("../../../i2c-4") or bare ("i2c-6")
	if err := os.Symlink("i2c-6", filepath.Join(root, "card1-DP-1", "ddc")); err != nil {
		t.Fatal(err)
	}
	old := ddcDrmRoot
	ddcDrmRoot = root
	defer func() { ddcDrmRoot = old }()
	if dev, ok := DDCDevice("DP-1"); !ok || dev != "/dev/i2c-6" {
		t.Fatalf("%q %v", dev, ok)
	}
	if _, ok := DDCDevice("HDMI-A-1"); ok {
		t.Fatal("a connector with no ddc link has no bus")
	}
	if _, err := ReadDDCBrightness("HDMI-A-1"); err != ErrNoDDC {
		t.Fatalf("want ErrNoDDC, got %v", err)
	}
}
