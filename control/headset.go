package main

import (
	"context"
	"encoding/json"

	"quarkos/control/internal/backend"
)

// barSignal is the "signal" of custom/headset in the waybar config
const barSignal = "8"

// headsetBar is the waybar module: a microphone while a headset is in call mode, else nothing
func headsetBar(headsets []backend.Headset) string {
	m := map[string]string{"text": ""}
	for _, h := range headsets {
		if h.Call {
			m = map[string]string{"text": "", "class": "call",
				"tooltip": h.Name + ": headset microphone on, mono sound. Super+m switches back"}
			break
		}
	}
	b, _ := json.Marshal(m)
	return string(b)
}

// headsetToggle switches headsets in call mode back to music mode, or with none the first one to
// call mode. It says what it did in a notification and updates the bar.
func headsetToggle() error {
	title, text, err := toggleHeadsets()
	if err != nil {
		title, text = "Headset microphone", err.Error()
	}
	run := func(name string, args ...string) { _, _ = backend.Run(context.Background(), "", name, args...) }
	run("notify-send", "-a", "quarkos", "-h", "string:x-canonical-private-synchronous:headset", title, text)
	run("pkill", "-RTMIN+"+barSignal, "-x", "waybar")
	return err
}

func toggleHeadsets() (title, text string, err error) {
	headsets, err := backend.ReadHeadsets()
	if err != nil {
		return "", "", err
	}
	if len(headsets) == 0 {
		return "No headset", "No Bluetooth headset with a microphone is connected.", nil
	}
	off := false
	for _, h := range headsets {
		if !h.Call {
			continue
		}
		if err := backend.SetCallMode(h, false); err != nil {
			return "", "", err
		}
		off = true
	}
	if off {
		return "Headset microphone off", "Stereo sound again. Calls use the computer's microphone.", nil
	}
	if err := backend.SetCallMode(headsets[0], true); err != nil {
		return "", "", err
	}
	return "Headset microphone on", headsets[0].Name + ": mono sound until you press Super+m again.", nil
}
