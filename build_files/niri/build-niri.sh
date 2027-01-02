#!/bin/bash
# niri, the compositor of the desktop, from upstream's source with the patches of patches/. Runs in
# its own stage of the Containerfile and leaves the package that build.sh installs in the folder $1.
# The source and the sources of its libraries were fetched and verified before the build
# (build_files/tools/niri.toml, the version is in tools.lock.toml). Nothing is downloaded here but
# Fedora's compiler and libraries.
# A newer niri gets the same patches, and the build fails when one no longer applies. That is the
# time to check whether upstream has the change, and to drop it here.
set -euxo pipefail
out=$1
here=$(dirname "$(readlink -f "$0")")
sources=${2:-$here/../tools_rootfs/src}
top=/tmp/rpmbuild

version=$(tar -tzf "$sources/niri.tar.gz" | sed -n '1s|^niri-\([0-9.]*\)/$|\1|p')
[ -n "$version" ]
dnf5 -y install --setopt=install_weak_deps=False rpm-build dnf5-plugins
mkdir -p "$top/SOURCES" "$out"
cp "$sources/niri.tar.gz" "$sources/niri-vendor.tar.xz" "$here/drop-x11.py" "$top/SOURCES/"
macros=(-D "_topdir $top" -D "niri_version $version" -D "patches_dir $here/patches")
dnf5 -y builddep --setopt=install_weak_deps=False "${macros[@]}" "$here/niri.spec"
# /root of the base image is a link to a folder that is only there on a running system
export CARGO_HOME="$top/cargo"
rpmbuild -bb "${macros[@]}" "$here/niri.spec"
find "$top/RPMS" -name 'niri-[0-9]*.rpm' -exec cp -t "$out" {} +
[ "$(find "$out" -name '*.rpm' | wc -l)" = 1 ]
