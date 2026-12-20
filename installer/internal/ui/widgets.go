package ui

import (
	"strings"

	"github.com/charmbracelet/bubbles/cursor"
	"github.com/charmbracelet/bubbles/textinput"
	tea "github.com/charmbracelet/bubbletea"
)

// picker is a list with a cursor and, optionally, a filter the person types into. It shows at most
// Rows entries and scrolls.
type picker struct {
	all    []Choice
	shown  []Choice
	cursor int
	top    int
	Rows   int
	filter string
	Filter bool // typing narrows the list (keymaps, time zones); otherwise letters are not taken
}

func newPicker(items []Choice, rows int, filterable bool) *picker {
	p := &picker{all: items, Rows: rows, Filter: filterable}
	p.apply()
	return p
}

func (p *picker) apply() {
	f := strings.ToLower(p.filter)
	p.shown = p.shown[:0:0]
	// entries whose name starts with what was typed come first, then those that contain it, then those
	// that only mention it in the description
	var contains, mention []Choice
	for _, c := range p.all {
		name := strings.ToLower(c.Label + " " + c.Value)
		switch {
		case f == "" || strings.HasPrefix(strings.ToLower(c.Label), f) || strings.HasPrefix(strings.ToLower(c.Value), f):
			p.shown = append(p.shown, c)
		case strings.Contains(name, f):
			contains = append(contains, c)
		case strings.Contains(strings.ToLower(c.Desc), f):
			mention = append(mention, c)
		}
	}
	p.shown = append(append(p.shown, contains...), mention...)
	if p.cursor >= len(p.shown) {
		p.cursor = len(p.shown) - 1
	}
	if p.cursor < 0 {
		p.cursor = 0
	}
	p.scroll()
}

func (p *picker) scroll() {
	if p.cursor < p.top {
		p.top = p.cursor
	}
	if p.cursor >= p.top+p.Rows {
		p.top = p.cursor - p.Rows + 1
	}
	if p.top < 0 {
		p.top = 0
	}
}

// selectValue moves the cursor to the entry with that value.
func (p *picker) selectValue(v string) {
	p.filter = ""
	p.apply()
	for i, c := range p.shown {
		if c.Value == v {
			p.cursor = i
			p.scroll()
			return
		}
	}
}

func (p *picker) current() (Choice, bool) {
	if p.cursor < 0 || p.cursor >= len(p.shown) {
		return Choice{}, false
	}
	return p.shown[p.cursor], true
}

// key handles the movement and filter keys; it reports whether the key was used.
func (p *picker) key(k tea.KeyMsg) bool {
	switch k.String() {
	case "up", "ctrl+p":
		if p.cursor > 0 {
			p.cursor--
		}
	case "down", "ctrl+n":
		if p.cursor < len(p.shown)-1 {
			p.cursor++
		}
	case "pgup":
		p.cursor -= p.Rows - 1
		if p.cursor < 0 {
			p.cursor = 0
		}
	case "pgdown":
		p.cursor += p.Rows - 1
		if p.cursor > len(p.shown)-1 {
			p.cursor = len(p.shown) - 1
		}
	case "home":
		p.cursor = 0
	case "end":
		p.cursor = len(p.shown) - 1
	case "backspace":
		if !p.Filter || p.filter == "" {
			return false
		}
		r := []rune(p.filter)
		p.filter = string(r[:len(r)-1])
		p.apply()
		return true
	default:
		if p.Filter && k.Type == tea.KeyRunes && !k.Alt {
			p.filter += string(k.Runes)
			p.cursor = 0
			p.top = 0
			p.apply()
			return true
		}
		return false
	}
	p.scroll()
	return true
}

func (p *picker) view(width int) string {
	var sb strings.Builder
	if p.Filter {
		sb.WriteString(styMuted.Render("filter: ") + p.filter + styAccent.Render("_") + "\n\n")
	}
	if len(p.shown) == 0 {
		sb.WriteString(styMuted.Render("  nothing matches") + "\n")
	}
	end := p.top + p.Rows
	if end > len(p.shown) {
		end = len(p.shown)
	}
	for i := p.top; i < end; i++ {
		c := p.shown[i]
		cur := "  "
		lab := c.Label
		if i == p.cursor {
			cur = styAccent.Render("> ")
			lab = styBold.Render(c.Label)
		}
		line := cur + lab
		if c.Desc != "" {
			room := width - 4 - len([]rune(c.Label))
			if room > 6 {
				line += "  " + styMuted.Render(clip(c.Desc, room-2))
			}
		}
		sb.WriteString(line + "\n")
	}
	if len(p.shown) > p.Rows {
		sb.WriteString(styMuted.Render("  " + itoa(p.top+1) + "-" + itoa(end) + " of " + itoa(len(p.shown))))
	}
	return strings.TrimRight(sb.String(), "\n")
}

// checklist is a list of entries that are ticked with the space bar. It shows at most Rows entries
// and scrolls, like picker.
type checklist struct {
	items  []Choice
	on     map[string]bool
	cursor int
	top    int
	Rows   int
}

func newChecklist(items []Choice, rows int, ticked []string) *checklist {
	c := &checklist{items: items, on: map[string]bool{}, Rows: rows}
	for _, v := range ticked {
		c.on[v] = true
	}
	return c
}

// values returns the values of the ticked entries, in the order of the list.
func (c *checklist) values() []string {
	var out []string
	for _, it := range c.items {
		if c.on[it.Value] {
			out = append(out, it.Value)
		}
	}
	return out
}

// key handles the movement keys and the space bar; it reports whether the key was used.
func (c *checklist) key(k tea.KeyMsg) bool {
	switch k.String() {
	case "up", "ctrl+p":
		if c.cursor > 0 {
			c.cursor--
		}
	case "down", "ctrl+n":
		if c.cursor < len(c.items)-1 {
			c.cursor++
		}
	case "home":
		c.cursor = 0
	case "end":
		c.cursor = len(c.items) - 1
	case " ":
		if c.cursor >= 0 && c.cursor < len(c.items) {
			v := c.items[c.cursor].Value
			c.on[v] = !c.on[v]
		}
	default:
		return false
	}
	if c.cursor < c.top {
		c.top = c.cursor
	}
	if c.cursor >= c.top+c.Rows {
		c.top = c.cursor - c.Rows + 1
	}
	return true
}

func (c *checklist) view(width int) string {
	var sb strings.Builder
	end := min(c.top+c.Rows, len(c.items))
	// the descriptions start in one column
	lw := 0
	for _, it := range c.items {
		lw = max(lw, len([]rune(it.Label)))
	}
	for i := c.top; i < end; i++ {
		it := c.items[i]
		cur, box, lab := "  ", styMuted.Render("[ ]"), it.Label
		if c.on[it.Value] {
			box = styGood.Render("[x]")
		}
		if i == c.cursor {
			cur, lab = styAccent.Render("> "), styBold.Render(it.Label)
		}
		line := cur + box + " " + lab
		if room := width - 8 - lw; it.Desc != "" && room > 6 {
			line += strings.Repeat(" ", lw-len([]rune(it.Label))) + "  " + styMuted.Render(clip(it.Desc, room-2))
		}
		sb.WriteString(line + "\n")
	}
	if len(c.items) > c.Rows {
		sb.WriteString(styMuted.Render("  " + itoa(c.top+1) + "-" + itoa(end) + " of " + itoa(len(c.items))))
	}
	return strings.TrimRight(sb.String(), "\n")
}

func itoa(n int) string {
	if n == 0 {
		return "0"
	}
	neg := n < 0
	if neg {
		n = -n
	}
	var b []byte
	for n > 0 {
		b = append([]byte{byte('0' + n%10)}, b...)
		n /= 10
	}
	if neg {
		b = append([]byte{'-'}, b...)
	}
	return string(b)
}

// field is one line of input with a label, an optional check that runs when the person leaves it,
// and an error line.
type field struct {
	label    string
	hint     string
	in       textinput.Model
	validate func(string) error
	err      string
	// feedback that follows what is typed (see trackMatch), shown when there is no error
	live     string
	liveKind int // 0 neutral, 1 good, 2 bad
}

func newField(label, hint string, secret bool, limit int) *field {
	t := textinput.New()
	t.Prompt = ""
	t.Cursor.SetMode(cursor.CursorStatic)
	t.CharLimit = limit
	t.Width = 44
	if secret {
		t.EchoMode = textinput.EchoPassword
		t.EchoCharacter = '*'
	}
	return &field{label: label, hint: hint, in: t}
}

func (f *field) value() string { return f.in.Value() }

func (f *field) set(v string) { f.in.SetValue(v); f.in.CursorEnd() }

func (f *field) focus() tea.Cmd { return f.in.Focus() }
func (f *field) blur()          { f.in.Blur() }

// trackMatch is the live feedback of a "again" field: it says at every key whether what is typed is
// the same as the first field, so the message never outlives the situation it describes. `what` is
// "passwords" or "passphrases".
func (f *field) trackMatch(first *field, what string) {
	v, o := f.value(), first.value()
	switch {
	case v == "":
		f.live, f.liveKind = "", 0
	case v == o:
		f.live, f.liveKind, f.err = "the two "+what+" are the same", 1, ""
	case strings.HasPrefix(o, v):
		f.live, f.liveKind, f.err = "the same so far, keep typing", 0, ""
	default:
		f.live, f.liveKind, f.err = "the two "+what+" are not the same", 2, ""
	}
}

// check runs the validator and keeps its message; it returns true when the value is acceptable.
func (f *field) check() bool {
	f.err = ""
	if f.validate != nil {
		if err := f.validate(f.in.Value()); err != nil {
			f.err = err.Error()
			return false
		}
	}
	return true
}

func (f *field) view(focused bool) string {
	var sb strings.Builder
	l := f.label
	if focused {
		l = styAccent.Render(l)
	} else {
		l = styMuted.Render(l)
	}
	sb.WriteString(l + "\n")
	box := styAccent.Render("> ") + f.in.View()
	if !focused {
		box = "  " + f.in.Value()
		if f.in.EchoMode == textinput.EchoPassword {
			box = "  " + strings.Repeat("*", len([]rune(f.in.Value())))
		}
	}
	sb.WriteString(box + "\n")
	switch {
	case f.err != "":
		sb.WriteString("  " + styBad.Render(f.err) + "\n")
	case f.live != "":
		st := styMuted
		switch f.liveKind {
		case 1:
			st = styGood
		case 2:
			st = styBad
		}
		sb.WriteString("  " + st.Render(f.live) + "\n")
	case f.hint != "":
		sb.WriteString("  " + styMuted.Render(f.hint) + "\n")
	default:
		sb.WriteString("\n")
	}
	return sb.String()
}

// form is a column of fields moved through with Enter, Down and Up; done is reached with Enter on
// the last one.
type form struct {
	fields []*field
	cur    int
}

func (f *form) focusCur() tea.Cmd {
	for i, x := range f.fields {
		if i != f.cur {
			x.blur()
		}
	}
	return f.fields[f.cur].focus()
}

// update returns done when Enter was pressed on the last field and every field passes its check.
func (f *form) update(msg tea.Msg) (done bool, cmd tea.Cmd) {
	if k, ok := msg.(tea.KeyMsg); ok {
		switch k.String() {
		case "enter", "down", "tab":
			if k.String() == "enter" || k.String() == "down" || k.String() == "tab" {
				if !f.fields[f.cur].check() {
					return false, nil
				}
				if f.cur == len(f.fields)-1 {
					if k.String() != "enter" {
						return false, nil
					}
					for _, x := range f.fields {
						if !x.check() {
							return false, nil
						}
					}
					return true, nil
				}
				f.cur++
				return false, f.focusCur()
			}
		case "up", "shift+tab":
			if f.cur > 0 {
				f.cur--
				return false, f.focusCur()
			}
			return false, nil
		}
	}
	var c tea.Cmd
	x := f.fields[f.cur]
	before := x.in.Value()
	x.in, c = x.in.Update(msg)
	if x.in.Value() != before {
		// an error belongs to the text it was about; once the text changes it is not true any more
		x.err = ""
	}
	return false, c
}

func (f *form) view() string {
	var sb strings.Builder
	for i, x := range f.fields {
		sb.WriteString(x.view(i == f.cur) + "\n")
	}
	return strings.TrimRight(sb.String(), "\n")
}
