# niri, built by build-niri.sh. Not Fedora's package: that one requires Xwayland, is behind upstream,
# and has the D-Bus services that read keys and record the screen compiled in.
# The version comes from build-niri.sh, and with it the release of the lock file.
%global debug_package %{nil}
%global __brp_mangle_shebangs %{nil}

Name:           niri
Version:        %{niri_version}
Release:        1%{?dist}.quarkos
Summary:        Scrollable-tiling Wayland compositor, trimmed for quarkos
# the list of upstream's own package
License:        ((MIT OR Apache-2.0) AND BSD-3-Clause) AND ((MIT OR Apache-2.0) AND Unicode-3.0) AND (0BSD OR MIT OR Apache-2.0) AND Apache-2.0 AND (Apache-2.0 AND MIT) AND (Apache-2.0 OR MIT) AND (Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT) AND BSD-2-Clause AND (BSD-2-Clause OR Apache-2.0 OR MIT) AND (BSD-3-Clause OR MIT OR Apache-2.0) AND GPL-3.0-or-later AND ISC AND MIT AND (MIT OR Apache-2.0) AND (MIT OR Apache-2.0 OR LGPL-2.1-or-later) AND (MIT OR Apache-2.0 OR Zlib) AND (MIT OR Zlib OR Apache-2.0) AND MPL-2.0 AND (Unlicense OR MIT) AND Zlib AND (Zlib OR Apache-2.0 OR MIT)
URL:            https://github.com/niri-wm/niri
Source0:        niri.tar.gz
Source1:        niri-vendor.tar.xz
Source2:        drop-x11.py
ExclusiveArch:  x86_64

BuildRequires:  cargo
BuildRequires:  rust
BuildRequires:  gcc
BuildRequires:  git-core
BuildRequires:  python3
BuildRequires:  cairo-gobject-devel
BuildRequires:  pkgconfig(egl)
BuildRequires:  pkgconfig(gbm)
BuildRequires:  pkgconfig(libdisplay-info)
BuildRequires:  pkgconfig(libinput)
BuildRequires:  pkgconfig(libseat)
BuildRequires:  pkgconfig(libudev)
BuildRequires:  pkgconfig(pangocairo)
BuildRequires:  pkgconfig(wayland-server)
BuildRequires:  pkgconfig(xkbcommon)

# loaded while it runs, so rpm does not see them in the program
Requires:       libwayland-server
Requires:       mesa-dri-drivers
Requires:       mesa-libEGL

%description
The compositor of the quarkos desktop: windows in columns on a strip that scrolls. Built without
D-Bus, PipeWire, systemd and X11 support.

%prep
%setup -q -n niri-%{niri_version} -a 1
git init -q .
for p in %{patches_dir}/*.patch; do git apply --verbose "$p"; done
python3 -I %{SOURCE2} vendor
# the libraries come from the vendored folder only, also smithay, which niri takes from a commit
rev=$(sed -n 's/^source = "git+https:.*smithay.git?rev=\([0-9a-f]*\)#.*/\1/p' Cargo.lock | sort -u)
[ "$(echo "$rev" | wc -w)" = 1 ]
mkdir -p .cargo
cat > .cargo/config.toml << CONFIG
[source.crates-io]
replace-with = "vendored"
[source."git+https://github.com/Smithay/smithay.git?rev=$rev"]
git = "https://github.com/Smithay/smithay.git"
rev = "$rev"
replace-with = "vendored"
[source.vendored]
directory = "$PWD/vendor"
CONFIG

%build
export NIRI_BUILD_VERSION_STRING="%{niri_version} (quarkos)"
cargo build --offline --release --no-default-features
if cargo tree --offline -e normal --prefix none --no-default-features | grep -E '^(x11rb|x11-dl|xcb|zbus|pipewire) '; then
    echo "niri still has one of the libraries above" >&2
    exit 1
fi

%install
install -Dm 0755 target/release/niri %{buildroot}%{_bindir}/niri
# the names of the functions stay, for the stack of a crash; the line numbers are 100 MB
strip --strip-debug %{buildroot}%{_bindir}/niri
install -d %{buildroot}%{_datadir}/zsh/site-functions
%{buildroot}%{_bindir}/niri completions zsh > %{buildroot}%{_datadir}/zsh/site-functions/_niri

%files
%license LICENSE
%{_bindir}/niri
%{_datadir}/zsh/site-functions/_niri
