package backend

import (
	"encoding/json"
	"errors"
	"fmt"
	"maps"
	"math"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"slices"
	"sort"
	"strings"
	"unicode"
)

// Mode is one resolution/refresh combination a screen offers. Refresh is in millihertz, as niri
// reports it.
type Mode struct {
	Width   int `json:"width"`
	Height  int `json:"height"`
	Refresh int `json:"refresh_rate"`
}

func (m Mode) Hz() float64 { return float64(m.Refresh) / 1000 }

// String is the form niri takes a mode in.
func (m Mode) String() string { return fmt.Sprintf("%dx%d@%.3f", m.Width, m.Height, m.Hz()) }

// Label is the form the list shows.
func (m Mode) Label() string { return fmt.Sprintf("%d x %d  %.0f Hz", m.Width, m.Height, m.Hz()) }

type Rect struct {
	X      int `json:"x"`
	Y      int `json:"y"`
	Width  int `json:"width"`
	Height int `json:"height"`
}

// Output is one screen, from `niri msg outputs`.
type Output struct {
	Name        string
	Make        string
	Model       string
	Serial      string
	Active      bool
	Scale       float64
	Transform   string // as niri takes it: "normal", "90", "flipped-90"
	Rect        Rect
	CurrentMode *Mode
	Modes       []Mode
}

// ID is what quarkos-control remembers a screen by, and what niri accepts instead of a connector
// name: "Make Model Serial". A screen that tells nothing about itself goes by its connector.
func (o Output) ID() string {
	id := strings.NewReplacer(`"`, "", "\n", " ").Replace(strings.Join([]string{o.Make, o.Model, o.Serial}, " "))
	if id == "Unknown Unknown Unknown" {
		return o.Name
	}
	return id
}

// Label is the screen's name for people.
func (o Output) Label() string {
	l := strings.TrimSpace(o.Make + " " + o.Model)
	if l == "" || strings.Contains(l, "Unknown Unknown") {
		return o.Name
	}
	return l + " (" + o.Name + ")"
}

// LogicalSize is the size on the desktop: pixels divided by the scale, width and height swapped for
// a rotated screen.
func (o Output) LogicalSize() (int, int) {
	if o.Rect.Width > 0 && o.Active {
		return o.Rect.Width, o.Rect.Height
	}
	w, h := 0, 0
	if o.CurrentMode != nil {
		w, h = o.CurrentMode.Width, o.CurrentMode.Height
	}
	if strings.HasPrefix(o.Transform, "90") || strings.HasPrefix(o.Transform, "270") || strings.HasPrefix(o.Transform, "flipped-90") || strings.HasPrefix(o.Transform, "flipped-270") {
		w, h = h, w
	}
	s := o.Scale
	if s <= 0 {
		s = 1
	}
	return int(math.Round(float64(w) / s)), int(math.Round(float64(h) / s))
}

// ParseOutputs reads `niri msg --json outputs`: an object with a screen for each connector. The
// panel of a laptop comes first, the others follow by name.
func ParseOutputs(js string) ([]Output, error) {
	var found map[string]struct {
		Make    string  `json:"make"`
		Model   string  `json:"model"`
		Serial  *string `json:"serial"`
		Modes   []Mode  `json:"modes"`
		Current *int    `json:"current_mode"`
		Logical *struct {
			Rect
			Scale     float64 `json:"scale"`
			Transform string  `json:"transform"`
		} `json:"logical"`
	}
	if err := json.Unmarshal([]byte(js), &found); err != nil {
		return nil, err
	}
	var outs []Output
	for name, f := range found {
		o := Output{Name: name, Make: f.Make, Model: f.Model, Serial: "Unknown", Scale: 1, Transform: "normal"}
		if f.Serial != nil {
			o.Serial = *f.Serial
		}
		if f.Current != nil && *f.Current >= 0 && *f.Current < len(f.Modes) {
			m := f.Modes[*f.Current]
			o.CurrentMode = &m
		}
		if f.Logical != nil {
			o.Active, o.Rect, o.Scale = true, f.Logical.Rect, f.Logical.Scale
			o.Transform = transformName(f.Logical.Transform)
		}
		// the same mode can be listed with several aspect ratios; keep one
		seen := map[Mode]bool{}
		for _, m := range f.Modes {
			if !seen[m] {
				seen[m] = true
				o.Modes = append(o.Modes, m)
			}
		}
		modes := o.Modes
		sort.Slice(modes, func(a, b int) bool {
			if modes[a].Width != modes[b].Width {
				return modes[a].Width > modes[b].Width
			}
			if modes[a].Height != modes[b].Height {
				return modes[a].Height > modes[b].Height
			}
			return modes[a].Refresh > modes[b].Refresh
		})
		outs = append(outs, o)
	}
	sort.Slice(outs, func(a, b int) bool {
		if pa, pb := isPanel(outs[a].Name), isPanel(outs[b].Name); pa != pb {
			return pa
		}
		return outs[a].Name < outs[b].Name
	})
	return outs, nil
}

// transformName turns the word of niri's JSON ("Normal", "90", "Flipped90") into the one its
// commands and its configuration take.
func transformName(s string) string {
	s = strings.ToLower(s)
	if rest, ok := strings.CutPrefix(s, "flipped"); ok && rest != "" {
		return "flipped-" + rest
	}
	return s
}

// isPanel tells whether a connector is the built-in panel of a laptop (the same names as in niri).
func isPanel(connector string) bool {
	return strings.HasPrefix(connector, "eDP-") || strings.HasPrefix(connector, "LVDS") || strings.HasPrefix(connector, "DSI-")
}

func ListOutputs() ([]Output, error) {
	out, err := run("niri", "msg", "--json", "outputs")
	if err != nil {
		return nil, err
	}
	return ParseOutputs(out)
}

// niriOutput changes a screen until niri reads its configuration again; RememberDisplays writes
// what has to stay.
func niriOutput(name string, args ...string) error {
	_, err := run("niri", append([]string{"msg", "output", name}, args...)...)
	return err
}

func SetOutputEnabled(name string, on bool) error {
	if on {
		return niriOutput(name, "on")
	}
	return niriOutput(name, "off")
}

func SetOutputMode(name string, m Mode) error { return niriOutput(name, "mode", m.String()) }
func SetOutputScale(name string, s float64) error {
	return niriOutput(name, "scale", fmt.Sprintf("%g", s))
}
func SetOutputTransform(name, t string) error { return niriOutput(name, "transform", t) }
func SetOutputPos(name string, x, y int) error {
	// "--": a negative position would be read as an option
	return niriOutput(name, "position", "set", "--", fmt.Sprint(x), fmt.Sprint(y))
}

// Transforms in the order the rotate key cycles through them.
var Transforms = []string{"normal", "90", "180", "270"}

// ScalePresets in the order the scale key cycles through them.
var ScalePresets = []float64{1, 1.25, 1.5, 1.75, 2, 2.5, 3}

// NextScale returns the preset after cur (the first one when cur is not a preset).
func NextScale(cur float64) float64 {
	for i, s := range ScalePresets {
		if math.Abs(s-cur) < 0.001 {
			return ScalePresets[(i+1)%len(ScalePresets)]
		}
	}
	return ScalePresets[0]
}

func NextTransform(cur string) string {
	for i, t := range Transforms {
		if t == cur {
			return Transforms[(i+1)%len(Transforms)]
		}
	}
	return Transforms[0]
}

// Side is where a screen is placed relative to another one.
type Side string

const (
	RightOf Side = "right of"
	LeftOf  Side = "left of"
	Above   Side = "above"
	Below   Side = "below"
)

// Place returns the position that puts o next to ref on the given side, top-aligned (or
// left-aligned).
func Place(o, ref Output, side Side) (int, int) {
	ow, oh := o.LogicalSize()
	switch side {
	case RightOf:
		return ref.Rect.X + ref.Rect.Width, ref.Rect.Y
	case LeftOf:
		return ref.Rect.X - ow, ref.Rect.Y
	case Above:
		return ref.Rect.X, ref.Rect.Y - oh
	default:
		return ref.Rect.X, ref.Rect.Y + ref.Rect.Height
	}
}

// Pos is where a screen is on the desktop.
type Pos struct{ X, Y int }

// Positions is where every screen that is on stands now.
func Positions(outs []Output) map[string]Pos {
	pos := map[string]Pos{}
	for _, o := range outs {
		if o.Active {
			pos[o.Name] = Pos{o.Rect.X, o.Rect.Y}
		}
	}
	return pos
}

// Arrange is the desktop with the screen name moved to one side of the screen ref. What stands
// there moves on in that direction, and the gap name leaves closes (see settle).
func Arrange(outs []Output, name, ref string, side Side) map[string]Pos {
	rects := activeRects(outs)
	var o, r Output
	for _, x := range outs {
		if x.Name == name {
			o = x
		}
		if x.Name == ref {
			r = x
		}
	}
	x, y := Place(o, r, side)
	w, h := o.LogicalSize()
	rects[name] = Rect{x, y, w, h}
	push(rects, name, side)
	return settle(rects, name)
}

// Tidy is the desktop after the screen name was switched on or off: one that is on keeps its place
// and what stood there moves to its right; the others close up.
func Tidy(outs []Output, name string) map[string]Pos {
	rects := activeRects(outs)
	if _, on := rects[name]; !on {
		name = ""
		for _, n := range slices.Sorted(maps.Keys(rects)) {
			if name == "" || rects[n].X+rects[n].Y < rects[name].X+rects[name].Y {
				name = n
			}
		}
	} else {
		push(rects, name, RightOf)
	}
	return settle(rects, name)
}

func activeRects(outs []Output) map[string]Rect {
	rects := map[string]Rect{}
	for _, o := range outs {
		if o.Active {
			rects[o.Name] = o.Rect
		}
	}
	return rects
}

func overlaps(a, b Rect) bool {
	return a.X < b.X+b.Width && b.X < a.X+a.Width && a.Y < b.Y+b.Height && b.Y < a.Y+a.Height
}

// touches: the two share a piece of an edge, so the pointer can cross from one to the other. A
// shared corner is not enough.
func touches(a, b Rect) bool {
	side := a.X+a.Width == b.X || b.X+b.Width == a.X
	stack := a.Y+a.Height == b.Y || b.Y+b.Height == a.Y
	return side && a.Y < b.Y+b.Height && b.Y < a.Y+a.Height || stack && a.X < b.X+b.Width && b.X < a.X+a.Width
}

// push moves every screen that the screen from covers beyond it, towards side, and then the ones
// those cover, so a row moves along as a whole. Screens only move one way, so it ends.
func push(rects map[string]Rect, from string, side Side) {
	names := slices.Sorted(maps.Keys(rects))
	for queue := []string{from}; len(queue) > 0; queue = queue[1:] {
		m := rects[queue[0]]
		for _, n := range names {
			r := rects[n]
			if n == from || n == queue[0] || !overlaps(m, r) {
				continue
			}
			switch side {
			case RightOf:
				r.X = m.X + m.Width
			case LeftOf:
				r.X = m.X - r.Width
			case Above:
				r.Y = m.Y - r.Height
			default:
				r.Y = m.Y + m.Height
			}
			rects[n] = r
			queue = append(queue, n)
		}
	}
}

// settle keeps the screen anchor where it is and every screen that hangs on to it without covering
// another. The rest (cut off by a gap, or on top of one) moves, all by the same step so it keeps
// its shape, the shortest way that puts one of them against a free edge. The desktop starts at 0,0,
// and every screen gets a position, because niri places a screen that has none by itself.
func settle(rects map[string]Rect, anchor string) map[string]Pos {
	names := slices.Sorted(maps.Keys(rects))
	placed := map[string]bool{anchor: true}
	free := func(r Rect) bool {
		for n := range placed {
			if overlaps(r, rects[n]) {
				return false
			}
		}
		return true
	}
	hangsOn := func(r Rect) bool {
		for n := range placed {
			if touches(r, rects[n]) {
				return true
			}
		}
		return false
	}
	for len(placed) < len(names) {
		grown := false
		for _, n := range names {
			if !placed[n] && free(rects[n]) && hangsOn(rects[n]) {
				placed[n], grown = true, true
			}
		}
		if grown {
			continue
		}
		best, dx, dy := math.MaxInt, 0, 0
		for _, n := range names {
			if placed[n] {
				continue
			}
			r := rects[n]
			for _, p := range names {
				if !placed[p] {
					continue
				}
				q := rects[p]
				// keep the other coordinate if the two still share an edge there, else line them up
				x, y := r.X, r.Y
				if x >= q.X+q.Width || x+r.Width <= q.X {
					x = q.X
				}
				if y >= q.Y+q.Height || y+r.Height <= q.Y {
					y = q.Y
				}
				for _, c := range []Pos{{q.X + q.Width, y}, {q.X - r.Width, y}, {x, q.Y + q.Height}, {x, q.Y - r.Height}} {
					cost := abs(c.X-r.X) + abs(c.Y-r.Y)
					if cost < best && free(Rect{c.X, c.Y, r.Width, r.Height}) {
						best, dx, dy = cost, c.X-r.X, c.Y-r.Y
					}
				}
			}
		}
		for _, n := range names {
			if !placed[n] {
				r := rects[n]
				r.X, r.Y = r.X+dx, r.Y+dy
				rects[n] = r
			}
		}
	}
	minX, minY := math.MaxInt, math.MaxInt
	for _, r := range rects {
		minX, minY = min(minX, r.X), min(minY, r.Y)
	}
	pos := map[string]Pos{}
	for n, r := range rects {
		pos[n] = Pos{r.X - minX, r.Y - minY}
	}
	return pos
}

// Switch turns the screen name on or off and keeps the others together (see Tidy).
func Switch(name string, on bool) error {
	if err := SetOutputEnabled(name, on); err != nil {
		return err
	}
	outs, err := ListOutputs()
	if err != nil {
		return err
	}
	return SetPositions(Tidy(outs, name))
}

// Shift keeps the neighbours of the screen name against it when its size on the desktop changed:
// what was right of it or below it moves by the difference.
func Shift(before, after []Output, name string) map[string]Pos {
	pos := Positions(before)
	var was, is Rect
	for _, o := range before {
		if o.Name == name {
			was = o.Rect
		}
	}
	for _, o := range after {
		if o.Name == name {
			is = o.Rect
		}
	}
	for n, p := range pos {
		if n == name {
			continue
		}
		if p.X >= was.X+was.Width {
			p.X += is.Width - was.Width
		}
		if p.Y >= was.Y+was.Height {
			p.Y += is.Height - was.Height
		}
		pos[n] = p
	}
	return pos
}

// SetPositions moves the screens, in name order.
func SetPositions(pos map[string]Pos) error {
	for _, n := range slices.Sorted(maps.Keys(pos)) {
		if err := SetOutputPos(n, pos[n].X, pos[n].Y); err != nil {
			return err
		}
	}
	return nil
}

// Resize runs a change of the size of the screen name (resolution, scale, rotation) and moves its
// neighbours so they still touch it: the pointer cannot cross a gap.
func Resize(name string, change func() error) error {
	before, err := ListOutputs()
	if err != nil {
		return err
	}
	if err := change(); err != nil {
		return err
	}
	after, err := ListOutputs()
	if err != nil || len(Positions(before)) < 2 {
		return err
	}
	return SetPositions(Shift(before, after, name))
}

// SettingOf is what is remembered about an output as it is now.
func SettingOf(o Output) DisplaySetting {
	s := DisplaySetting{Label: o.Label(), Enabled: o.Active, Scale: o.Scale, Transform: o.Transform, X: o.Rect.X, Y: o.Rect.Y}
	if o.CurrentMode != nil {
		s.Mode = o.CurrentMode.String()
	}
	if s.Transform == "" {
		s.Transform = "normal"
	}
	return s
}

// kdlString quotes a text for niri's configuration.
func kdlString(s string) string {
	return `"` + strings.NewReplacer(`\`, `\\`, `"`, `\"`).Replace(oneLine(s)) + `"`
}

// oneLine drops what could end a line or a comment of the configuration.
func oneLine(s string) string {
	return strings.Map(func(r rune) rune {
		if unicode.IsControl(r) || r == '\u2028' || r == '\u2029' {
			return ' '
		}
		return r
	}, s)
}

// OutputConfig renders one remembered screen as the part of niri's configuration that restores it.
func OutputConfig(id string, s DisplaySetting) string {
	var b strings.Builder
	fmt.Fprintf(&b, "output %s {\n", kdlString(id))
	if !s.Enabled {
		b.WriteString("    off\n}\n")
		return b.String()
	}
	if s.Mode != "" {
		fmt.Fprintf(&b, "    mode %s\n", kdlString(s.Mode))
	}
	if s.Scale > 0 {
		fmt.Fprintf(&b, "    scale %g\n", s.Scale)
	}
	if s.Transform != "" {
		fmt.Fprintf(&b, "    transform %s\n", kdlString(s.Transform))
	}
	fmt.Fprintf(&b, "    position x=%d y=%d\n}\n", s.X, s.Y)
	return b.String()
}

// ConfigPath is the file that the niri configuration includes to apply the remembered screens
// whenever one appears.
var ConfigPath = func() string {
	base := os.Getenv("XDG_CONFIG_HOME")
	if base == "" {
		base = filepath.Join(os.Getenv("HOME"), ".config")
	}
	return filepath.Join(base, "niri", "outputs.kdl")
}

// RenderOutputsConfig is the whole file for the remembered screens.
func RenderOutputsConfig(displays map[string]DisplaySetting) string {
	ids := make([]string, 0, len(displays))
	for id := range displays {
		ids = append(ids, id)
	}
	sort.Strings(ids)
	var b strings.Builder
	b.WriteString("// Written by quarkos-control (Screens tab): every screen it has seen, applied by niri whenever that screen is connected.\n")
	b.WriteString("// Change screens in quarkos-control; edits made here are overwritten the next time something is changed there.\n")
	for _, id := range ids {
		s := displays[id]
		if s.Label != "" {
			b.WriteString("// " + oneLine(s.Label) + "\n")
		}
		b.WriteString(OutputConfig(id, s))
	}
	return b.String()
}

// LidStateFiles is where the kernel tells the state of the lid (a variable for the tests).
var LidStateFiles = "/proc/acpi/button/lid/*/state"

// lidClosed tells whether the lid of the laptop is closed; niri turns the panel off then, when
// another screen is on.
func lidClosed() bool {
	files, _ := filepath.Glob(LidStateFiles)
	for _, f := range files {
		if b, err := os.ReadFile(f); err == nil && strings.Contains(string(b), "closed") {
			return true
		}
	}
	return false
}

// RememberDisplays stores the current settings of the given outputs (merged with what is already
// remembered, so screens that are not connected now keep theirs) and rewrites
// the file niri includes.
func RememberDisplays(outs []Output) error {
	var all map[string]DisplaySetting
	closed := lidClosed()
	err := UpdateState(func(s *State) {
		for _, o := range outs {
			// off because the lid is closed is not a setting: the panel keeps what it had
			if strings.TrimSpace(o.ID()) == "" || (!o.Active && closed && isPanel(o.Name)) {
				continue
			}
			s.Displays[o.ID()] = SettingOf(o)
		}
		all = s.Displays
	})
	if err != nil {
		return err
	}
	return writeFileAtomic(ConfigPath(), []byte(RenderOutputsConfig(all)), 0o644)
}

// ForgetDisplay drops a remembered screen.
func ForgetDisplay(id string) error {
	var all map[string]DisplaySetting
	err := UpdateState(func(s *State) {
		delete(s.Displays, id)
		all = s.Displays
	})
	if err != nil {
		return err
	}
	return writeFileAtomic(ConfigPath(), []byte(RenderOutputsConfig(all)), 0o644)
}

// ScaleChoice is one entry of the scale list: the factor and what it leaves you as room on the
// desktop.
type ScaleChoice struct {
	Scale         float64
	Width, Height int // the size of the desktop at that scale, in logical pixels
}

// Percent is how the list names it ("150%").
func (c ScaleChoice) Percent() string { return fmt.Sprintf("%.0f%%", c.Scale*100) }

// ScaleChoices lists the scales for an output with the logical size each one gives. A rotated
// screen swaps width and height.
func ScaleChoices(o Output) []ScaleChoice {
	w, h := 0, 0
	if o.CurrentMode != nil {
		w, h = o.CurrentMode.Width, o.CurrentMode.Height
	}
	if strings.HasPrefix(o.Transform, "90") || strings.HasPrefix(o.Transform, "270") || strings.HasPrefix(o.Transform, "flipped-90") || strings.HasPrefix(o.Transform, "flipped-270") {
		w, h = h, w
	}
	var out []ScaleChoice
	for _, s := range ScalePresets {
		out = append(out, ScaleChoice{Scale: s, Width: int(math.Round(float64(w) / s)), Height: int(math.Round(float64(h) / s))})
	}
	return out
}

// Mirroring. niri cannot show one screen on another by itself; wl-mirror does: it copies an output
// into a full screen window on another output.

var outputNameRe = regexp.MustCompile(`^[A-Za-z0-9._-]+$`)

// MirrorAvailable tells whether wl-mirror is installed.
func MirrorAvailable() bool {
	_, err := exec.LookPath("wl-mirror")
	return err == nil
}

// ParseMirror reads `pgrep -a -x wl-mirror` ("63084 wl-mirror -F --fullscreen-output DP-1 LVDS-1"):
// src is shown on dst.
func ParseMirror(out string) (src, dst string, running bool) {
	for _, l := range strings.Split(out, "\n") {
		f := strings.Fields(l)
		if len(f) < 3 || f[1] != "wl-mirror" {
			continue
		}
		args := f[2:]
		for i, a := range args {
			if a == "--fullscreen-output" && i+1 < len(args) {
				dst = args[i+1]
			}
		}
		src = args[len(args)-1]
		return src, dst, true
	}
	return "", "", false
}

// MirrorState reports whether a mirror is running, and which output is shown on which.
func MirrorState() (src, dst string, running bool) {
	out, _ := run("pgrep", "-a", "-x", "wl-mirror")
	return ParseMirror(out)
}

// StartMirror shows output src on output dst, full screen, replacing a mirror that already runs.
func StartMirror(src, dst string) error {
	if !MirrorAvailable() {
		return errors.New("mirroring needs wl-mirror, which this image does not have yet")
	}
	if !outputNameRe.MatchString(src) || !outputNameRe.MatchString(dst) || src == dst {
		return errors.New("two different screens are needed to mirror")
	}
	_ = StopMirror()
	// started by niri, so it stays when quarkos-control closes
	_, err := run("niri", "msg", "action", "spawn", "--", "wl-mirror", "-F", "--fullscreen-output", dst, src)
	return err
}

// StopMirror ends the mirror (nothing happens when there is none).
func StopMirror() error {
	if _, _, ok := MirrorState(); !ok {
		return nil
	}
	_, err := run("pkill", "-x", "wl-mirror")
	return err
}

// MirrorSetting is a remembered mirror: the screen Src is shown on the screen Dst. Screens are
// named by ID (make, model, serial), not by connector, because the connector of a monitor can
// change from one plug to the next.
type MirrorSetting struct {
	Src string `json:"src"`
	Dst string `json:"dst"`
}

// RememberMirror stores the mirror that runs now (src is shown on dst, connector names) so that it
// comes back at the next session; with no mirror running it forgets the stored one.
func RememberMirror(outs []Output, src, dst string, running bool) error {
	var m *MirrorSetting
	if running {
		var sid, did string
		for _, o := range outs {
			if o.Name == src {
				sid = o.ID()
			}
			if o.Name == dst {
				did = o.ID()
			}
		}
		if strings.TrimSpace(sid) != "" && strings.TrimSpace(did) != "" {
			m = &MirrorSetting{Src: sid, Dst: did}
		}
	}
	return UpdateState(func(s *State) { s.Mirror = m })
}

// MirrorToRestore says which connectors to mirror when a session starts: the remembered pair, if
// both screens are on and nothing is mirrored yet.
func MirrorToRestore(outs []Output, st State) (src, dst string, ok bool) {
	if st.Mirror == nil {
		return "", "", false
	}
	if _, _, running := MirrorState(); running {
		return "", "", false
	}
	for _, o := range outs {
		if !o.Active {
			continue
		}
		switch o.ID() {
		case st.Mirror.Src:
			src = o.Name
		case st.Mirror.Dst:
			dst = o.Name
		}
	}
	return src, dst, src != "" && dst != "" && src != dst
}
