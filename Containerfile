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

# niri, the compositor, compiled from upstream's source with the patches of build_files/niri. The
# same base as the image, so that it is built against the libraries it will run with.
FROM quay.io/fedora/fedora-bootc:45 AS niri
RUN --mount=type=bind,from=ctx,source=/,target=/ctx \
    --mount=type=cache,dst=/var/cache \
    --mount=type=cache,dst=/var/log \
    --mount=type=tmpfs,dst=/tmp \
    /ctx/niri/build-niri.sh /out

# The Fedora release is chosen here, the same in both FROM lines. base-watch
# (ci/stages/base-watch.sh) copies a newer image of the release to our registry and proposes the pin
# of the copy (a digest of quay.io stops working within a day). It opens an issue when a newer
# release is out: to move, change the number, run base-watch, then `mise run verify:image`.
FROM quay.io/fedora/fedora-bootc:45

# The version of this build: YYYYMMDD.N for a release, dev-<commit> otherwise (ci/stages/build.sh).
# build.sh writes it into /usr/lib/os-release; the pipeline also sets it as an image label.
ARG IMAGE_VERSION=dev

RUN --mount=type=bind,from=ctx,source=/,target=/ctx \
    --mount=type=cache,dst=/var/cache \
    --mount=type=cache,dst=/var/log \
    --mount=type=tmpfs,dst=/tmp \
    --mount=type=bind,from=niri,source=/out,target=/niri-rpms \
    /ctx/build.sh

RUN bootc container lint
