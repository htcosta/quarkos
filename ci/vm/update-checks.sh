#!/bin/bash
# What the installed system lets update it, on the booted image: the policy it ships (reject
# everything, accept ghcr.io/htcosta/quarkos only when signed with the quarkos key) is asked three
# questions with bootc, as a person updating would. Prints key=value lines; each answer is
# "ok" (it was accepted and staged), "policy" (the policy rejected it), "network" (the registry
# could not be reached, which says nothing about the policy) or "other: <first line>".
#   bash update-checks.sh UNSIGNED_IMAGE
# UNSIGNED_IMAGE is an image of the quarkos repository that carries no signature (the candidate).
set -u
export LANG=C
unsigned="${1:?usage: update-checks.sh UNSIGNED_IMAGE}"
classify() {
  local rc="$1" out="$2" first
  if [ "$rc" = 0 ]; then echo ok; return; fi
  if echo "$out" | grep -q -i -E 'rejected|policy|signature|sigstore|not accepted'; then echo policy; return; fi
  if echo "$out" | grep -q -i -E 'dial tcp|no such host|timeout|timed out|connection refused|temporary failure|network|unreachable|EOF|TLS'; then echo network; return; fi
  first=$(echo "$out" | grep -v '^$' | head -1 | cut -c1-160)
  echo "other: $first"
}
try() { # try KEY IMAGE: the answer of bootc switch, and what is staged afterwards
  local key="$1" image="$2" out rc
  out=$(timeout 1500 bootc switch "$image" 2>&1)
  rc=$?
  echo "$key=$(classify "$rc" "$out")"
  echo "${key}_staged=$(bootc status --json 2> /dev/null | python3 -c 'import json,sys; s=json.load(sys.stdin)["status"].get("staged"); print(s["image"]["imageDigest"] if s else "none")' 2> /dev/null)"
}
echo "booted=$(bootc status --json 2> /dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin)["status"]["booted"]["image"]["imageDigest"])' 2> /dev/null)"
# an unsigned image of the same repository, and an image of another registry: both must be refused
try unsigned_candidate "$unsigned"
try other_registry "quay.io/fedora/fedora-bootc:latest"
# the image that machines follow, signed by the quarkos key: it has to be accepted and staged
try stable "ghcr.io/htcosta/quarkos:stable"
