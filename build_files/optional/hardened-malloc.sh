#!/usr/bin/env bash
# OPTIONAL, NOT PART OF THE IMAGE: build.sh does not call this file. Owner decision 2026-12-12: the
# work is kept here, hardened_malloc is not used for now because it costs speed (node about 25 to 30
# percent slower in the VM test) and the owner does not want that cost yet. See
# docs/src/content/docs/admin/hardening/hardened-malloc.md for the test results and how to switch it
# on.
#
# Builds GrapheneOS's hardened_malloc from a pinned upstream tag, checks the commit, installs the
# library to /usr/lib64 (so it gets the lib_t SELinux label) and removes the compilers again. Run it
# inside the image build, while dnf5 still exists (before the step in build.sh that removes dnf5).
#   VARIANT=default|light   default is the full hardening, light is a cheaper configuration (a
#     little faster, fewer checks)
#   ENABLE_PRELOAD=1        also write /etc/ld.so.preload, which makes EVERY dynamically linked
#     program on the system use it (without this the library is only installed
#                           and can be tried per command with
#                           LD_PRELOAD=/usr/lib64/libhardened_malloc.so)
set -euo pipefail

TAG=2026121000
COMMIT=d84693b1e0cf48f1308d672da9824205a967d97b
VARIANT="${VARIANT:-default}"
ENABLE_PRELOAD="${ENABLE_PRELOAD:-0}"

rpm -qa --qf '%{NAME}\n' | sort > /tmp/hm-before.txt
dnf5 install -y --setopt=install_weak_deps=False gcc gcc-c++ make git

rm -rf /tmp/hm
git clone --quiet --depth 1 --branch "${TAG}" https://github.com/GrapheneOS/hardened_malloc.git /tmp/hm
[ "$(git -C /tmp/hm rev-parse HEAD)" = "${COMMIT}" ] || { echo "hardened_malloc ${TAG} is not commit ${COMMIT}" >&2; exit 1; }

# CONFIG_NATIVE=false: the Makefile otherwise compiles with -march=native, which would tie the
# library to the CPU of the build machine
case "${VARIANT}" in
    default) make -C /tmp/hm CONFIG_NATIVE=false -j"$(nproc)"; SRC=/tmp/hm/out/libhardened_malloc.so ;;
    light) make -C /tmp/hm CONFIG_NATIVE=false VARIANT=light -j"$(nproc)"; SRC=/tmp/hm/out-light/libhardened_malloc-light.so ;;
    *) echo "VARIANT must be default or light" >&2; exit 1 ;;
esac
install -Dm 0755 "${SRC}" /usr/lib64/libhardened_malloc.so
install -Dm 0644 /tmp/hm/LICENSE /usr/share/licenses/hardened_malloc/LICENSE
ldconfig

# the allocator must work before it is trusted with every process
LD_PRELOAD=/usr/lib64/libhardened_malloc.so /usr/bin/true
LD_PRELOAD=/usr/lib64/libhardened_malloc.so /usr/bin/ls /usr > /dev/null

if [ "${ENABLE_PRELOAD}" = 1 ]; then
    echo 'libhardened_malloc.so' > /etc/ld.so.preload
fi

# remove the compilers (and what they pulled in) again, keep everything that was there before
rm -rf /tmp/hm
rpm -qa --qf '%{NAME}\n' | sort > /tmp/hm-after.txt
comm -13 /tmp/hm-before.txt /tmp/hm-after.txt > /tmp/hm-added.txt
# shellcheck disable=SC2046
dnf5 remove -y $(cat /tmp/hm-added.txt)
rm -f /tmp/hm-before.txt /tmp/hm-after.txt /tmp/hm-added.txt
echo "hardened_malloc ${TAG} (${VARIANT}) installed to /usr/lib64/libhardened_malloc.so, preload: ${ENABLE_PRELOAD}"
