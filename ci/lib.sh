#!/bin/bash
# Helpers for the stage scripts (ci/stages/*.sh). Source it: . "$(dirname "$0")/../lib.sh"
#
# A stage runs its tools with `gate` or `report`:
#   gate NAME CMD...     the stage FAILS if CMD fails
#   report NAME CMD...   the result is listed, the stage does not fail (a tool that is not clean
#     yet; flip it to `gate` when it is)
# Every tool runs even when an earlier one failed, so one run shows everything that is wrong.
# `finish` at the end of a stage prints the table, writes it to the job summary on GitHub, and exits
# 1 if a gate failed. The output of each tool is kept in $CI_OUT (ci-out/), which the pipeline
# uploads.
set -eu
cd "$(dirname "${BASH_SOURCE[0]}")/.."
STAGE=$(basename "${0%.sh}")
CI_OUT=${CI_OUT:-$PWD/ci-out}
mkdir -p "$CI_OUT"
export CI_OUT STAGE
RESULTS=()

on_github() { [ "${GITHUB_ACTIONS:-}" = true ]; }
step() { printf '\n==> %s\n' "$*"; }

_group() { if on_github; then echo "::group::$1"; else printf '\n==> %s\n' "$1"; fi; }
_endgroup() { if on_github; then echo "::endgroup::"; fi; }

# annotate LEVEL: reads lines "path:line:col: message" (or "path:line: message") and shows them on
# the file in the pull request and on the run page (GitHub only)
annotate() {
  local level=$1 l
  while IFS= read -r l; do
    if on_github && [[ $l =~ ^([^:\ ]+):([0-9]+):([0-9]+:)?\ *(.*)$ ]]; then
      printf '::%s file=%s,line=%s::%s\n' "$level" "${BASH_REMATCH[1]}" "${BASH_REMATCH[2]}" "${BASH_REMATCH[4]}"
    fi
  done
}

# image_version: the version of a build. quarkos is a rolling release: the version is the day and a
# counter, YYYYMMDD.N (N counts from 0 for the releases of the same UTC day), and it is the name of
# the git tag that cuts the release (ci/release-tag.sh). A build of that tag has VERSION set to it;
# any other build is dev-<commit>, which is not a release and says so.
image_version() {
  if [ -n "${VERSION:-}" ]; then
    [[ $VERSION =~ ^[0-9]{8}\.[0-9]+$ ]] || { echo "version $VERSION is not YYYYMMDD.N" >&2; return 1; }
    echo "$VERSION"
    return
  fi
  echo "dev-$(git rev-parse --short=8 HEAD)"
}

# image_changes: what is new in this build, one commit subject per line ("- subject (hash)"): the
# commits since the previous release tag, at most 30. It goes into the image as the label
# org.quarkos.changes, which quarkos-os-status reads from the registry for quarkos-control (Updates,
# "what is new"). Without tags (a shallow clone) it is the last 30 commits. At most 6000 characters.
image_changes() {
  local prev
  prev=$(git describe --tags --abbrev=0 --match '[0-9]*' 'HEAD^' 2> /dev/null || true)
  if [ -n "$prev" ]; then
    git log --no-merges --format='- %s (%h)' -n 30 "$prev..HEAD"
  else
    git log --no-merges --format='- %s (%h)' -n 30
  fi | head -c 6000
}

_run() {
  local mode=$1 name=$2 rc=0
  shift 2
  local log="$CI_OUT/$STAGE-$name.log"
  _group "$name"
  set +e
  "$@" 2>&1 | tee "$log"
  rc=${PIPESTATUS[0]}
  set -e
  _endgroup
  if [ "$rc" -eq 0 ]; then
    RESULTS+=("$name|$mode|ok")
  elif [ "$mode" = gate ]; then
    RESULTS+=("$name|$mode|FAILED")
    echo "FAILED: $name (exit $rc). Reproduce: ci/run.sh $STAGE"
  else
    RESULTS+=("$name|$mode|findings")
  fi
  return 0
}
gate() { _run gate "$@"; }
report() { _run report "$@"; }

# finish: the table, the job summary, the exit code
finish() {
  local failed=() r name mode res
  printf '\n%s\n%-22s %-8s %s\n' "== $STAGE ==" tool mode result
  for r in "${RESULTS[@]}"; do
    IFS='|' read -r name mode res <<< "$r"
    printf '%-22s %-8s %s\n' "$name" "$mode" "$res"
    [ "$res" = FAILED ] && failed+=("$name")
  done
  if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
    {
      printf '### %s\n\n| tool | mode | result |\n|---|---|---|\n' "$STAGE"
      for r in "${RESULTS[@]}"; do
        IFS='|' read -r name mode res <<< "$r"
        case $res in ok) res=":white_check_mark: ok" ;; FAILED) res=":x: **FAILED**" ;; *) res=":information_source: findings (not a gate yet)" ;; esac
        printf '| %s | %s | %s |\n' "$name" "$mode" "$res"
      done
      for name in "${failed[@]}"; do
        printf '\n<details open><summary>%s: the end of its output</summary>\n\n```\n' "$name"
        tail -n 30 "$CI_OUT/$STAGE-$name.log" | sed 's/\x1b\[[0-9;]*[a-zA-Z]//g'
        printf '```\n\n</details>\n'
      done
      printf '\nReproduce on your machine: `ci/run.sh %s`\n' "$STAGE"
    } >> "$GITHUB_STEP_SUMMARY"
  fi
  if [ "${#failed[@]}" -gt 0 ]; then
    echo "FAILED: ${failed[*]}. Reproduce: ci/run.sh $STAGE"
    exit 1
  fi
  echo "$STAGE: ok"
}

# summary TEXT...: a line for the job summary (GitHub) and the log
summary() {
  printf '%s\n' "$*"
  if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then printf '%s\n' "$*" >> "$GITHUB_STEP_SUMMARY"; fi
}

# container_host: in a pipeline job, keep the image storage on the big second disk (/mnt) and accept
# any image the build host pulls (the signature policy of the quarkos image is for machines, not for
# this host)
container_host() {
  [ -n "${CI:-}" ] || return 0
  mkdir -p /etc/containers
  if [ -d /mnt ]; then
    mkdir -p /mnt/ctr
    printf '[storage]\ndriver = "overlay"\ngraphroot = "/mnt/ctr/storage"\nrunroot = "/run/containers/storage"\n' > /etc/containers/storage.conf
  fi
  echo '{"default":[{"type":"insecureAcceptAnything"}]}' > /etc/containers/policy.json
}

# registry_login TOOL: log buildah or skopeo in to the registry with REGISTRY_USER and
# REGISTRY_TOKEN (set by the pipeline from its own secrets)
registry_login() {
  : "${REGISTRY:?}" "${REGISTRY_USER:?}" "${REGISTRY_TOKEN:?}"
  mkdir -p ~/.docker
  printf '%s' "$REGISTRY_TOKEN" | "$1" login --authfile ~/.docker/config.json -u "$REGISTRY_USER" --password-stdin "$REGISTRY"
}
