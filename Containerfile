# Build context: the scripts and static files are mounted from this stage, not in the image.
FROM scratch AS ctx
COPY build_files /
COPY system_files /system_files
COPY control /control
# the scripts that draw a theme, which the image carries (quarkos theme add runs them)
COPY design /design
COPY scripts/wrapcomments.py /scripts/wrapcomments.py
# The command-line tools, fetched and verified before the build (ci/run.sh tools).
COPY tools-out /tools_rootfs

# sway, rebuilt from Fedora's source with the crash fixes of build_files/sway-patches. The same
# base as the image, so that it is built against the libraries it will run with.
FROM quay.io/fedora/fedora-bootc:45 AS sway
RUN --mount=type=bind,from=ctx,source=/,target=/ctx \
    --mount=type=cache,dst=/var/cache \
    --mount=type=cache,dst=/var/log \
    --mount=type=tmpfs,dst=/tmp \
    /ctx/build-sway.sh /out

# The Fedora release is chosen here. It is not pinned by digest on purpose: every build takes the
# current image of this tag, and base-watch (ci/stages/base-watch.sh) opens an issue when a newer
# Fedora release is out. To move to it, change the number and run `mise run verify:image`.
# quay.io removes an image soon after a newer one has its tag, so a digest here stops working.
FROM quay.io/fedora/fedora-bootc:45

# The version of this build: YYYYMMDD.N for a release, dev-<commit> otherwise (ci/stages/build.sh).
# build.sh writes it into /usr/lib/os-release; the pipeline also sets it as an image label.
ARG IMAGE_VERSION=dev

RUN --mount=type=bind,from=ctx,source=/,target=/ctx \
    --mount=type=cache,dst=/var/cache \
    --mount=type=cache,dst=/var/log \
    --mount=type=tmpfs,dst=/tmp \
    --mount=type=bind,from=sway,source=/out,target=/sway-rpms \
    /ctx/build.sh

RUN bootc container lint
