# Build scripts and static files are mounted from this stage, not copied into the image.
FROM scratch AS ctx
COPY build_files /
COPY system_files /system_files
COPY control /control

# Plain Fedora bootc base (~540 packages). ublue's base-main was dropped: it adds ~900 packages
# (firefox, ffmpeg, cups, sane, firewalld, distrobox...) that this machine does not use.
# Bump the Fedora release here. Pin by digest once the build is stable.
FROM quay.io/fedora/fedora-bootc:45

RUN --mount=type=bind,from=ctx,source=/,target=/ctx \
    --mount=type=cache,dst=/var/cache \
    --mount=type=cache,dst=/var/log \
    --mount=type=tmpfs,dst=/tmp \
    /ctx/build.sh

RUN bootc container lint
