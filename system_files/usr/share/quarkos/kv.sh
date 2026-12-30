# shellcheck shell=bash
# Reading the files that quarkos programs write for each other (os-status, /etc drift, the motd
# state, the health memory and what recipes installed). Source it, then call:
#
#   kv_in FILE KEY    the value of the first KEY=VALUE line of FILE; empty when the file or the key
#                     is missing
#   num VALUE         VALUE when it is only digits, else 0 (a value from a file is never trusted
#                     in an arithmetic or a comparison)
#   check_of_this_boot FILE
#                     succeeds when the checked= time of os-status is after the start of this
#                     boot: what an earlier boot found out is about another running system
#                     (QUARKOS_PROC_STAT stands in for /proc/stat in the tests)
#   recipes_state DIR prints three lines about what quarkos recipes installed under DIR: how many,
#                     how many have a newer release (updates.json, the daily check), and which
kv_in() { sed -n "s/^$2=//p" "$1" 2> /dev/null | head -n1; }
num() { case "${1:-}" in '' | *[!0-9]*) echo 0 ;; *) echo "$1" ;; esac; }
check_of_this_boot() {
    local at boot
    at="$(kv_in "$1" checked)"
    # date reads an empty string as today at midnight
    [ -n "${at}" ] && at="$(date -u -d "${at}" +%s 2> /dev/null)" || return 1
    boot="$(sed -n 's/^btime \([0-9]*\)$/\1/p' "${QUARKOS_PROC_STAT:-/proc/stat}" 2> /dev/null)"
    [ "${at}" -ge "${boot:-0}" ]
}
recipes_state() {
    local sj name cur latest installed=0 newer=0 list="" ext=""
    for sj in "$1"/*/state.json; do
        [ -f "${sj}" ] || continue
        name="${sj%/state.json}"; name="${name##*/}"
        installed=$((installed + 1))
        jq -e '.extension == true' "${sj}" > /dev/null 2>&1 && ext+="${name}"$'\n'
        cur="$(jq -r '.version // empty' "${sj}" 2> /dev/null)"
        latest="$(jq -r --arg n "${name}" '.[$n].latest // empty' "$1/updates.json" 2> /dev/null)"
        if [ -n "${cur}" ] && [ -n "${latest}" ] && [ "${latest}" != "${cur}" ] && [ "$(printf '%s\n%s\n' "${cur}" "${latest}" | sort -V | tail -n1)" = "${latest}" ]; then
            newer=$((newer + 1))
            list="${list}${list:+, }${name} ${latest}"
        fi
    done
    # Brave extensions have no state.json of their own: extensions.json lists them, and an earlier
    # quarkos recorded one in the program's state. Its names end in -cli or in nothing, so without
    # the suffix each extension counts once.
    ext+="$(jq -r '.[] | strings' "$1/extensions.json" 2> /dev/null)"
    installed=$((installed + $(sed -E 's/-(cli|extension)$//' <<< "${ext}" | sort -u | grep -c .)))
    printf '%s\n%s\n%s\n' "${installed}" "${newer}" "${list}"
}
