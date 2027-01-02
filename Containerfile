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
FROM quay.io/fedora/fedora-bootc:45@sha256:cc014fc68bcd8d171eaf289df9c2739eed90b13647d27df1f902d3ae833e8420 AS sway
RUN --mount=type=bind,from=ctx,source=/,target=/ctx \
    --mount=type=cache,dst=/var/cache \
    --mount=type=cache,dst=/var/log \
    --mount=type=tmpfs,dst=/tmp \
    /ctx/build-sway.sh /out

# The Fedora release and the exact image of it, the same in both FROM lines. base-watch
# (ci/stages/base-watch.sh) proposes a newer image of the release as a pull request, and opens an
# issue when a newer release is out: to move, change number and digest, run `mise run verify:image`.
FROM quay.io/fedora/fedora-bootc:45@sha256:cc014fc68bcd8d171eaf289df9c2739eed90b13647d27df1f902d3ae833e8420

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
