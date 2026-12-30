package backend

import (
	"errors"
	"fmt"
	"regexp"
	"strconv"
	"strings"
)

// AudioNode is a sound output (sink) or input (source) from `wpctl status`.
type AudioNode struct {
	ID int `json:"id"`
	// the description WirePlumber shows, e.g. "Built-in Audio Analog Stereo"
	Name    string  `json:"name"`
	Default bool    `json:"default"`
	Volume  float64 `json:"volume"` // 1.0 is 100 %
	Muted   bool    `json:"muted"`
	// listed under Filters, by node name and without a volume: ReadAudio asks for both
	filter bool
}

// Audio is everything the Sound tab shows.
type Audio struct {
	Sinks   []AudioNode `json:"sinks"`
	Sources []AudioNode `json:"sources"`
}

var audioLine = regexp.MustCompile(`^[\s│├└─]*(\*)?\s*(\d+)\.\s+(.+?)\s+\[vol: ([0-9.]+)( MUTED)?\]\s*$`)

// a source under Filters: WirePlumber puts the microphone of a Bluetooth headset there
var filterSource = regexp.MustCompile(`^[\s│├└─]*(\*)?\s*(\d+)\.\s+(.+?)\s+\[Audio/Source\]\s*$`)

var nodeDescription = regexp.MustCompile(`(?m)^[\s*]*node\.description = "(.*)"\s*$`)

// a node that is only the inside of another one: wpctl lists it, but cannot make it the default
var internalClass = regexp.MustCompile(`(?m)^[\s*]*media\.class = "[^"]*/Internal"\s*$`)

var volumeLine = regexp.MustCompile(`^Volume: ([0-9.]+)( \[MUTED\])?`)

// ParseAudio reads the Sinks and Sources of the Audio section of `wpctl status`, and the sources
// listed under Filters. Everything else (devices, streams, video) is ignored, and so are the
// "Sink endpoints"-style subsections of older versions.
func ParseAudio(out string) Audio {
	var a Audio
	inAudio := false
	section := ""
	for _, raw := range strings.Split(out, "\n") {
		trim := strings.TrimLeft(raw, " │├└─")
		trim = strings.TrimSpace(trim)
		switch {
		case raw == "Audio":
			inAudio, section = true, ""
			continue
		case raw == "Video" || raw == "Settings":
			inAudio, section = false, ""
			continue
		}
		if !inAudio {
			continue
		}
		switch trim {
		case "Sinks:":
			section = "sinks"
			continue
		case "Sources:":
			section = "sources"
			continue
		case "Filters:":
			section = "filters"
			continue
		case "Devices:", "Streams:", "Sink endpoints:", "Source endpoints:":
			section = ""
			continue
		}
		if section == "" {
			continue
		}
		if section == "filters" {
			if g := filterSource.FindStringSubmatch(raw); g != nil {
				id, _ := strconv.Atoi(g[2])
				a.Sources = append(a.Sources, AudioNode{ID: id, Name: g[3], Default: g[1] == "*", filter: true})
			}
			continue
		}
		g := audioLine.FindStringSubmatch(raw)
		if g == nil {
			continue
		}
		id, _ := strconv.Atoi(g[2])
		vol, _ := strconv.ParseFloat(g[4], 64)
		n := AudioNode{ID: id, Name: g[3], Default: g[1] == "*", Volume: vol, Muted: g[5] != ""}
		if section == "sinks" {
			a.Sinks = append(a.Sinks, n)
		} else {
			a.Sources = append(a.Sources, n)
		}
	}
	return a
}

func ReadAudio() (Audio, error) {
	out, err := run("wpctl", "status")
	if err != nil {
		return Audio{}, err
	}
	a := ParseAudio(out)
	var sources []AudioNode
	for _, n := range a.Sources {
		info, err := run("wpctl", "inspect", strconv.Itoa(n.ID))
		if err == nil && internalClass.MatchString(info) {
			continue
		}
		if n.filter {
			completeFilter(&n, info)
		}
		sources = append(sources, n)
	}
	a.Sources = sources
	return a, nil
}

// completeFilter gives a source from the Filters list its description, from what inspect said, and
// its volume. A node that went away meanwhile keeps what the list said.
func completeFilter(n *AudioNode, info string) {
	if g := nodeDescription.FindStringSubmatch(info); g != nil {
		n.Name = g[1]
	}
	if out, err := run("wpctl", "get-volume", strconv.Itoa(n.ID)); err == nil {
		if g := volumeLine.FindStringSubmatch(out); g != nil {
			n.Volume, _ = strconv.ParseFloat(g[1], 64)
			n.Muted = g[2] != ""
		}
	}
}

// SetDefaultAudio makes the node the default output/input and remembers its name; WirePlumber also
// keeps the choice itself and switches back to it whenever that device reappears.
func SetDefaultAudio(n AudioNode, sink bool) error {
	if _, err := run("wpctl", "set-default", strconv.Itoa(n.ID)); err != nil {
		return err
	}
	return UpdateState(func(s *State) {
		if sink {
			s.AudioOutput = n.Name
		} else {
			s.AudioInput = n.Name
		}
	})
}

// AdjustVolume changes a node's volume by delta (0.05 = 5 points), never above 100 %.
func AdjustVolume(id int, delta float64) error {
	arg := fmt.Sprintf("%d%%+", int(delta*100+0.5))
	if delta < 0 {
		arg = fmt.Sprintf("%d%%-", int(-delta*100+0.5))
	}
	_, err := run("wpctl", "set-volume", "-l", "1.0", strconv.Itoa(id), arg)
	return err
}

func ToggleMute(id int) error {
	_, err := run("wpctl", "set-mute", strconv.Itoa(id), "toggle")
	return err
}

// Apply puts back what quarkos-control remembers if the system does not have it: the power profile,
// and the sound devices by name when they are present. It returns what it changed, one line each.
// Screens are not here: sway applies them from the include file itself.
func Apply() ([]string, error) {
	st := LoadState()
	var done []string
	var errs []string
	if st.PowerProfile != "" {
		if ps, err := ListProfiles(); err == nil {
			for _, p := range ps {
				if p.Name == st.PowerProfile && !p.Active {
					if _, err := run("powerprofilesctl", "set", p.Name); err != nil {
						errs = append(errs, err.Error())
					} else {
						done = append(done, "power profile "+p.Label)
					}
				}
			}
		}
	}
	if st.AudioOutput != "" || st.AudioInput != "" {
		if a, err := ReadAudio(); err == nil {
			for _, want := range []struct {
				name  string
				nodes []AudioNode
				kind  string
			}{{st.AudioOutput, a.Sinks, "output"}, {st.AudioInput, a.Sources, "input"}} {
				for _, n := range want.nodes {
					if want.name != "" && n.Name == want.name && !n.Default {
						if _, err := run("wpctl", "set-default", strconv.Itoa(n.ID)); err != nil {
							errs = append(errs, err.Error())
						} else {
							done = append(done, "sound "+want.kind+" "+n.Name)
						}
					}
				}
			}
		}
	}
	if st.Mirror != nil {
		if outs, err := ListOutputs(); err == nil {
			if src, dst, ok := MirrorToRestore(outs, st); ok {
				if err := StartMirror(src, dst); err != nil {
					errs = append(errs, err.Error())
				} else {
					done = append(done, "mirror of "+src+" on "+dst)
				}
			}
		}
	}
	if len(errs) > 0 {
		return done, errors.New(strings.Join(errs, "; "))
	}
	return done, nil
}
