package engine

import (
	"context"
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"

	"quarkos/installer/internal/answers"
	"quarkos/installer/internal/disks"
	"quarkos/installer/internal/sys"
)

const mapperName = "quarkos-root"

// requiredTools must be in the live environment; the install stops before touching a disk when one
// is missing.
// rootMountOptions: the btrfs options of the root file system while the installer writes it. Every
// later start gets the same options from the image itself
// (usr/lib/bootc/kargs.d/30-quarkos-storage.toml), so that they also reach systems that were
// installed earlier; the installer must not pass them again.
const rootMountOptions = "compress=zstd:1,noatime"

var requiredTools = []string{"sfdisk", "blockdev", "btrfs", "wipefs", "udevadm", "cryptsetup", "mkfs.btrfs", "mkfs.ext4", "mkfs.vfat", "blkid", "mount", "umount", "podman", "skopeo", "partx", "useradd", "usermod", "openssl", "setfiles"}

// minMemory is what the live environment needs: it runs from memory (its root, podman, skopeo,
// bootc). A 2 GiB computer reports a little less.
const minMemory = 2 << 30

// imageDir returns the directory of an oci: source ("oci:/path" or "oci:/path:tag"), and false for
// any other kind of reference.
func imageDir(src string) (string, bool) {
	rest, ok := strings.CutPrefix(src, "oci:")
	if !ok {
		return "", false
	}
	if i := strings.LastIndex(rest, ":"); i > 0 && !strings.Contains(rest[i+1:], "/") {
		rest = rest[:i]
	}
	return rest, true
}

func (e *Engine) preflight(ctx context.Context) error {
	if !e.O.DryRun && !e.O.SkipHostChecks {
		if os.Geteuid() != 0 {
			return errors.New("the installer has to run as root")
		}
		if _, err := os.Stat("/sys/firmware/efi"); err != nil && !e.O.TestDisk {
			return errors.New("this machine did not boot in UEFI mode; quarkos boots through Secure Boot and needs UEFI")
		}
		var missing []string
		for _, t := range requiredTools {
			if _, err := exec.LookPath(t); err != nil {
				missing = append(missing, t)
			}
		}
		if len(missing) > 0 {
			return fmt.Errorf("missing tools in this environment: %s", strings.Join(missing, ", "))
		}
	}
	if out, err := e.cmd(ctx, "mokutil", "--sb-state"); err == nil {
		e.st.sbEnabled = strings.Contains(out, "SecureBoot enabled")
	}
	if !e.st.sbEnabled {
		e.log("warning: Secure Boot is not enabled in the firmware; the boot chain only protects the machine when it is")
	}
	if e.A.Encryption.UsesTPM() {
		// TPM unlock seals the disk key to the Secure Boot state: without Secure Boot there is nothing to
		// seal it to, and without a TPM 2.0 there is no TPM
		if !e.O.DryRun && !e.O.SkipHostChecks {
			if !TPM2Present() {
				return errors.New("disk unlock by the TPM was chosen, but this computer has no TPM 2.0 (use the passphrase)")
			}
			if _, err := exec.LookPath("systemd-cryptenroll"); err != nil {
				return errors.New("disk unlock by the TPM was chosen, but systemd-cryptenroll is missing in this environment")
			}
		}
		if !e.st.sbEnabled && !e.O.DryRun {
			return errors.New("disk unlock by the TPM was chosen, but Secure Boot is off: the key would be sealed to nothing. Turn Secure Boot on in the firmware, or use the passphrase")
		}
	}
	ds, err := disks.List(ctx, e.R)
	if err != nil {
		return err
	}
	d, ok := disks.Find(ds, e.A.Disk.Device)
	switch {
	case !ok && e.O.DryRun:
		e.log("dry run: %s is not in this machine's disk list; carrying on", e.A.Disk.Device)
	case !ok:
		return fmt.Errorf("%s is not an installable disk (too small, read-only or not a disk)", e.A.Disk.Device)
	case d.Medium:
		return fmt.Errorf("%s is the disk this installer is running from", d.Path)
	case d.Mounted:
		return fmt.Errorf("something on %s is mounted or in use as swap; it cannot be erased", d.Path)
	}
	e.st.disk = e.A.Disk.Device
	if !e.O.DryRun && !e.O.SkipHostChecks {
		if mem := memTotal(); mem > 0 && mem < minMemory-(256<<20) {
			return fmt.Errorf("this computer has %d MiB of memory; the installer runs from memory and needs at least 2 GiB", mem>>20)
		}
	}
	if dir, ok := imageDir(e.A.Image.Source); ok {
		if err := e.readImageInfo(dir); err != nil {
			return err
		}
	}
	return nil
}

// ImageInfo returns the name and digest of the image in an OCI directory source, for the welcome
// screen.
func ImageInfo(src string) (name, digest string) {
	dir, ok := imageDir(src)
	if !ok {
		return src, ""
	}
	e := &Engine{}
	if err := e.readImageInfo(dir); err != nil {
		return "no image found at " + dir, ""
	}
	return DisplayName(e.st.imageName), e.st.imageDigest
}

// readImageInfo fills in the image name and digest from the OCI layout, for the log and the final
// screen.
func (e *Engine) readImageInfo(dir string) error {
	b, err := os.ReadFile(filepath.Join(dir, "index.json"))
	if err != nil {
		if e.O.DryRun {
			e.log("dry run: no image at %s", dir)
			return nil
		}
		return fmt.Errorf("no system image at %s: %w", dir, err)
	}
	var idx struct {
		Manifests []struct {
			Digest      string            `json:"digest"`
			Annotations map[string]string `json:"annotations"`
		} `json:"manifests"`
	}
	if err := json.Unmarshal(b, &idx); err != nil || len(idx.Manifests) == 0 {
		return fmt.Errorf("%s/index.json is not an OCI image index", dir)
	}
	m := idx.Manifests[0]
	e.st.imageDigest = m.Digest
	e.st.imageName = m.Annotations["org.opencontainers.image.ref.name"]
	if e.st.imageName == "" {
		e.st.imageName = "quarkos"
	}
	e.st.imageBuilt = imageBuilt(dir, m.Digest)
	e.log("image %s %s built %s", e.st.imageName, m.Digest, e.st.imageBuilt)
	return nil
}

// DisplayName is the image's name as a person reads it: "localhost/quarkos:dev" is "quarkos".
// The registry, the path and the tag are how the image is stored and tagged here, not something to
// choose between.
func DisplayName(ref string) string {
	if i := strings.LastIndex(ref, "/"); i >= 0 {
		ref = ref[i+1:]
	}
	if i := strings.Index(ref, ":"); i >= 0 {
		ref = ref[:i]
	}
	if ref == "" {
		return "quarkos"
	}
	return ref
}

// imageBuilt is the day the image was built (YYYY-MM-DD), read from the image's config in the OCI
// directory; "" when it is not there.
func imageBuilt(dir, manifestDigest string) string {
	blob := func(digest string) []byte {
		_, hex, ok := strings.Cut(digest, ":")
		if !ok || strings.ContainsAny(hex, "/.") {
			return nil
		}
		b, _ := os.ReadFile(filepath.Join(dir, "blobs", "sha256", hex))
		return b
	}
	var man struct {
		Config struct {
			Digest string `json:"digest"`
		} `json:"config"`
	}
	if json.Unmarshal(blob(manifestDigest), &man) != nil || man.Config.Digest == "" {
		return ""
	}
	var cfg struct {
		Created string `json:"created"`
	}
	if json.Unmarshal(blob(man.Config.Digest), &cfg) != nil || len(cfg.Created) < 10 {
		return ""
	}
	return cfg.Created[:10]
}

// ImageBuilt is the build day of the image in an OCI directory source, for the welcome screen (""
// when unknown).
func ImageBuilt(src string) string {
	dir, ok := imageDir(src)
	if !ok {
		return ""
	}
	e := &Engine{}
	if e.readImageInfo(dir) != nil {
		return ""
	}
	return e.st.imageBuilt
}

// verifyImage hashes every blob of the OCI layout and compares it with the digest in its file name:
// the payload on the medium is the payload that was built.
func (e *Engine) verifyImage(ctx context.Context) error {
	dir, ok := imageDir(e.A.Image.Source)
	if !ok || e.O.SkipVerify || e.O.DryRun {
		e.log("not verifying (%s)", map[bool]string{true: "skipped", false: "not an OCI directory"}[ok])
		return nil
	}
	blobs, err := filepath.Glob(filepath.Join(dir, "blobs", "sha256", "*"))
	if err != nil || len(blobs) == 0 {
		return fmt.Errorf("no blobs under %s", dir)
	}
	var done, total int64
	for _, b := range blobs {
		if st, err := os.Stat(b); err == nil {
			total += st.Size()
		}
	}
	lastReport := time.Now()
	for _, b := range blobs {
		f, err := os.Open(b)
		if err != nil {
			return err
		}
		h := sha256.New()
		buf := make([]byte, 1<<20)
		for {
			if ctx.Err() != nil {
				f.Close()
				return ctx.Err()
			}
			n, rerr := f.Read(buf)
			h.Write(buf[:n])
			done += int64(n)
			if time.Since(lastReport) > 2*time.Second {
				lastReport = time.Now()
				e.log("  verified %d of %d MiB", done>>20, total>>20)
			}
			if rerr == io.EOF {
				break
			}
			if rerr != nil {
				f.Close()
				return rerr
			}
		}
		f.Close()
		if got := hex.EncodeToString(h.Sum(nil)); got != filepath.Base(b) {
			return fmt.Errorf("%s is damaged (its hash is %s); copy the installer medium again", filepath.Base(b), got[:12])
		}
	}
	e.log("all %d blobs match their digests", len(blobs))
	return nil
}

// The one fixed layout: an EFI system partition, an unencrypted /boot (GRUB cannot open argon2id
// LUKS2), the encrypted rest, and, at the very end, a scratch partition that only exists during the
// installation: the system image is unpacked there so bootc can run from it. It is wiped and
// removed at the end and the encrypted volume grows into its place.
const (
	espMiB     = 512
	bootMiB    = 1024
	scratchGiB = 12
	sectorsMiB = 2048
)

// sfdiskScript lays the disk out for a disk of totalSectors 512-byte sectors; every partition
// starts on a MiB boundary.
func sfdiskScript(totalSectors uint64) string {
	scratch := uint64(scratchGiB) << 21
	// a MiB in front, a MiB behind (the backup GPT lives there)
	luks := totalSectors - sectorsMiB - uint64(espMiB+bootMiB)*sectorsMiB - scratch - sectorsMiB
	luks -= luks % sectorsMiB
	return fmt.Sprintf(`label: gpt
size=%dMiB, type=U, name="quarkos-esp"
size=%dMiB, type=L, name="quarkos-boot"
size=%d, type=CA7D7CCB-63ED-4C53-861C-1742536059CC, name="quarkos-luks"
size=%d, type=L, name="quarkos-scratch"
`, espMiB, bootMiB, luks, scratch)
}

func (e *Engine) partition(ctx context.Context) error {
	d := e.st.disk
	if _, err := e.cmd(ctx, "wipefs", "--all", "--force", d); err != nil {
		return err
	}
	total, err := e.diskSectors(ctx, d)
	if err != nil {
		return err
	}
	if _, err := e.run(ctx, sys.Cmd{Name: "sfdisk", Args: []string{"--wipe", "always", "--wipe-partitions", "always", d}, Stdin: sfdiskScript(total)}); err != nil {
		return err
	}
	e.cmd(ctx, "udevadm", "settle")
	e.st.esp, e.st.boot, e.st.luks, e.st.scratch = disks.PartPath(d, 1), disks.PartPath(d, 2), disks.PartPath(d, 3), disks.PartPath(d, 4)
	if e.O.DryRun || e.O.SkipHostChecks {
		return nil
	}
	for _, p := range []string{e.st.esp, e.st.boot, e.st.luks, e.st.scratch} {
		ok := false
		for i := 0; i < 50; i++ {
			if _, err := os.Stat(p); err == nil {
				ok = true
				break
			}
			time.Sleep(200 * time.Millisecond)
		}
		if !ok {
			return fmt.Errorf("%s did not appear after partitioning", p)
		}
	}
	return nil
}

// diskSectors is the size of the disk in 512-byte sectors.
func (e *Engine) diskSectors(ctx context.Context, d string) (uint64, error) {
	out, err := e.cmd(ctx, "blockdev", "--getsz", d)
	if err != nil {
		return 0, err
	}
	var n uint64
	if _, err := fmt.Sscanf(strings.TrimSpace(out), "%d", &n); err != nil || n == 0 {
		if e.O.DryRun || e.O.SkipHostChecks {
			return 100 << 21, nil // 100 GiB: a dry run and a test have no real disk to ask
		}
		return 0, fmt.Errorf("cannot read the size of %s", d)
	}
	return n, nil
}

func (e *Engine) encrypt(ctx context.Context) error {
	pass := e.A.Encryption.Passphrase
	if _, err := e.run(ctx, sys.Cmd{Name: "cryptsetup", Args: []string{"luksFormat", "--batch-mode", "--type", "luks2", "--pbkdf", "argon2id", "--label", "quarkos-root", "--key-file=-", e.st.luks}, Stdin: pass}); err != nil {
		return err
	}
	if e.A.Encryption.RecoveryKey {
		rk, err := newRecoveryKey()
		if err != nil {
			return err
		}
		kf, err := os.CreateTemp(e.O.WorkDirOrTmp(), "rk-")
		if err != nil {
			if !e.O.DryRun {
				return err
			}
			kf, _ = os.CreateTemp("", "rk-")
		}
		defer os.Remove(kf.Name())
		fmt.Fprint(kf, rk)
		kf.Close()
		if _, err := e.run(ctx, sys.Cmd{Name: "cryptsetup", Args: []string{"luksAddKey", "--batch-mode", "--pbkdf", "argon2id", "--key-file=-", e.st.luks, kf.Name()}, Stdin: pass}); err != nil {
			return err
		}
		e.st.recovery = rk
	}
	if e.A.Encryption.UsesTPM() {
		if err := e.sealToTPM(ctx, pass); err != nil {
			return err
		}
	}
	if _, err := e.run(ctx, sys.Cmd{Name: "cryptsetup", Args: []string{"open", "--key-file=-", e.st.luks, mapperName}, Stdin: pass}); err != nil {
		return err
	}
	e.st.opened = true
	e.st.mapper = "/dev/mapper/" + mapperName
	out, err := e.cmd(ctx, "cryptsetup", "luksUUID", e.st.luks)
	if err != nil {
		return err
	}
	e.st.luksUUID = strings.TrimSpace(out)
	return nil
}

// TPMPCRs is what the key is sealed to: PCR 7, the Secure Boot state (the enabled flag, the
// platform, key exchange and signature databases, the forbidden list). It is the same in the live
// environment that seals the key and in the installed system, and it does not change when a kernel
// or the boot loader is updated, so an update never locks you out. A change of the Secure
// Boot setup does change it: the TPM then refuses and the passphrase is asked.
const TPMPCRs = "7"

// sealToTPM adds a TPM 2.0 key slot to the encrypted volume, next to the passphrase slot. The
// passphrase unlocks the volume for this (stdin, never an argument); the PIN, when there is one,
// goes in the environment of the command (NEWPIN), never on a command line either.
func (e *Engine) sealToTPM(ctx context.Context, pass string) error {
	args := []string{"--tpm2-device=auto", "--tpm2-pcrs=" + TPMPCRs, "--unlock-key-file=/dev/stdin"}
	var env []string
	if e.A.Encryption.Unlock == answers.UnlockTPMPIN {
		args = append(args, "--tpm2-with-pin=yes")
		env = []string{"NEWPIN=" + e.A.Encryption.PIN}
	}
	args = append(args, e.st.luks)
	if _, err := e.run(ctx, sys.Cmd{Name: "systemd-cryptenroll", Args: args, Stdin: pass, Env: env}); err != nil {
		return fmt.Errorf("could not seal the disk key to the TPM: %w", err)
	}
	e.st.tpm = true
	return nil
}

// TPM2Present is true when this computer has a TPM that speaks TPM 2.0 (the kernel's
// /sys/class/tpm/tpm0/tpm_version_major, and the resource manager device that systemd-cryptenroll
// uses).
func TPM2Present() bool {
	b, err := os.ReadFile("/sys/class/tpm/tpm0/tpm_version_major")
	if err != nil || strings.TrimSpace(string(b)) != "2" {
		return false
	}
	_, err = os.Stat("/dev/tpmrm0")
	return err == nil
}

// WorkDirOrTmp is where a temporary key file may live: the work directory is on tmpfs (/run) in the
// live environment.
func (o Options) WorkDirOrTmp() string {
	if err := os.MkdirAll(o.WorkDir, 0o700); err == nil {
		return o.WorkDir
	}
	return os.TempDir()
}

// newRecoveryKey makes 160 bits as eight groups of four letters and digits (no 0, 1, O, I, L): easy
// to read and to type, hard to guess.
func newRecoveryKey() (string, error) {
	const alphabet = "23456789ABCDEFGHJKMNPQRSTUVWXYZ" // 31 symbols
	var b [32]byte
	if _, err := rand.Read(b[:]); err != nil {
		return "", err
	}
	var sb strings.Builder
	for i := 0; i < 32; i++ {
		// rejection sampling would be exact; 256 mod 31 = 8 makes the first symbols slightly more likely,
		// so draw from the low 248 values only
		for b[i] >= 248 {
			if _, err := rand.Read(b[i : i+1]); err != nil {
				return "", err
			}
		}
		sb.WriteByte(alphabet[int(b[i])%31])
		if i%4 == 3 && i != 31 {
			sb.WriteByte('-')
		}
	}
	return sb.String(), nil
}

func (e *Engine) uuid(ctx context.Context, dev string) (string, error) {
	out, err := e.cmd(ctx, "blkid", "-s", "UUID", "-o", "value", dev)
	if err != nil {
		return "", err
	}
	u := strings.TrimSpace(out)
	if u == "" && !e.O.DryRun {
		return "", fmt.Errorf("%s has no UUID", dev)
	}
	return u, nil
}

func (e *Engine) mkfs(ctx context.Context) error {
	for _, c := range [][]string{
		{"mkfs.vfat", "-F", "32", "-n", "EFI", e.st.esp},
		{"mkfs.ext4", "-F", "-q", "-L", "boot", e.st.boot},
		{"mkfs.btrfs", "-f", "-q", "-L", "quarkos", e.st.mapper},
	} {
		if _, err := e.cmd(ctx, c[0], c[1:]...); err != nil {
			return err
		}
	}
	var err error
	if e.st.rootUUID, err = e.uuid(ctx, e.st.mapper); err != nil {
		return err
	}
	if e.st.bootUUID, err = e.uuid(ctx, e.st.boot); err != nil {
		return err
	}
	t := e.st.target
	if err := os.MkdirAll(t, 0o755); err != nil && !e.O.DryRun {
		return err
	}
	// the root file system is compressed (zstd level 1, as Fedora does by default) and does not record
	// access times while the system is written; the installed system gets the same options from the
	// image's kargs.d
	if _, err := e.cmd(ctx, "mount", "-o", rootMountOptions, e.st.mapper, t); err != nil {
		return err
	}
	e.st.mountedRoot = true
	for _, m := range []struct {
		dev, dir string
		flag     *bool
	}{{e.st.boot, t + "/boot", &e.st.mountedBoot}, {e.st.esp, t + "/boot/efi", &e.st.mountedEFI}} {
		if err := os.MkdirAll(m.dir, 0o755); err != nil && !e.O.DryRun {
			return err
		}
		if _, err := e.cmd(ctx, "mount", m.dev, m.dir); err != nil {
			return err
		}
		*m.flag = true
	}
	return nil
}

// memTotal returns the installed memory in bytes, 0 when it cannot be read.
func memTotal() uint64 {
	b, err := os.ReadFile("/proc/meminfo")
	if err != nil {
		return 0
	}
	for _, l := range strings.Split(string(b), "\n") {
		if f := strings.Fields(l); len(f) >= 2 && f[0] == "MemTotal:" {
			var kb uint64
			fmt.Sscanf(f[1], "%d", &kb)
			return kb << 10
		}
	}
	return 0
}

// imageRef is the name the image gets in the container storage of the live environment (and that
// podman runs).
func (e *Engine) imageRef() string {
	n := e.st.imageName
	if n == "" || strings.ContainsAny(n, " \t") {
		return "localhost/quarkos:dev"
	}
	if !strings.Contains(n, "/") {
		n = "localhost/" + n // what podman calls an image that has no registry
	}
	return n
}

// unpackImage puts the system image into a container store on the scratch partition: bootc has to
// run from inside the image it installs (it reads its own root for the kernel arguments, the boot
// loader files and the ostree configuration), so the image has to be something podman can run. The
// medium carries the image as an OCI directory; this unpacks it. (RAM is no place for it: the image
// is mostly compressed files already, so it does not shrink in a compressed RAM disk, and it would
// need more than 4 GiB of memory.)
func (e *Engine) unpackImage(ctx context.Context) error {
	dir, ok := imageDir(e.A.Image.Source)
	if !ok {
		e.log("the image source is not an OCI directory; podman will pull it itself")
		return nil
	}
	store := e.O.StoreDir
	if err := os.MkdirAll(store, 0o755); err != nil && !e.O.DryRun {
		return err
	}
	if _, err := e.cmd(ctx, "mkfs.ext4", "-q", "-F", "-O", "^has_journal", "-m", "0", "-L", "scratch", e.st.scratch); err != nil {
		return err
	}
	if _, err := e.cmd(ctx, "mount", "-o", "noatime", e.st.scratch, store); err != nil {
		return err
	}
	e.st.storeMounted = true
	if err := os.MkdirAll(store+"/tmp", 0o755); err != nil && !e.O.DryRun {
		return err
	}
	e.st.store = store
	// podman and skopeo use their default storage (/var/lib/containers/storage), which is now on the
	// scratch partition; inside the image, bootc finds the same path, because it is mounted there too
	dst := "containers-storage:" + e.imageRef()
	// --tmpdir: skopeo unpacks every layer to a temporary file first, by default under /var/tmp, which
	// in the live environment is memory
	_, err := e.run(ctx, sys.Cmd{Name: "skopeo", Args: []string{"--tmpdir", store + "/tmp", "copy", "oci:" + dir, dst}})
	return err
}

// bootc runs `bootc install to-filesystem` inside the image (podman run), against the disk that is
// mounted under target. The image's own kernel arguments and boot loader files are used, plus the
// ones that unlock the encrypted volume and set the keyboard.
func (e *Engine) bootc(ctx context.Context) error {
	st := e.st
	// BOOTC_SETENFORCE0_FALLBACK: bootc tries to run as the SELinux type install_t; the live kernel
	// runs without a policy, so there is no such type to enter and bootc is told to carry on (it
	// labels the new system from the image's own policy either way)
	args := []string{"run", "--rm", "--privileged", "--pid=host", "--net=none", "--security-opt", "label=disable", "-e", "BOOTC_SETENFORCE0_FALLBACK=1",
		"-v", "/dev:/dev", "-v", st.store + ":/var/lib/containers", "-v", st.target + ":/target"}
	// the payload is read straight from the OCI directory on the medium: from the unpacked store bootc
	// would export every layer to a temporary file first, which is more space than the scratch
	// partition has and takes much longer
	imgArgs := []string{}
	if dir, ok := imageDir(e.A.Image.Source); ok {
		args = append(args, "-v", dir+":/payload:ro")
		imgArgs = append(imgArgs, "--source-imgref", "oci:/payload")
	}
	args = append(args, e.imageRef(), "bootc", "install", "to-filesystem",
		"--root-mount-spec", "UUID="+st.rootUUID,
		"--boot-mount-spec", "UUID="+st.bootUUID,
		"--karg", "rd.luks.uuid="+st.luksUUID,
		"--karg", "vconsole.keymap="+e.A.Locale.Keymap)
	if st.tpm {
		// the initramfs tries the TPM slot first; when the TPM refuses it asks for the passphrase,
		// nothing else changes
		args = append(args, "--karg", "rd.luks.options="+st.luksUUID+"=tpm2-device=auto")
	}
	args = append(args, imgArgs...)
	target := e.A.Image.Target
	if target == "" {
		// what the installed system follows for updates: the registry, whose images the container
		// policy of the installed system accepts only with the quarkos signature
		target = answers.DefaultImageTarget
	}
	args = append(args, "--target-imgref", target)
	// --skip-finalize: by default bootc ends by mounting the new system read-only; the installer still
	// has to write the account and the settings (the system is synced and unmounted when that is done)
	args = append(args, "--skip-finalize", "/target")
	if _, err := e.cmd(ctx, "podman", args...); err != nil {
		return err
	}
	if e.O.DryRun {
		e.st.stateroot, e.st.deploy, e.st.varDir = e.st.target+"/ostree/deploy/default", e.st.target+"/ostree/deploy/default/deploy/DRYRUN.0", e.st.target+"/ostree/deploy/default/var"
		return nil
	}
	deps, _ := filepath.Glob(e.st.target + "/ostree/deploy/*/deploy/*.0")
	if len(deps) != 1 {
		return fmt.Errorf("expected one deployment under %s/ostree/deploy, found %d", e.st.target, len(deps))
	}
	e.st.deploy = deps[0]
	e.st.stateroot = filepath.Dir(filepath.Dir(deps[0]))
	e.st.varDir = e.st.stateroot + "/var"
	e.log("deployment %s", e.st.deploy)
	return nil
}

func (e *Engine) finish(ctx context.Context) error {
	if !e.O.DryRun && e.logf != nil && e.st.varDir != "" {
		// the log of this installation stays on the installed system (it holds no passphrase: secrets
		// only ever travel on stdin and are never logged)
		if b, err := os.ReadFile(e.O.LogFile); err == nil {
			_ = os.MkdirAll(e.st.varDir+"/log", 0o755)
			_ = os.WriteFile(e.st.varDir+"/log/quarkos-install.log", b, 0o600)
			fc := filepath.Join(e.st.deploy, "etc/selinux/targeted/contexts/files/file_contexts")
			if _, err := os.Stat(fc); err == nil {
				// the folder too: made just now, it would be var_t and journald could not make /var/log/journal
				// in it
				e.cmd(ctx, "setfiles", append(append([]string{"-F"}, e.st.setfilesCheck...), "-r", e.st.stateroot, fc, e.st.varDir+"/log")...)
			}
		}
	}
	e.cmd(ctx, "sync")
	e.releaseScratch(ctx)
	e.cleanup(ctx)
	return nil
}

// releaseScratch wipes and removes the scratch partition and grows the encrypted volume (and the
// file system in it) into the space. Every step is best effort:
// if one fails the system is complete and works, only the space of the scratch partition stays
// unused, and the log says how to claim it.
func (e *Engine) releaseScratch(ctx context.Context) {
	if e.st.storeMounted {
		if _, err := e.cmd(ctx, "umount", e.st.store); err != nil {
			e.log("warning: the scratch partition could not be unmounted; its space stays unused")
			return
		}
		e.st.storeMounted = false
	}
	d := e.st.disk
	// not every disk can; the signature wipe below is what matters
	e.cmd(ctx, "blkdiscard", "-f", e.st.scratch)
	e.cmd(ctx, "wipefs", "--all", "--force", e.st.scratch)
	if _, err := e.cmd(ctx, "sfdisk", "--delete", "--no-reread", d, "4"); err != nil {
		e.log("warning: could not remove the scratch partition (%v); its space stays unused", err)
		return
	}
	// the kernel still lists it, and it would overlap the grown partition 3
	e.cmd(ctx, "partx", "--delete", "--nr", "4", d)
	// grow partition 3 to the end of the disk: "size=+" is "as large as possible"
	if _, err := e.run(ctx, sys.Cmd{Name: "sfdisk", Args: []string{"--no-reread", "-N", "3", d}, Stdin: ", +\n"}); err != nil {
		e.log("warning: could not grow the encrypted partition (%v); the space stays unused", err)
		return
	}
	e.cmd(ctx, "partx", "--update", d)
	// resize needs the key again (the volume key is not kept where it can be reused)
	if _, err := e.run(ctx, sys.Cmd{Name: "cryptsetup", Args: []string{"resize", "--key-file=-", mapperName}, Stdin: e.A.Encryption.Passphrase}); err != nil {
		e.log("warning: the encrypted volume was not grown (%v)", err)
		return
	}
	// bootc leaves the file system read-only when it is done
	e.cmd(ctx, "mount", "-o", "remount,rw", e.st.target)
	if _, err := e.cmd(ctx, "btrfs", "filesystem", "resize", "max", e.st.target); err != nil {
		e.log("warning: the file system was not grown (%v); run \"btrfs filesystem resize max /\" after the first start", err)
	}
}

// cleanup unmounts and closes what the install opened; every step is best effort, because it also
// runs after a failure.
func (e *Engine) cleanup(ctx context.Context) {
	if e.st.mountedRoot || e.st.mountedBoot || e.st.mountedEFI {
		if _, err := e.cmd(ctx, "umount", "-R", e.st.target); err != nil {
			e.cmd(ctx, "umount", "-R", "-l", e.st.target)
		}
		e.st.mountedRoot, e.st.mountedBoot, e.st.mountedEFI = false, false, false
	}
	if e.st.storeMounted {
		e.cmd(ctx, "umount", e.st.store)
		e.st.storeMounted = false
	}
	if e.st.opened {
		e.cmd(ctx, "cryptsetup", "close", mapperName)
		e.st.opened = false
	}
}
