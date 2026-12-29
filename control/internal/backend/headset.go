package backend

import (
	"encoding/json"
	"errors"
	"strconv"
	"strings"
	"time"
)

// Headset is a connected Bluetooth headset that can switch between music mode (A2DP: stereo, no
// microphone) and call mode (HFP/HSP: its microphone, mono sound).
type Headset struct {
	ID   int    `json:"id"`
	Name string `json:"name"`
	Call bool   `json:"call"`
	// the profile numbers of the two modes
	music, call int
}

type pwProfile struct {
	Index     int    `json:"index"`
	Name      string `json:"name"`
	Priority  int    `json:"priority"`
	Available string `json:"available"`
}

// bestProfile prefers the profile called base (the best codec), then the highest priority among
// base-* (one per codec).
func bestProfile(all []pwProfile, base string) (int, bool) {
	best, found := pwProfile{}, false
	for _, p := range all {
		if p.Available == "no" || (p.Name != base && !strings.HasPrefix(p.Name, base+"-")) {
			continue
		}
		if p.Name == base {
			return p.Index, true
		}
		if !found || p.Priority > best.Priority {
			best, found = p, true
		}
	}
	return best.Index, found
}

// ParseHeadsets reads the Bluetooth devices with both modes from `pw-dump`.
func ParseHeadsets(out string) ([]Headset, error) {
	var objects []struct {
		ID   int    `json:"id"`
		Type string `json:"type"`
		Info struct {
			Props  map[string]any `json:"props"`
			Params struct {
				EnumProfile []pwProfile
				Profile     []pwProfile
			} `json:"params"`
		} `json:"info"`
	}
	if err := json.Unmarshal([]byte(out), &objects); err != nil {
		return nil, err
	}
	var found []Headset
	for _, o := range objects {
		if o.Type != "PipeWire:Interface:Device" || o.Info.Props["device.api"] != "bluez5" {
			continue
		}
		music, hasMusic := bestProfile(o.Info.Params.EnumProfile, "a2dp-sink")
		call, hasCall := bestProfile(o.Info.Params.EnumProfile, "headset-head-unit")
		if !hasMusic || !hasCall {
			continue
		}
		name, _ := o.Info.Props["device.description"].(string)
		h := Headset{ID: o.ID, Name: name, music: music, call: call}
		for _, p := range o.Info.Params.Profile {
			h.Call = strings.HasPrefix(p.Name, "headset-head-unit")
		}
		found = append(found, h)
	}
	return found, nil
}

// ReadHeadsets lists the connected headsets. An error leaves the Sound page without the switch.
func ReadHeadsets() ([]Headset, error) {
	out, err := run("pw-dump")
	if err != nil {
		return nil, err
	}
	return ParseHeadsets(out)
}

// micWait is how long the microphone of a headset may take to appear after the switch
var micWait = 3 * time.Second

// SetCallMode switches the headset. In call mode its microphone also becomes the default input: a
// remembered choice would otherwise keep applications on the computer's microphone. It is not
// remembered in our state, so WirePlumber goes back to that choice when the microphone goes away.
func SetCallMode(h Headset, on bool) error {
	profile := h.music
	if on {
		profile = h.call
	}
	if _, err := run("wpctl", "set-profile", strconv.Itoa(h.ID), strconv.Itoa(profile)); err != nil {
		return err
	}
	if !on {
		return nil
	}
	for end := time.Now().Add(micWait); ; {
		a, err := ReadAudio()
		if err != nil {
			return err
		}
		for _, n := range a.Sources {
			if n.Name == h.Name {
				_, err := run("wpctl", "set-default", strconv.Itoa(n.ID))
				return err
			}
		}
		if !time.Now().Before(end) {
			return errors.New("call mode is on, but the microphone of " + h.Name + " did not appear")
		}
		time.Sleep(200 * time.Millisecond)
	}
}
