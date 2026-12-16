package backend

import "testing"

func TestParseMirror(t *testing.T) {
	src, dst, ok := ParseMirror("63084 wl-mirror -F --fullscreen-output DP-1 LVDS-1\n")
	if !ok || src != "LVDS-1" || dst != "DP-1" {
		t.Fatalf("%q %q %v", src, dst, ok)
	}
	if _, _, ok := ParseMirror(""); ok {
		t.Fatal("no process, no mirror")
	}
	if _, _, ok := ParseMirror("12 wl-mirror-helper x"); ok {
		t.Fatal("another program is not a mirror")
	}
}

func TestScaleChoices(t *testing.T) {
	o := Output{Name: "DP-1", Scale: 1, Transform: "normal", CurrentMode: &Mode{Width: 3840, Height: 2160, Refresh: 30000}}
	var got ScaleChoice
	for _, c := range ScaleChoices(o) {
		if c.Scale == 1.5 {
			got = c
		}
	}
	if got.Width != 2560 || got.Height != 1440 || got.Percent() != "150%" {
		t.Fatalf("%+v %s", got, got.Percent())
	}
	o.Transform = "90"
	for _, c := range ScaleChoices(o) {
		if c.Scale == 2 && (c.Width != 1080 || c.Height != 1920) {
			t.Fatalf("rotated: %+v", c)
		}
	}
}

func TestMirrorIsRememberedByScreenIDAndRestoredWhenBothAreOn(t *testing.T) {
	outs := []Output{
		{Name: "LVDS-1", Make: "LG Display", Model: "0x02D3", Serial: "Unknown", Active: true},
		{Name: "DP-1", Make: "Samsung Electric Company", Model: "U32R59x", Serial: "H4ZN", Active: true},
	}
	old := StatePath
	dir := t.TempDir()
	StatePath = func() string { return dir + "/state.json" }
	defer func() { StatePath = old }()
	if err := RememberMirror(outs, "LVDS-1", "DP-1", true); err != nil {
		t.Fatal(err)
	}
	st := LoadState()
	if st.Mirror == nil || st.Mirror.Src != outs[0].ID() || st.Mirror.Dst != outs[1].ID() {
		t.Fatalf("%+v", st.Mirror)
	}
	// the connector of the monitor changed (DP-2 today): the ID still finds it
	outs[1].Name = "DP-2"
	src, dst, ok := MirrorToRestore(outs, st)
	if !ok || src != "LVDS-1" || dst != "DP-2" {
		t.Fatalf("%q %q %v", src, dst, ok)
	}
	// the monitor is not plugged in: nothing to restore
	if _, _, ok := MirrorToRestore(outs[:1], st); ok {
		t.Fatal("one screen cannot mirror")
	}
	// a kept layout with no mirror forgets the stored one
	if err := RememberMirror(outs, "", "", false); err != nil {
		t.Fatal(err)
	}
	if LoadState().Mirror != nil {
		t.Fatal("the mirror was not forgotten")
	}
}
