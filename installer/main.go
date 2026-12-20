// quarkos-install: the quarkos installer. It asks a few questions in a full-screen terminal
// interface (or reads them from an answers file), then erases the chosen disk, encrypts it and
// installs the system image on it.
//
//	quarkos-install                          the interface
//	quarkos-install --answers FILE [--yes]   no questions: install from an answers file (TOML)
//	quarkos-install --dry-run ...            print what would run, change nothing
//	quarkos-install disks                    list the disks it would offer
//	quarkos-install check FILE               check an answers file
package main

import (
	"context"
	"flag"
	"fmt"
	"os"
	"os/signal"
	"strings"
	"syscall"
	"time"

	"quarkos/installer/internal/answers"
	"quarkos/installer/internal/disks"
	"quarkos/installer/internal/engine"
	"quarkos/installer/internal/sys"
	"quarkos/installer/internal/ui"
)

var version = "dev"

func main() {
	fs := flag.NewFlagSet("quarkos-install", flag.ExitOnError)
	answersFile := fs.String("answers", "", "install from this answers file (TOML), without questions")
	dry := fs.Bool("dry-run", false, "print what would run and change nothing")
	yes := fs.Bool("yes", false, "with --answers: do not wait for a confirmation before erasing the disk")
	skipVerify := fs.Bool("skip-verify", false, "do not hash the image blobs first (tests)")
	image := fs.String("image", "", "image source, for example oci:/run/initramfs/live/quarkos-oci (overrides the answers)")
	logFile := fs.String("log", "/run/quarkos-install.log", "installation log")
	demo := fs.Bool("demo", false, "show the interface with fake disks and a simulated install (nothing is touched)")
	demoFail := fs.Int("demo-fail", 0, "with --demo: make this install step fail once")
	testDisk := fs.Bool("test-disk", false, "tests only: allow a loop device as the disk and a machine that is not in UEFI mode")
	showVersion := fs.Bool("version", false, "print the version")
	fs.Usage = func() {
		fmt.Fprint(os.Stderr, "usage: quarkos-install [--answers FILE [--yes]] [--dry-run] [--image REF] [--log FILE]\n       quarkos-install disks | check FILE\n")
		fs.PrintDefaults()
	}
	_ = fs.Parse(os.Args[1:])
	if *showVersion {
		fmt.Println("quarkos-install", version)
		return
	}
	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer stop()

	switch fs.Arg(0) {
	case "disks":
		ds, err := disks.List(ctx, sys.Real{})
		die(err)
		for _, d := range ds {
			flags := ""
			if d.Removable {
				flags += " removable"
			}
			if d.Medium {
				flags += " INSTALLER MEDIUM"
			}
			if d.Mounted {
				flags += " in use"
			}
			fmt.Printf("%-16s %-9s %-28s %s%s\n", d.Path, d.Human(), d.Model, strings.Join(d.Content, ", "), flags)
		}
		return
	case "check":
		a, err := answers.Load(fs.Arg(1))
		die(err)
		e := engine.New(a, nil, engine.Options{DryRun: true})
		if p := e.Problems(ctx); len(p) > 0 {
			fmt.Fprintln(os.Stderr, "problems:\n  "+strings.Join(p, "\n  "))
			os.Exit(1)
		}
		fmt.Println("the answers are complete")
		return
	}

	opts := engine.Options{DryRun: *dry, SkipVerify: *skipVerify, LogFile: *logFile, TestDisk: *testDisk}
	disks.AllowLoop = *testDisk
	if *answersFile != "" {
		a, err := answers.Load(*answersFile)
		die(err)
		if *image != "" {
			a.Image.Source = *image
		}
		opts.Log = func(l string) { fmt.Println(l) }
		opts.Progress = func(n, t int, name string) { fmt.Printf("[%d/%d] %s\n", n, t, name) }
		if !*yes && !*dry {
			fmt.Printf("This erases %s completely.\n%s\nType the disk name to go on: ", a.Disk.Device, strings.Join(a.Summary(), "\n"))
			var got string
			fmt.Scanln(&got)
			if got != a.Disk.Device {
				die(fmt.Errorf("not confirmed"))
			}
		}
		res, err := engine.New(a, nil, opts).Install(ctx)
		die(err)
		fmt.Println("installed", res.Image)
		for _, l := range res.SoftwareMessages() {
			fmt.Println("warning:", l)
		}
		if res.RecoveryKey != "" {
			fmt.Println("RECOVERY KEY (write it down, it is shown once):", res.RecoveryKey)
		}
		return
	}
	var be ui.Backend
	src := *image
	if src == "" {
		src = answers.Defaults().Image.Source
	}
	if *demo {
		be = &ui.Fake{Delay: 600 * time.Millisecond, FailAt: *demoFail}
	} else {
		be = ui.NewReal(src, opts)
	}
	die(ui.Run(ctx, ui.Config{Backend: be, Image: src}))
}

func die(err error) {
	if err != nil {
		fmt.Fprintln(os.Stderr, "quarkos-install:", err)
		os.Exit(1)
	}
}
