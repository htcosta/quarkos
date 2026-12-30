package backend

import (
	"maps"
	"slices"
	"testing"
)

// the screens of after, at their new positions, with the sizes of before
func moved(before []Output, pos map[string]Pos) []Output {
	out := slices.Clone(before)
	for i := range out {
		if p, ok := pos[out[i].Name]; ok {
			out[i].Rect.X, out[i].Rect.Y = p.X, p.Y
		}
	}
	return out
}

// wantDesktop fails when two screens that are on overlap, one cannot be reached from the others, or
// a position is negative.
func wantDesktop(t *testing.T, what string, outs []Output) {
	t.Helper()
	rects := activeRects(outs)
	names := slices.Sorted(maps.Keys(rects))
	for i, a := range names {
		if rects[a].X < 0 || rects[a].Y < 0 {
			t.Errorf("%s: %s is at %+v", what, a, rects[a])
		}
		for _, b := range names[i+1:] {
			if overlaps(rects[a], rects[b]) {
				t.Errorf("%s: %s %+v covers %s %+v", what, a, rects[a], b, rects[b])
			}
		}
	}
	reached := map[string]bool{names[0]: true}
	for range names {
		for _, a := range names {
			for _, b := range names {
				if reached[a] && touches(rects[a], rects[b]) {
					reached[b] = true
				}
			}
		}
	}
	if len(reached) != len(names) {
		t.Errorf("%s: cut off, only %v hang together: %v", what, slices.Sorted(maps.Keys(reached)), rects)
	}
}

func screen(name string, x, y, w, h int) Output {
	return Output{Name: name, Active: true, Rect: Rect{x, y, w, h}}
}

// Every screen on every side of every other one, from rows and from the arrangements that gives,
// with three and four screens of different sizes.
func TestArrangeNeverCoversNorCutsOff(t *testing.T) {
	sides := []Side{RightOf, LeftOf, Above, Below}
	three := []Output{screen("eDP-1", 0, 0, 1920, 1200), screen("DP-1", 1920, 0, 2560, 1440), screen("DP-2", 4480, 0, 1920, 1080)}
	four := append(slices.Clone(three), screen("HDMI-1", 6400, 0, 1080, 1920))
	for _, start := range [][]Output{three, four} {
		seen := map[string]bool{}
		todo := [][]Output{start}
		// the arrangements one and two moves away from the row
		for depth := range 3 {
			var next [][]Output
			for _, outs := range todo {
				for _, o := range outs {
					for _, ref := range outs {
						for _, side := range sides {
							if o.Name == ref.Name {
								continue
							}
							what := o.Name + " " + string(side) + " " + ref.Name
							after := moved(outs, Arrange(outs, o.Name, ref.Name, side))
							wantDesktop(t, what, after)
							// the screen is where it was asked for
							a := activeRects(after)
							x, y := Place(after[slices.IndexFunc(after, func(x Output) bool { return x.Name == o.Name })],
								after[slices.IndexFunc(after, func(x Output) bool { return x.Name == ref.Name })], side)
							if a[o.Name].X != x || a[o.Name].Y != y {
								t.Errorf("%s: at %+v, not %d,%d next to %+v", what, a[o.Name], x, y, a[ref.Name])
							}
							if t.Failed() {
								t.Fatalf("from %v", activeRects(outs))
							}
							key := ""
							for _, s := range after {
								key += s.Name + string(rune(s.Rect.X)) + string(rune(s.Rect.Y))
							}
							if depth < 1 && !seen[key] {
								seen[key] = true
								next = append(next, after)
							}
						}
					}
				}
			}
			todo = next
		}
	}
}

// a screen put where another one stands moves that one, and those behind it, along
func TestArrangePushesTheRowAlong(t *testing.T) {
	outs := []Output{screen("A", 0, 0, 1920, 1080), screen("B", 1920, 0, 2560, 1440), screen("C", 4480, 0, 1920, 1080), screen("D", 6400, 0, 1280, 1024)}
	want := map[string]Pos{"A": {0, 0}, "D": {1920, 0}, "B": {3200, 0}, "C": {5760, 0}}
	if got := Arrange(outs, "D", "A", RightOf); !maps.Equal(got, want) {
		t.Errorf("D right of A: %v", got)
	}
}

// taking a screen out of the middle closes the row up
func TestArrangeClosesTheGap(t *testing.T) {
	outs := []Output{screen("A", 0, 0, 1920, 1080), screen("B", 1920, 0, 2560, 1440), screen("C", 4480, 0, 1920, 1080)}
	want := map[string]Pos{"A": {0, 0}, "C": {1920, 0}, "B": {1920, 1080}}
	if got := Arrange(outs, "B", "C", Below); !maps.Equal(got, want) {
		t.Errorf("B below C: %v", got)
	}
}

func TestTidyAfterAScreenGoesOffAndOn(t *testing.T) {
	outs := []Output{screen("A", 0, 0, 1920, 1080), screen("B", 1920, 0, 2560, 1440), screen("C", 4480, 0, 1920, 1080)}
	off := slices.Clone(outs)
	off[1] = Output{Name: "B"}
	want := map[string]Pos{"A": {0, 0}, "C": {1920, 0}}
	got := Tidy(off, "B")
	if !maps.Equal(got, want) {
		t.Errorf("B off: %v", got)
	}
	// sway puts B back where it was, on top of C
	on := moved(outs, got)
	on[1] = outs[1]
	want = map[string]Pos{"A": {0, 0}, "B": {1920, 0}, "C": {4480, 0}}
	if got := Tidy(on, "B"); !maps.Equal(got, want) {
		t.Errorf("B on again: %v", got)
	}
	wantDesktop(t, "B on again", moved(on, Tidy(on, "B")))
}
