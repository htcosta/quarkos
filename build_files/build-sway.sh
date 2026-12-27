#!/bin/bash
# sway, rebuilt from Fedora's source package with the crash fixes of sway-patches/. Runs in its own
# stage of the Containerfile and leaves the two packages that build.sh installs in the folder $1.
# The version follows Fedora: a newer sway gets the same patches, and the build fails when one no
# longer applies. That is the time to check whether upstream has the fix, and to drop it here.
set -euxo pipefail
out=$1
patches=$(dirname "$0")/sway-patches
top=/tmp/rpmbuild
spec=$top/SPECS/sway.spec

dnf5 -y install --setopt=install_weak_deps=False rpm-build dnf5-plugins
mkdir -p /tmp/sway-src "$out"
cd /tmp/sway-src
dnf5 download --source sway
# signed by Fedora: the key of the release is in the rpm database of the base image
[[ "$(rpmkeys --checksig ./*.src.rpm)" == *"signatures OK" ]]
rpm -i --define "_topdir $top" ./*.src.rpm

# numbers from 9001 on are ours, applied right after the sources are unpacked
n=9000
for p in "$patches"/*.patch; do
    n=$((n + 1))
    cp "$p" "$top/SOURCES/"
    sed -i "/^Source0:/i Patch${n}: ${p##*/}" "$spec"
done
[ "$n" -gt 9000 ]
grep -q '^%autosetup -N' "$spec"
sed -i '/^%autosetup -N/a %autopatch -p1 -m 9001' "$spec"

dnf5 -y builddep --setopt=install_weak_deps=False "$spec"
# the release says whose build this is, and sorts after Fedora's of the same version
rpmbuild -bb --define "_topdir $top" --define "dist $(rpm -E '%{dist}').quarkos" "$spec"
# sway-config-minimal requires the sway of its own build
find "$top/RPMS" \( -name 'sway-[0-9]*.rpm' -o -name 'sway-config-minimal-*.rpm' \) -exec cp -t "$out" {} +
[ "$(find "$out" -name '*.rpm' | wc -l)" = 2 ]
