package ui

import (
	"math"
	"strings"

	"quarkos/control/internal/backend"
)

// arrangement draws the active screens as boxes in their real proportions and positions, w cells
// wide and at most h high, as a list of lines. A terminal cell is about twice as high as wide,
// which the drawing allows for. The selected screen is drawn in the accent colour.
func arrangement(outs []backend.Output, selected string, w, h int) []string {
	type box struct {
		name       string
		sel        bool
		x, y, w, h int
	}
	var act []backend.Output
	minX, minY, maxX, maxY := math.MaxInt, math.MaxInt, math.MinInt, math.MinInt
	for _, o := range outs {
		if !o.Active {
			continue
		}
		lw, lh := o.LogicalSize()
		if lw <= 0 || lh <= 0 {
			continue
		}
		act = append(act, o)
		minX, minY = min(minX, o.Rect.X), min(minY, o.Rect.Y)
		maxX, maxY = max(maxX, o.Rect.X+lw), max(maxY, o.Rect.Y+lh)
	}
	if len(act) == 0 || w < 12 || h < 3 {
		return []string{styMuted.Render("no screen is switched on")}
	}
	bw, bh := float64(maxX-minX), float64(maxY-minY)
	sx := float64(w-1) / bw
	if sx*bh*0.5 > float64(h-1) {
		sx = float64(h-1) / (bh * 0.5)
	}
	var boxes []box
	gw, gh := 0, 0
	for _, o := range act {
		lw, lh := o.LogicalSize()
		b := box{name: o.Name, sel: o.Name == selected,
			x: int(math.Round(float64(o.Rect.X-minX) * sx)), y: int(math.Round(float64(o.Rect.Y-minY) * sx * 0.5)),
			w: max(int(math.Round(float64(lw)*sx)), len(o.Name)+4), h: max(int(math.Round(float64(lh)*sx*0.5)), 3)}
		boxes = append(boxes, b)
		gw, gh = max(gw, b.x+b.w), max(gh, b.y+b.h)
	}
	gw, gh = min(gw, w), min(gh, h)
	type cell struct {
		r   rune
		sel bool
	}
	grid := make([][]cell, gh)
	for i := range grid {
		grid[i] = make([]cell, gw)
		for j := range grid[i] {
			grid[i][j] = cell{r: ' '}
		}
	}
	put := func(x, y int, r rune, sel bool) {
		if y >= 0 && y < gh && x >= 0 && x < gw {
			grid[y][x] = cell{r, sel}
		}
	}
	for _, b := range boxes {
		for x := b.x; x < b.x+b.w; x++ {
			put(x, b.y, '─', b.sel)
			put(x, b.y+b.h-1, '─', b.sel)
		}
		for y := b.y; y < b.y+b.h; y++ {
			put(b.x, y, '│', b.sel)
			put(b.x+b.w-1, y, '│', b.sel)
		}
		put(b.x, b.y, '┌', b.sel)
		put(b.x+b.w-1, b.y, '┐', b.sel)
		put(b.x, b.y+b.h-1, '└', b.sel)
		put(b.x+b.w-1, b.y+b.h-1, '┘', b.sel)
		for i, r := range []rune(b.name) {
			put(b.x+2+i, b.y+1, r, b.sel)
		}
	}
	var out []string
	for _, row := range grid {
		var sb strings.Builder
		for _, c := range row {
			s := string(c.r)
			if c.sel {
				s = styAccent.Render(s)
			} else if c.r != ' ' {
				s = styMuted.Render(s)
			}
			sb.WriteString(s)
		}
		out = append(out, sb.String())
	}
	return out
}
