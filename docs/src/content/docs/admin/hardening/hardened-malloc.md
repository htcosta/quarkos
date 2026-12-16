---
title: "hardened_malloc"
description: "Measured cost of GrapheneOS hardened_malloc and why it is kept in the repo but not enabled."
sidebar:
  order: 40
---

hardened_malloc (GrapheneOS) is a hardened replacement for glibc's malloc: guard pages and canaries between allocations, freed memory zeroed and quarantined, randomized layout. It makes heap
overflows and use-after-free bugs in C and C++ programs (Node's native parts, Python extensions, system tools) crash instead of becoming exploits. It is not enabled for now
because of the cost in speed and resources. Everything needed to switch it on later is here and was tested.

## What is in the repo
`build_files/optional/hardened-malloc.sh`: pinned tag 2026121000, commit d84693b1e0cf48f1308d672da9824205a967d97b (checked after the clone), built with `CONFIG_NATIVE=false` (the default
`-march=native` would tie the library to the build machine's CPU), installed to `/usr/lib64/libhardened_malloc.so` (so SELinux labels it `lib_t`), LICENSE to `/usr/share/licenses/hardened_malloc/`,
compilers (gcc, gcc-c++, make, git and their dependencies) removed again. `build.sh` does NOT call it. Tested in a `fedora-bootc:45` container: both variants build, the library loads, the
build tools are gone afterwards, the preload option writes `/etc/ld.so.preload`.

## How to switch it on
1. In `build.sh`, before the step that removes dnf5, add `ENABLE_PRELOAD=1 /ctx/optional/hardened-malloc.sh` (`VARIANT=light` for the cheaper variant). Without `ENABLE_PRELOAD=1` the library is only
   installed and can be tried for a single command: `LD_PRELOAD=/usr/lib64/libhardened_malloc.so <command>`.
2. Add a `quarkos-audit` check for `/etc/ld.so.preload` and the library, and an entry in the verification list.
3. Boot-test in the rig (bootrig README): no failed unit, greeter, sway, kitty, Brave, `mise install`.
Switching it off again: remove `/etc/ld.so.preload` (run0 rm; on the installed system /etc is writable) and reboot.

## Test results (VM, 3 vCPUs, noisy, library from the same tag, default and light variant)
- Per command with `LD_PRELOAD`: node 26, python 3.13 (ssl, sqlite3, ctypes), go 1.25, helix, curl over TLS, mise, podman, git and zsh all ran correctly.
- Speed on a node benchmark (300k objects, JSON round trip): without 366 to 397 ms, light 396 to 477 ms, default 460 to 516 ms (default about 25 to 30 percent slower, light 10 to 20 percent).
  Python showed no difference (its own small-object allocator). Peak memory showed no difference for these two (they bring their own allocators); C programs with many small allocations
  would use more.
- Global through `/etc/ld.so.preload`: the library is mapped into PID 1, NetworkManager and chronyd; the VM booted with no failed unit; greeter, sway, kitty and Brave started.
- SELinux: with the library in `/etc` (label `etc_t`) confined services were denied map and execute; with `lib_t` there were no denials. `/usr/lib64` gives `lib_t`.
- Not tested: `libno_rlimit_as` (secureblue's shim for programs that limit their address space; their repository is not public), SELinux enforcing for every service, long sessions,
  and tools that cannot run under a custom allocator (valgrind).
- Needed alongside it by upstream: `vm.max_map_count = 1048576` (already set in `55-quarkos-hardening.conf`).

## Still to decide when it is switched on
Default or light variant; whether to ship an escape hatch to run one program with the standard allocator (secureblue ships `with-standard-malloc`; with a global `/etc/ld.so.preload` an
environment variable cannot turn it off, so it has to hide the file from that one process, for example in a bubblewrap sandbox, which has to be designed and tested).
