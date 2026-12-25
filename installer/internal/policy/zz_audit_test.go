package policy

import "testing"

// G15: a user name equal to a Fedora group name is refused, so the install does not fail after the
// disk is erased (useradd --user-group would collide with the existing group).
func TestUsernameRejectsGroupNames(t *testing.T) {
	for _, n := range []string{"video", "audio", "input", "render", "users", "disk", "kvm", "tape", "dialout", "cdrom"} {
		if err := Username(n); err == nil {
			t.Errorf("the group name %q was accepted as a user name", n)
		}
	}
	for _, n := range []string{"ana", "hcosta", "dev_1", "my-user"} {
		if err := Username(n); err != nil {
			t.Errorf("the ordinary name %q was refused: %v", n, err)
		}
	}
}
