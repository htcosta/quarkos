package backend

import (
	"bufio"
	"context"
	"encoding/json"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"time"
)

// The SELinux section: every time SELinux refused something, grouped, in words. It reads the
// journal (the kernel's audit messages arrive there) and never changes anything: switching to
// permissive mode or adding an allow rule is not offered here, because a change to the policy is a
// change to the image.

// Denial is a group of identical refusals.
type Denial struct {
	Key     string    `json:"key"`
	Src     string    `json:"src"`   // the type of the program (brave_t)
	Perms   string    `json:"perms"` // read, or "read write"
	Class   string    `json:"class"` // file, alg_socket ...
	Tgt     string    `json:"tgt"`   // the type of what it tried to touch
	Comm    string    `json:"comm"`
	Name    string    `json:"name"` // the file name, when the message has one
	Count   int       `json:"count"`
	Last    time.Time `json:"last"`
	Enforce bool      `json:"enforce"` // it was really blocked (permissive=0)
	Raw     string    `json:"raw"`
}

var (
	avcPerms = regexp.MustCompile(`denied\s+\{\s*([^}]*?)\s*\}`)
	avcField = regexp.MustCompile(`(\w+)=("[^"]*"|\S+)`)
)

func contextType(c string) string {
	f := strings.Split(c, ":")
	if len(f) >= 3 {
		return f[2]
	}
	return c
}

// ParseAVC reads one audit message.
func ParseAVC(msg string) (Denial, bool) {
	if !strings.Contains(msg, "avc:") || !strings.Contains(msg, "denied") {
		return Denial{}, false
	}
	pm := avcPerms.FindStringSubmatch(msg)
	if pm == nil {
		return Denial{}, false
	}
	d := Denial{Perms: strings.Join(strings.Fields(pm[1]), " "), Raw: strings.TrimSpace(msg), Enforce: true}
	for _, f := range avcField.FindAllStringSubmatch(msg, -1) {
		v := strings.Trim(f[2], `"`)
		switch f[1] {
		case "comm":
			d.Comm = v
		case "name":
			d.Name = v
		case "path":
			if d.Name == "" {
				d.Name = v
			}
		case "scontext":
			d.Src = contextType(v)
		case "tcontext":
			d.Tgt = contextType(v)
		case "tclass":
			d.Class = v
		case "permissive":
			d.Enforce = v != "1"
		}
	}
	if d.Src == "" || d.Class == "" {
		return Denial{}, false
	}
	d.Key = d.Src + "|" + d.Perms + "|" + d.Class + "|" + d.Tgt
	d.Count = 1
	return d, true
}

// GroupDenials merges refusals with the same program type, permission, class and target type,
// newest group first.
func GroupDenials(ds []Denial) []Denial {
	by := map[string]*Denial{}
	for _, d := range ds {
		if g, ok := by[d.Key]; ok {
			g.Count++
			if d.Last.After(g.Last) {
				g.Last, g.Raw, g.Comm, g.Name = d.Last, d.Raw, d.Comm, d.Name
			}
			continue
		}
		c := d
		by[d.Key] = &c
	}
	var out []Denial
	for _, g := range by {
		out = append(out, *g)
	}
	sort.Slice(out, func(i, j int) bool {
		if !out[i].Last.Equal(out[j].Last) {
			return out[i].Last.After(out[j].Last)
		}
		return out[i].Key < out[j].Key
	})
	return out
}

type journalEntry struct {
	Message json.RawMessage `json:"MESSAGE"`
	Time    string          `json:"__REALTIME_TIMESTAMP"`
}

// messageText turns a journal MESSAGE (a string, or an array of bytes when it is not UTF-8) into
// text.
func messageText(raw json.RawMessage) string {
	var s string
	if json.Unmarshal(raw, &s) == nil {
		return Clean(s)
	}
	var bs []byte
	var ints []int
	if json.Unmarshal(raw, &ints) == nil {
		for _, i := range ints {
			bs = append(bs, byte(i))
		}
		return Clean(string(bs))
	}
	return ""
}

// parseDenialLine reads one `journalctl -o json` line that holds an AVC message.
func parseDenialLine(line []byte) (Denial, bool) {
	var e journalEntry
	if json.Unmarshal(line, &e) != nil {
		return Denial{}, false
	}
	d, ok := ParseAVC(messageText(e.Message))
	if !ok {
		return Denial{}, false
	}
	if us, err := strconv.ParseInt(e.Time, 10, 64); err == nil {
		d.Last = time.UnixMicro(us)
	}
	return d, true
}

// ParseDenialJournal reads a whole answer of `journalctl -o json` lines that contain AVC messages.
func ParseDenialJournal(out string) []Denial {
	var ds []Denial
	sc := bufio.NewScanner(strings.NewReader(out))
	sc.Buffer(make([]byte, 1<<20), 1<<20)
	for sc.Scan() {
		if d, ok := parseDenialLine(sc.Bytes()); ok {
			ds = append(ds, d)
		}
	}
	return ds
}

// ReadDenials asks the journal; since is a journalctl time ("-24h", "-7d") or "boot" for this boot.
// The answer is read line by line.
func ReadDenials(since string) ([]Denial, error) {
	args := []string{"-o", "json", "--no-pager", "-q", "-g", "avc: +denied", "--output-fields=MESSAGE"}
	if since == "boot" {
		args = append(args, "-b")
	} else {
		args = append(args, "--since", since)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 60*time.Second)
	defer cancel()
	var ds []Denial
	err := RunLines(ctx, "journalctl", args, func(line []byte) {
		if d, ok := parseDenialLine(line); ok {
			ds = append(ds, d)
		}
	})
	// journalctl -g exits with status 1 when nothing matched: that is an empty answer, not a failure
	if err != nil && len(ds) == 0 && err.Error() != "exit status 1" {
		return nil, err
	}
	return GroupDenials(ds), nil
}

// Expected is true for refusals that quarkos' own policy causes on purpose, with the reason.
func (d Denial) Expected() (string, bool) {
	if d.Class == "user_namespace" {
		return "quarkos refuses user namespaces to your own programs on purpose (the audit tests it too). Brave and the container runtime are allowed. A program that needs one (a sandbox such as bwrap) fails with it.", true
	}
	if d.Class == "alg_socket" {
		return "quarkos blocks AF_ALG (the kernel's crypto sockets) for almost every program on purpose; the program carries on without it.", true
	}
	return "", false
}

// Explain says what happened in a few plain sentences.
func (d Denial) Explain() []string {
	who := d.Comm
	if who == "" {
		who = "A program"
	}
	verb := strings.ReplaceAll(d.Perms, " ", " and ")
	what := "a " + d.Class
	if d.Name != "" {
		what = "the " + d.Class + " " + d.Name
	}
	lines := []string{who + ", running confined as " + d.Src + ", tried to " + verb + " " + what + " (labelled " + d.Tgt + ")."}
	if d.Enforce {
		lines = append(lines, "SELinux said no, so it did not happen.")
	} else {
		lines = append(lines, "SELinux was in permissive mode: it logged this and let it happen.")
	}
	if why, ok := d.Expected(); ok {
		lines = append(lines, why)
	} else if d.Src == "brave_t" && d.Tgt == "user_home_t" {
		lines = append(lines, "Brave's confinement does not include that part of your home folder. If you opened the file on purpose, put it in Downloads first.")
	}
	return lines
}
