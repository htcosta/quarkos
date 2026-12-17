# Build context: the scripts and static files are mounted from this stage, not in the image.
FROM scratch AS ctx
COPY build_files /
COPY system_files /system_files
COPY control /control
# The command-line tools, fetched and verified before the build (ci/run.sh tools).
COPY tools-out /tools_rootfs

# The Fedora release is chosen here. It is not pinned by digest on purpose: base-watch
# (ci/stages/base-watch.sh) starts a rebuild when Fedora republishes this tag, and opens an issue
# when a newer release is out. To move to it, change the number and run `mise run verify:image`.
FROM quay.io/fedora/fedora-bootc:45

# The version of this build: YYYYMMDD.N for a release, dev-<commit> otherwise (ci/stages/build.sh).
# build.sh writes it into /usr/lib/os-release; the pipeline also sets it as an image label.
ARG IMAGE_VERSION=dev

RUN --mount=type=bind,from=ctx,source=/,target=/ctx \
    --mount=type=cache,dst=/var/cache \
    --mount=type=cache,dst=/var/log \
    --mount=type=tmpfs,dst=/tmp \
    /ctx/build.sh

RUN bootc container lint
