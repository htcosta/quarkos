package ui

import (
	"strings"

	tea "github.com/charmbracelet/bubbletea"
)

// actionItem is one line of an actions list: the key it stands for (the key the page already has
// for that action), what it does, and whether it destroys something.
type actionItem struct {
	key    string // "enter", "d", "+" ...
	label  string
	danger bool
}

// actionMenu is the list that m opens on a row: every action of the row with its letter, so the
// letters are learned by seeing them and still work without the list. Choosing a line presses that
// key on the page, which keeps one implementation for each action.
type actionMenu struct {
	title string
	items []actionItem
	pos   int
}

func newActionMenu(title string, items ...actionItem) *actionMenu {
	return &actionMenu{title: title, items: items}
}

// press turns a key name into the message the page would have got.
func press(k string) tea.KeyMsg {
	switch k {
	case "enter":
		return tea.KeyMsg{Type: tea.KeyEnter}
	case "space":
		return tea.KeyMsg{Type: tea.KeySpace, Runes: []rune{' '}}
	}
	return tea.KeyMsg{Type: tea.KeyRunes, Runes: []rune(k)}
}

// handle moves in the list. done is true when the list closes; run is the key to press on the page
// (empty when the list was only closed).
func (m *actionMenu) handle(k string) (done bool, run string) {
	switch {
	case k == "esc" || (k == "m" && !m.has("m")):
		return true, ""
	case isUp(k):
		m.pos = max(m.pos-1, 0)
	case isDown(k):
		m.pos = min(m.pos+1, len(m.items)-1)
	case k == "enter":
		if m.pos < len(m.items) {
			return true, m.items[m.pos].key
		}
	default:
		for _, it := range m.items { // the letter itself works as in the page
			if it.key == k {
				return true, it.key
			}
		}
	}
	return false, ""
}

func (m *actionMenu) has(key string) bool {
	for _, it := range m.items {
		if it.key == key {
			return true
		}
	}
	return false
}

// actioner is a page that has a list of actions for what is selected. The program opens it with m
// (or the key the page names with ActionsKey, when the page needs m itself), draws it over the
// page, and presses the chosen key on the page: the list is only a way to see and reach the keys
// the page already has.
type actioner interface {
	Actions() *actionMenu
}

func actionKey(t tab) string {
	if k, ok := t.(interface{ ActionsKey() string }); ok {
		return k.ActionsKey()
	}
	return "m"
}

// view draws the list as a small panel; the caller places it over the page.
func (m *actionMenu) view(w int) (string, int, int) {
	kw := 0
	for _, it := range m.items {
		kw = max(kw, len([]rune(it.key)))
	}
	var rows []string
	lw := 0
	for i, it := range m.items {
		k := styAccent.Render(pad(it.key, kw))
		label := it.label
		if it.danger {
			label = styBad.Render(label)
		}
		line := " " + k + "  " + label
		if i == m.pos {
			line = styAccent.Bold(true).Render("▌") + k + "  " + styBold.Render(it.label)
			if it.danger {
				line = styAccent.Bold(true).Render("▌") + k + "  " + styBad.Bold(true).Render(it.label)
			}
		}
		lw = max(lw, kw+3+len([]rune(it.label)))
		rows = append(rows, line)
	}
	bw := min(max(lw+6, 30), w-4)
	rows = append(rows, "", styMuted.Render("enter run   esc close"))
	bh := len(rows) + 2
	return panel(strings.TrimSpace(m.title), "", strings.Join(rows, "\n"), bw, bh, true), bw, bh
}

// The lists of actions of the pages. Each lists the keys the page already has, for what is selected
// now, in the order of how often they are used; a line in red deletes or is hard to undo (the page
// asks again before it does it).

func (t *fwTab) Actions() *actionMenu {
	items := []actionItem{{"a", "Add a rule…", false}}
	title := "Firewall"
	if r, ok := t.userRule(); ok && !t.form.open {
		title = r.Name
		pause := "Pause the rule"
		if r.Paused {
			pause = "Resume the rule"
		}
		items = []actionItem{{"e", "Edit…", false}, {"space", pause, false}, {"d", "Remove the rule…", true}, {"a", "Add a rule…", false}}
	}
	items = append(items, actionItem{"r", "Refresh", false})
	return newActionMenu(title, items...)
}

func (t *bkTab) Actions() *actionMenu {
	j, ok := t.selected()
	if !ok || t.isNew {
		return newActionMenu("Backup", actionItem{"n", "New job…", false})
	}
	if t.focus == bpSnaps {
		if t.sc.pos >= len(t.snaps) {
			return newActionMenu("Snapshots", actionItem{"S", "Refresh the list", false})
		}
		id := t.snaps[t.sc.pos].ID
		return newActionMenu("Snapshot "+id, actionItem{"enter", "Browse the files", false}, actionItem{"R", "Restore into ~/Restored/" + id, false},
			actionItem{"d", "Delete the snapshot…", true})
	}
	pause := "Pause the schedule"
	if !t.sched[j.ID].Enabled {
		pause = "Resume the schedule"
	}
	items := []actionItem{{"R", "Back up now", false}, {"e", "Edit…", false}, {"space", pause, false}, {"c", "Check the backup", false}}
	if t.legacy[j.ID] {
		items = append(items, actionItem{"m", "Move the keys into the encrypted store", false})
	}
	items = append(items, actionItem{"p", "Prune old snapshots…", true}, actionItem{"S", "Refresh the list of snapshots", false},
		actionItem{"n", "New job…", false}, actionItem{"d", "Remove the job…", true})
	return newActionMenu(j.Name, items...)
}

func (t *trashTab) Actions() *actionMenu {
	s := t.side()
	owner := "Your trash"
	switch2 := "Show root's trash"
	if t.onRoot {
		owner, switch2 = "Root's trash", "Show your trash"
	}
	var items []actionItem
	if n := len(s.t.Items); n > 0 && s.cur.pos < n {
		items = append(items, actionItem{"r", "Restore to where it was", false}, actionItem{"x", "Delete for good…", true}, actionItem{"e", "Empty this trash…", true})
	}
	items = append(items, actionItem{"a", switch2, false})
	if t.onRoot && !t.root.loaded {
		items = append(items, actionItem{"u", "Unlock root's trash (asks for your password)", false})
	}
	return newActionMenu(owner, items...)
}

func (t *secTab) Actions() *actionMenu {
	return newActionMenu("Security", actionItem{"c", "Run the audit", false}, actionItem{"s", "Run the scans (grype, betterleaks)", false},
		actionItem{"a", "Accept the changes in /etc…", false}, actionItem{"r", "Refresh", false})
}

func (t *trTab) Actions() *actionMenu {
	pause := "Pause the list"
	if t.paused {
		pause = "Resume the list"
	}
	items := []actionItem{{"1", "Show the connections", false}, {"2", "Show them by application", false}, {"3", "Show what is listening", false}, {"4", "Show the DNS questions", false},
		{"/", "Filter…", false}, {"c", "Clear the filter", false}, {"S", "Change the sort", false}, {"space", pause, false}}
	coll := "Start the collector…"
	if t.collector.Active {
		coll = "Stop the collector…"
	}
	boot := "Start the collector at every boot…"
	if t.collector.Enabled {
		boot = "Do not start the collector at boot…"
	}
	items = append(items, actionItem{"s", coll, false}, actionItem{"E", boot, false}, actionItem{"r", "Refresh", false})
	return newActionMenu("Traffic", items...)
}

func (t *updTab) Actions() *actionMenu {
	if t.focus == 0 {
		return newActionMenu("The quarkos image", actionItem{"c", "Check now", false}, actionItem{"u", "Download the newer image and stage it…", false},
			actionItem{"R", "Restart now…", true}, actionItem{"B", "Roll back to the previous image…", true})
	}
	return newActionMenu("The mise tools", actionItem{"i", "Install what the lock holds", false}, actionItem{"l", "Move the lock to the newest allowed versions", false},
		actionItem{"r", "Refresh", false})
}

func (t *hwTab) Actions() *actionMenu {
	switch t.focus {
	case hpFirmware:
		return newActionMenu("Firmware", actionItem{"u", "Install the firmware updates…", false}, actionItem{"c", "Refresh the vendors' list…", false}, actionItem{"r", "Refresh", false})
	case hpUSB:
		if t.uc.pos >= len(t.usb) {
			return newActionMenu("USB devices", actionItem{"r", "Refresh", false})
		}
		return newActionMenu(t.usb[t.uc.pos].Name, actionItem{"a", "Allow always…", false}, actionItem{"o", "Allow once…", false}, actionItem{"r", "Refresh", false})
	}
	return newActionMenu("Hardware", actionItem{"r", "Refresh", false})
}

// ActionsKey: the Displays page uses m for the resolution, so its list opens with Enter (which only
// repeated e).
func (t *screensTab) ActionsKey() string { return "enter" }

func (t *screensTab) Actions() *actionMenu {
	r, ok := t.selected()
	if !ok {
		return nil
	}
	if !r.connected {
		return newActionMenu(r.setting.Label, actionItem{"f", "Forget its saved settings…", true})
	}
	o := r.out
	onoff := "Turn off"
	if !o.Active {
		onoff = "Turn on"
	}
	items := []actionItem{{"e", onoff, false}}
	if o.Active {
		items = append(items, actionItem{"m", "Resolution…", false}, actionItem{"s", "Scale…", false}, actionItem{"l", "Position: left, right, above, below, mirror…", false},
			actionItem{"t", "Rotate", false}, actionItem{"+", "Brighter", false}, actionItem{"-", "Dimmer", false})
	}
	items = append(items, actionItem{"r", "Refresh", false})
	return newActionMenu(o.Label(), items...)
}
