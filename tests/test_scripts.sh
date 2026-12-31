#!/bin/bash
# Tests of the shell scripts in system_files (run: mise run script-test). Each script is run against
# fake programs and fake folders, nothing on the machine is touched. A failed check prints FAIL and
# the exit status is 1.
set -u
cd "$(dirname "$0")/.." || exit 1
SF="$PWD/system_files"
# the programs source ui.sh from the share folder of the image
export QUARKOS_SHARE="${SF}/usr/share/quarkos"
T="$(mktemp -d)"
trap 'rm -rf "${T}"' EXIT
fails=0 passes=0
check() { # check NAME CONDITION-COMMAND...
    local name="$1"
    shift
    if "$@" > /dev/null 2>&1; then passes=$((passes + 1)); else fails=$((fails + 1)); echo "FAIL  ${name}"; fi
}
has() { case "$1" in *"$2"*) return 0 ;; esac; return 1; }
# an empty output is a program that died, so it does not pass for "it did not say it"
hasnt() { [ -n "$1" ] && ! has "$1" "$2"; }

# idle: the swayidle arguments, on mains power and on battery
mkdir -p "${T}/bin"
cat > "${T}/bin/swayidle" << 'X'
#!/bin/sh
printf '%s\n' "$@" > "${QUARKOS_TEST_ARGS}"
X
chmod +x "${T}/bin/swayidle"
mk_power() { # mk_power DIR mains|battery|none
    mkdir -p "$1/AC" "$1/BAT0"
    printf 'Mains\n' > "$1/AC/type"
    printf 'Battery\n' > "$1/BAT0/type"
    case "$2" in mains) echo 1 > "$1/AC/online" ;; *) echo 0 > "$1/AC/online" ;; esac
}
idle_args() { # idle_args mains|battery [idle.conf text] -> the arguments swayidle got, on one line
    local d="${T}/ps-$1" cfg="${T}/cfg-$$-$RANDOM"
    mk_power "${d}" "$1"
    mkdir -p "${cfg}/quarkos"
    [ -n "${2:-}" ] && printf '%s\n' "$2" > "${cfg}/quarkos/idle.conf"
    rm -f "${T}/args"
    QUARKOS_TEST_ARGS="${T}/args" QUARKOS_POWER_SUPPLY="${d}" QUARKOS_IDLE_POLL=1 XDG_CONFIG_HOME="${cfg}" XDG_RUNTIME_DIR="${T}" PATH="${T}/bin:${PATH}" \
        timeout 10 bash "${SF}/usr/libexec/quarkos/idle" > /dev/null 2>&1
    tr '\n' ' ' < "${T}/args"
}
first_arg() { set -- $1; echo "$1"; }

mains="$(idle_args mains)"
batt="$(idle_args battery)"
check "idle: swayidle starts with -w (after a timeout it is read as a command and swayidle refuses to start)" [ "$(first_arg "${mains}")" = "-w" ]
check "idle: -w first on battery too" [ "$(first_arg "${batt}")" = "-w" ]
check "idle: mains power is recognised (a bash \$(< file 2> /dev/null) is always empty)" hasnt "${mains}" "idle dim"
check "idle: no dimming on mains power by default" hasnt "${mains}" "timeout 30 "
check "idle: dim after 30 seconds on battery" has "${batt}" "timeout 30 ${SF}/usr/libexec/quarkos/idle dim resume ${SF}/usr/libexec/quarkos/idle undim"
check "idle: suspend after 15 minutes on battery by default" has "${batt}" "timeout 900 systemctl suspend"
check "idle: no suspend on mains power by default" hasnt "${mains}" "systemctl suspend"
check "idle: suspend=0 switches it off on battery" hasnt "$(idle_args battery 'suspend_battery=0')" "systemctl suspend"
check "idle: suspend can be switched on for mains power" has "$(idle_args mains 'suspend_ac=1800')" "timeout 1800 systemctl suspend"
check "idle: lock after 300 seconds" has "${mains}" "timeout 300 quarkos lock"
check "idle: lock before sleep" has "${batt}" "before-sleep quarkos lock"
check "idle: logind's request to lock (loginctl lock-sessions, the unplugged security key) locks too" has "${batt}" "lock quarkos lock"
check "idle: ... on mains power as well" has "${mains}" "lock quarkos lock"
check "idle: dim=0 switches dimming off on battery" hasnt "$(idle_args battery 'dim_battery=0')" "idle dim"
check "idle: dim time from the file" has "$(idle_args battery 'dim_battery=45')" "timeout 45 ${SF}/usr/libexec/quarkos/idle dim"
check "idle: dimming can be switched on for mains power" has "$(idle_args mains 'dim_ac=20')" "timeout 20 ${SF}/usr/libexec/quarkos/idle dim"
check "idle: the lock time of mains power is used on mains" has "$(idle_args mains $'lock_ac=900\nlock_battery=60')" "timeout 900 quarkos lock"
check "idle: -w stays first when the lock is switched off" [ "$(first_arg "$(idle_args battery 'lock_battery=0')")" = "-w" ]

# dim / undim with a fake brightnessctl
cat > "${T}/bin/brightnessctl" << 'X'
#!/bin/bash
F="${QUARKOS_TEST_BRIGHT}"
case "$1" in get) cat "$F" ;; max) echo 3000 ;; set) echo "$2" > "$F" ;; esac
X
chmod +x "${T}/bin/brightnessctl"
idle_do() { PATH="${T}/bin:${PATH}" QUARKOS_TEST_BRIGHT="${T}/bright" XDG_RUNTIME_DIR="${T}" bash "${SF}/usr/libexec/quarkos/idle" "$1"; }
echo 3000 > "${T}/bright"
idle_do dim
check "idle: dim goes to 30 percent" [ "$(cat "${T}/bright")" = 900 ]
idle_do dim
check "idle: dimming twice keeps the first saved value" [ "$(cat "${T}/quarkos-dim")" = 3000 ]
idle_do undim
check "idle: undim puts the old brightness back" [ "$(cat "${T}/bright")" = 3000 ]
check "idle: undim removes the saved value" [ ! -e "${T}/quarkos-dim" ]
echo 1234 > "${T}/bright"
idle_do undim
check "idle: undim without a dim leaves a brightness set by hand alone" [ "$(cat "${T}/bright")" = 1234 ]
echo 600 > "${T}/bright"
idle_do dim
check "idle: a screen that is already darker than the dim level stays as it is" [ "$(cat "${T}/bright")" = 600 ]

# quarkos-os-status: check, stage, metered, stage=off, failures (fake bootc and busctl)
O="${T}/os"
mkdir -p "${O}"
cat > "${O}/bootc" << 'X'
#!/bin/bash
D=$(dirname "$0")
case "$1 $2" in
    "upgrade --check") exit "$(cat "$D/checkrc" 2> /dev/null || echo 0)" ;;
    "upgrade ") [ -e "$D/failup" ] && exit 1; echo staged > "$D/state"; echo up >> "$D/ups"; exit 0 ;;
    "status --json")
        case "$(cat "$D/state")" in
            staged) echo '{"status":{"booted":{"image":{"image":{"image":"reg/q:1"},"version":"45.1","timestamp":"t"},"cachedUpdate":null},"staged":{"image":{"imageDigest":"sha256:abc","version":"20261223.1"}}}}' ;;
            available) echo '{"status":{"booted":{"image":{"image":{"image":"reg/q:1"},"version":"45.1","timestamp":"t"},"cachedUpdate":{"version":"20261224.0"}},"staged":null}}' ;;
            *) echo '{"status":{"booted":{"image":{"image":{"image":"reg/q:1"},"version":"45.1","timestamp":"t"},"cachedUpdate":null},"staged":null}}' ;;
        esac ;;
esac
X
printf '#!/bin/bash\necho "u $(cat "$(dirname "$0")/metered" 2>/dev/null || echo 2)"\n' > "${O}/busctl"
# a fake curl: records the address and writes release notes (or fails, or writes an empty file)
cat > "${O}/curl" << 'X'
#!/bin/bash
D=$(dirname "$0")
out="" url="" all="$*"
while [ $# -gt 0 ]; do case "$1" in -o) out="$2"; shift 2 ;; http*) url="$1"; shift ;; *) shift ;; esac; done
echo "$url" >> "$D/curl.log"
echo "$all" >> "$D/curl.args"
[ -e "$D/hang" ] && sleep 30
[ -e "$D/nonotes" ] && exit 22
printf 'quarkos `x`: image.\n\nDigest: `sha256:abc`\n\nChanges:\n- Fix one (abc1234)\n- Fix two (def5678)\n' > "$out"
X
chmod +x "${O}/bootc" "${O}/busctl" "${O}/curl"
osrun() { # osrun STATE -> the summary on one line
    echo "$1" > "${O}/state"
    QUARKOS_OS_STATUS="${O}/out" QUARKOS_OS_NOTES="${O}/notes" CURL="${O}/curl" QUARKOS_NOTES_BASE="https://example.test/dl" BOOTC="${O}/bootc" BUSCTL="${O}/busctl" QUARKOS_UPDATES_CONF="${O}/conf" bash "${SF}/usr/libexec/quarkos/quarkos-os-status"
    tr '\n' ' ' < "${O}/out"
}
rm -f "${O}/ups" "${O}/conf" "${O}/failup" "${O}/checkrc" "${O}/metered"
r="$(osrun available)"
check "os-status: a newer image is staged by itself" has "${r}" "update=staged"
check "os-status: the staged digest and version are recorded" has "${r}" "staged=sha256:abc staged_version=20261223.1"
check "os-status: bootc upgrade ran once, without --apply" [ "$(wc -l < "${O}/ups")" = 1 ]
rm -f "${O}/ups"
r="$(osrun none)"
check "os-status: nothing new means none, and no download" has "${r}" "update=none"
check "os-status: no upgrade call when nothing is new" [ ! -e "${O}/ups" ]
echo 1 > "${O}/metered"
r="$(osrun available)"
check "os-status: metered connection is not downloaded" has "${r}" "update=available"
check "os-status: metered is recorded" has "${r}" "stage_note=metered"
check "os-status: no upgrade call on a metered connection" [ ! -e "${O}/ups" ]
echo 3 > "${O}/metered"
r="$(osrun available)"
check "os-status: a guessed metered connection counts" has "${r}" "stage_note=metered"
rm -f "${O}/metered"
echo "stage=off" > "${O}/conf"
r="$(osrun available)"
check "os-status: stage=off only looks" has "${r}" "stage=off"
check "os-status: stage=off leaves the update available" has "${r}" "update=available"
check "os-status: stage=off made no download" [ ! -e "${O}/ups" ]
rm -f "${O}/conf"
touch "${O}/failup"
r="$(osrun available)"
check "os-status: a failed download is recorded" has "${r}" "stage_note=failed"
check "os-status: and the update stays available" has "${r}" "update=available"
rm -f "${O}/failup"
echo 1 > "${O}/checkrc"
r="$(osrun available)"
check "os-status: a failed check is unknown, never none" has "${r}" "update=unknown"
rm -f "${O}/checkrc"
r="$(osrun staged)"
check "os-status: an image that is already staged is reported" has "${r}" "update=staged"
check "os-status: what is new is the part of the release notes under Changes" bash -c '[ "$(cat "$1/notes")" = "- Fix one (abc1234)"$'"'\n'"'"- Fix two (def5678)" ]' _ "${O}"
check "os-status: the notes come from the release of the staged version" grep -qx 'https://example.test/dl/20261223.1/release-notes.md' "${O}/curl.log"
check "os-status: the release notes are fetched over https only, redirects included" has "$(cat "${O}/curl.args")" "--proto =https --proto-redir =https"
check "os-status: the notes are world readable" [ "$(stat -c %a "${O}/notes")" = 644 ]
r="$(osrun available)"
check "os-status: an update that is only available has notes too, by its own version" grep -qx 'https://example.test/dl/20261224.0/release-notes.md' "${O}/curl.log"
r="$(osrun none)"
check "os-status: no newer image means no notes" [ ! -e "${O}/notes" ]
touch "${O}/nonotes"
r="$(osrun staged)"
check "os-status: a release without notes (or no network) has no notes" [ ! -e "${O}/notes" ]
rm -f "${O}/nonotes"
sed -i 's/"version":"20261223.1"/"version":"dev-abc12345"/' "${O}/bootc"
rm -f "${O}/curl.log"
r="$(osrun staged)"
check "os-status: a build that is not a release is not looked up" [ ! -e "${O}/curl.log" ]
sed -i 's/"version":"dev-abc12345"/"version":"20261223.1"/' "${O}/bootc"
# stopped while the notes are being fetched: no temporary file stays behind
touch "${O}/hang"
echo staged > "${O}/state"
QUARKOS_OS_STATUS="${O}/out" QUARKOS_OS_NOTES="${O}/notes" CURL="${O}/curl" QUARKOS_NOTES_BASE="https://example.test/dl" BOOTC="${O}/bootc" BUSCTL="${O}/busctl" QUARKOS_UPDATES_CONF="${O}/conf" timeout -s TERM 2 bash "${SF}/usr/libexec/quarkos/quarkos-os-status" > /dev/null 2>&1 || true
check "os-status: stopped half way, it leaves no temporary file" [ -z "$(find "${O}" -maxdepth 1 \( -name 'notes.*' -o -name 'out.*' \))" ]
rm -f "${O}/hang"

# kv.sh: the helper the programs that read each other's state files share
KV="${T}/kv"
mkdir -p "${KV}"
printf 'a=1\nb=two words\na=second\nc=\nd=7\n' > "${KV}/f"
kvt() { bash -c '. "$1/usr/share/quarkos/kv.sh"; shift; "$@"' _ "${SF}" "$@"; }
check "kv_in: the value of a key" [ "$(kvt kv_in "${KV}/f" b)" = "two words" ]
check "kv_in: the first of two lines with the same key" [ "$(kvt kv_in "${KV}/f" a)" = 1 ]
check "kv_in: a key with an empty value is empty" [ -z "$(kvt kv_in "${KV}/f" c)" ]
check "kv_in: a missing key is empty" [ -z "$(kvt kv_in "${KV}/f" nope)" ]
check "kv_in: a missing file is empty, with nothing on stderr" [ -z "$(kvt kv_in "${KV}/none" a 2>&1)" ]
check "kv_in: a key is matched at the start of a line only" [ -z "$(kvt kv_in "${KV}/f" ' b')" ]
check "num: digits" [ "$(kvt num 120)" = 120 ]
check "num: empty and no argument are 0" [ "$(kvt num '')$(kvt num)" = 00 ]
check "num: text, a sign, a percent and a decimal are 0" [ "$(kvt num abc)$(kvt num -3)$(kvt num 5%)$(kvt num 1.5)" = 0000 ]
check "num: two lines are 0" [ "$(kvt num "$(printf '1\n2')")" = 0 ]

# quarkos-update-notify: one notification per staged image
N="${T}/nt"
mkdir -p "${N}"
printf '#!/bin/bash\necho "$*" >> %s/log\n' "${N}" > "${N}/notify"
chmod +x "${N}/notify"
printf 'btime 1797292800\n' > "${N}/proc-stat" # 2026-12-15T00:00:00Z
since=checked=2026-12-15T08:00:00Z
notify() { QUARKOS_PROC_STAT="${N}/proc-stat" QUARKOS_OS_STATUS="${N}/st" QUARKOS_STATE_DIR="${N}/state" NOTIFY="${1:-${N}/notify}" bash "${SF}/usr/libexec/quarkos/quarkos-update-notify"; }
count() { grep -c "Update downloaded" "${N}/log" 2> /dev/null || echo 0; }
printf '%s\nupdate=none\n' "${since}" > "${N}/st"
notify
check "notify: nothing staged, nothing shown" [ "$(count)" = 0 ]
printf 'checked=2026-12-14T08:00:00Z\nupdate=staged\nstaged=sha256:old\n' > "${N}/st"
notify
check "notify: what a check before this boot saw as staged is not announced" [ "$(count)" = 0 ]
printf '%s\nupdate=staged\nstaged=sha256:aaa\nstaged_version=45.2\n' "${since}" > "${N}/st"
notify
notify
check "notify: a staged image is shown once" [ "$(count)" = 1 ]
check "notify: for a minute at least" has "$(cat "${N}/log")" "--expire-time=60000"
printf '%s\nupdate=staged\nstaged=sha256:bbb\n' "${since}" > "${N}/st"
notify
check "notify: a new staged image is shown again" [ "$(count)" = 2 ]
printf '%s\nupdate=staged\nstaged=sha256:ccc\n' "${since}" > "${N}/st"
notify false
check "notify: a notification that failed is tried again later" [ "$(cat "${N}/state/update-notified")" = "sha256:bbb" ]


# osd: the volume, microphone and brightness keys, with a fake wpctl, brightnessctl and
# notify-send
W="${T}/osd"
mkdir -p "${W}"
cat > "${W}/wpctl" << 'X'
#!/bin/bash
D=$(dirname "$0")
K=sink; case "$2" in *SOURCE*) K=source ;; esac
[ -e "$D/$K.vol" ] || echo 62 > "$D/$K.vol"
case "$1" in
    get-volume) v=$(cat "$D/$K.vol"); m=""; [ -e "$D/$K.mute" ] && m=" [MUTED]"; printf 'Volume: %d.%02d%s\n' $((v / 100)) $((v % 100)) "$m" ;;
    set-volume) v=$(cat "$D/$K.vol"); case "$3" in 5%+) v=$((v + 5)) ;; 5%-) v=$((v - 5)) ;; esac; [ "$2" = -l ] && true; [ "$v" -gt 100 ] && v=100; echo "$v" > "$D/$K.vol" ;;
    set-mute) if [ -e "$D/$K.mute" ]; then rm "$D/$K.mute"; else touch "$D/$K.mute"; fi ;;
    inspect) echo '  * node.description = "Built-in Audio Analog Stereo"' ;;
esac
X
sed -i 's/set-volume) v=\$(cat "\$D\/\$K.vol"); case "\$3"/set-volume) a="${@: -1}"; v=$(cat "$D\/$K.vol"); case "$a"/' "${W}/wpctl"
printf '#!/bin/bash\necho "intel_backlight,backlight,1500,50%%,3000"\n' > "${W}/brightnessctl"
printf '#!/bin/bash\nprintf "%%s|" "$@" >> "%s/log"; echo >> "%s/log"\n' "${W}" "${W}" > "${W}/notify"
chmod +x "${W}/wpctl" "${W}/brightnessctl" "${W}/notify"
osd() { NOTIFY="${W}/notify" WPCTL="${W}/wpctl" BRIGHTNESSCTL="${W}/brightnessctl" bash "${SF}/usr/libexec/quarkos/osd" "$@"; }
last() { tail -n1 "${W}/log"; }
osd volume up
check "osd: volume up shows the new level with a bar" has "$(last)" "Volume|67%"
check "osd: the bar is the level" has "$(last)" "int:value:67"
check "osd: the level is a whole number" has "$(last)" "67%"
check "osd: one notification that is replaced in place" has "$(last)" "x-canonical-private-synchronous:quarkos-volume"
osd volume down
check "osd: volume down" has "$(last)" "int:value:62"
echo 98 > "${W}/sink.vol"
osd volume up
check "osd: never above 100 percent" has "$(last)" "100%"
osd volume mute
check "osd: mute says so and names the device" has "$(last)" "Volume muted|Built-in Audio Analog Stereo"
check "osd: mute has no bar" hasnt "$(last)" "int:value"
osd volume up
check "osd: volume keys while muted say it is muted" has "$(last)" "Muted"
osd volume mute
check "osd: unmute shows the level again" has "$(last)" "Volume on|100%"
osd mic mute
check "osd: microphone muted" has "$(last)" "Microphone muted"
check "osd: the microphone has its own notification" has "$(last)" "quarkos-mic"
osd mic mute
check "osd: microphone on" has "$(last)" "Microphone on|Built-in Audio Analog Stereo"
osd brightness up
check "osd: brightness shows the level with a bar" has "$(last)" "Brightness|50%"
check "osd: brightness bar" has "$(last)" "int:value:50"
osd bogus > /dev/null 2>&1
check "osd: an unknown command is refused" [ "$?" = 2 ]


# with no runtime folder the dim state and the battery state do not go to /tmp
mkdir -p "${T}/noxdg/bin"
# no locker is installed here, so quarkos lock has to say that the screen is not locked
printf '#!/bin/sh\necho "$*" > "%s/notify.args"\n' "${T}/noxdg" > "${T}/noxdg/bin/notify-send"
chmod +x "${T}/noxdg/bin/notify-send"
env -u XDG_RUNTIME_DIR PATH="${T}/noxdg/bin:${PATH}" HOME="${T}/noxdg" QUARKOS_SHARE="${SF}/usr/share/quarkos" bash "${SF}/usr/libexec/quarkos/cmd/lock" > /dev/null 2> "${T}/noxdg/lock.err"
check "lock: a screen that did not lock is a failure" [ "$?" = 1 ]
check "lock: ... and it says so" has "$(cat "${T}/noxdg/lock.err")" "the screen is NOT locked"
check "lock: ... in a notification that stays" has "$(cat "${T}/noxdg/notify.args")" "--urgency=critical The screen is not locked"
echo 3000 > "${T}/bright"
dim_before="$(stat -c '%Y' /tmp/quarkos-dim 2>&1)"
env -u XDG_RUNTIME_DIR PATH="${T}/bin:${PATH}" QUARKOS_TEST_BRIGHT="${T}/bright" bash "${SF}/usr/libexec/quarkos/idle" dim
check "idle: with no runtime folder nothing is dimmed and nothing is written in /tmp" bash -c '[ "$(cat "$1/bright")" = 3000 ] && [ "$(stat -c "%Y" /tmp/quarkos-dim 2>&1)" = "$2" ]' _ "${T}" "${dim_before}"

BB="${T}/bat-noxdg"
mkdir -p "${BB}/ps/BAT0"
echo 5 > "${BB}/ps/BAT0/capacity"
echo Discharging > "${BB}/ps/BAT0/status"
printf '#!/bin/bash\necho "$*" >> "%s/log"\n' "${BB}" > "${BB}/notify"
chmod +x "${BB}/notify"
bat_before="$(stat -c '%Y' /tmp/quarkos-battery 2>&1)"
env -u XDG_RUNTIME_DIR -u QUARKOS_BATTERY_STATE QUARKOS_POWER_SUPPLY="${BB}/ps" NOTIFY="${BB}/notify" bash "${SF}/usr/libexec/quarkos/quarkos-battery-notify"
check "battery: with no place to remember what was told it says nothing and uses no file in /tmp" bash -c '[ ! -e "$1/log" ] && [ "$(stat -c "%Y" /tmp/quarkos-battery 2>&1)" = "$2" ]' _ "${BB}" "${bat_before}"

# quarkos-battery-notify: two urgent notifications per discharge
B="${T}/bat"
mkdir -p "${B}/ps/BAT0"
printf '#!/bin/bash\necho "$*" >> "%s/log"\n' "${B}" > "${B}/notify"
chmod +x "${B}/notify"
bat() { # bat CAPACITY STATUS
    echo "$1" > "${B}/ps/BAT0/capacity"
    echo "$2" > "${B}/ps/BAT0/status"
    QUARKOS_POWER_SUPPLY="${B}/ps" QUARKOS_BATTERY_STATE="${B}/state" NOTIFY="${B}/notify" bash "${SF}/usr/libexec/quarkos/quarkos-battery-notify"
}
bcount() { grep -c . "${B}/log" 2> /dev/null || echo 0; }
bat 50 Discharging
bat 16 Discharging
check "battery: nothing above 15 percent" [ "$(bcount)" = 0 ]
bat 15 Discharging
bat 14 Discharging
check "battery: low battery is told once" [ "$(bcount)" = 1 ]
check "battery: urgent, so it waits" has "$(cat "${B}/log")" "--urgency=critical"
check "battery: says to plug in the adapter" has "$(cat "${B}/log")" "Plug in the power adapter"
bat 7 Discharging
bat 6 Discharging
check "battery: almost empty is told once more" [ "$(bcount)" = 2 ]
check "battery: with the level" has "$(tail -n1 "${B}/log")" "Battery almost empty: 7%"
bat 8 Charging
bat 15 Discharging
check "battery: a new discharge starts fresh" [ "$(bcount)" = 3 ]
rm -f "${B}/log" "${B}/state"
bat 5 Discharging
check "battery: starting at 5 percent only the empty message, once" [ "$(bcount)" = 1 ]
bat 5 Discharging
check "battery: and not again" [ "$(bcount)" = 1 ]
rm -f "${B}/log" "${B}/state"
bat 10 Charging
bat 100 Full
check "battery: nothing while charging or full" [ "$(bcount)" = 0 ]
rm -rf "${B}/ps/BAT0"
QUARKOS_POWER_SUPPLY="${B}/ps" QUARKOS_BATTERY_STATE="${B}/state" NOTIFY="${B}/notify" bash "${SF}/usr/libexec/quarkos/quarkos-battery-notify"
check "battery: no battery, no notification, no error" [ "$?" = 0 ]


# quarkos-health-notify: secrets, vulnerabilities and the disk, told only when something changes
H="${T}/health"
mkdir -p "${H}"
printf '#!/bin/bash\nprintf "%%s|" "$@" >> "%s/log"; echo >> "%s/log"\n' "${H}" "${H}" > "${H}/notify"
printf '#!/bin/bash\necho "Avail"\necho " 23G"\n' > "${H}/df"
chmod +x "${H}/notify" "${H}/df"
health() { # health "state text"
    printf '%s\n' "$1" > "${H}/motd"
    QUARKOS_MOTD_STATE="${H}/motd" QUARKOS_HEALTH_STATE="${H}/mem" NOTIFY="${H}/notify" DF="${H}/df" bash "${SF}/usr/libexec/quarkos/quarkos-health-notify"
}
hcount() { grep -c . "${H}/log" 2> /dev/null || echo 0; }
health $'secrets_available=true\nsecrets_findings=0\ngrype_available=true\ngrype_critical=0\ngrype_high=0\ndisk_percent=40%'
check "health: a clean first run says nothing" [ "$(hcount)" = 0 ]
health $'secrets_available=pending\nsecrets_findings=0\ngrype_available=pending\ndisk_percent=40%'
check "health: scans that are not finished say nothing" [ "$(hcount)" = 0 ]
health $'secrets_available=true\nsecrets_findings=2\ngrype_available=true\ngrype_critical=0\ngrype_high=0\ndisk_percent=40%'
check "health: secrets found are told" has "$(tail -n1 "${H}/log")" "Secrets found in your files|2 findings, 2 new"
check "health: and are urgent" has "$(tail -n1 "${H}/log")" "--urgency=critical"
health $'secrets_available=true\nsecrets_findings=2\ngrype_available=true\ngrype_critical=0\ngrype_high=0\ndisk_percent=40%'
check "health: the same secrets are not told again" [ "$(hcount)" = 1 ]
health $'secrets_available=true\nsecrets_findings=3\ngrype_available=true\ngrype_critical=0\ngrype_high=0\ndisk_percent=40%'
check "health: one more is told as one new" has "$(tail -n1 "${H}/log")" "3 findings, 1 new"
health $'secrets_available=failed\nsecrets_findings=0\ngrype_available=true\ngrype_critical=0\ngrype_high=0\ndisk_percent=40%'
check "health: a failed scan is not a clean one" [ "$(hcount)" = 2 ]
health $'secrets_available=true\nsecrets_findings=1\ngrype_available=true\ngrype_critical=1\ngrype_high=4\ndisk_percent=40%'
check "health: vulnerabilities are told with the numbers" has "$(tail -n1 "${H}/log")" "1 critical, 4 high"
n="$(hcount)"
health $'secrets_available=true\nsecrets_findings=1\ngrype_available=true\ngrype_critical=1\ngrype_high=4\ndisk_percent=40%'
check "health: the same vulnerabilities are not told again" [ "$(hcount)" = "${n}" ]
health $'secrets_available=true\nsecrets_findings=1\ngrype_available=true\ngrype_critical=0\ngrype_high=0\ndisk_percent=40%'
check "health: a change to none is told once, as a normal notification" has "$(tail -n1 "${H}/log")" "No critical or high findings.|"
check "health: not urgent" has "$(tail -n1 "${H}/log")" "--urgency=normal"
health $'secrets_available=true\nsecrets_findings=1\ngrype_available=true\ngrype_critical=0\ngrype_high=0\ndisk_percent=91%'
check "health: 90 percent full is told, with the free space" has "$(tail -n1 "${H}/log")" "Disk 91% full|23G free"
n="$(hcount)"
health $'secrets_available=true\nsecrets_findings=1\ngrype_available=true\ngrype_critical=0\ngrype_high=0\ndisk_percent=92%'
check "health: not again at 92 percent" [ "$(hcount)" = "${n}" ]
health $'secrets_available=true\nsecrets_findings=1\ngrype_available=true\ngrype_critical=0\ngrype_high=0\ndisk_percent=96%'
check "health: 95 percent is urgent" has "$(tail -n1 "${H}/log")" "Disk almost full: 96%"
check "health: urgent urgency" has "$(tail -n1 "${H}/log")" "--urgency=critical"
health $'secrets_available=true\nsecrets_findings=1\ngrype_available=true\ngrype_critical=0\ngrype_high=0\ndisk_percent=80%'
health $'secrets_available=true\nsecrets_findings=1\ngrype_available=true\ngrype_critical=0\ngrype_high=0\ndisk_percent=91%'
check "health: after it fell below 85 percent it can be told again" has "$(tail -n1 "${H}/log")" "Disk 91% full"


# quarkos-wifi-notify: a fake nmcli whose monitor plays a list of states
F="${T}/wifi"
mkdir -p "${F}"
cat > "${F}/nmcli" << 'X'
#!/bin/bash
D=$(dirname "$0")
case "$1" in
    monitor)
        n=$(cat "$D/run" 2> /dev/null || echo 0); n=$((n + 1)); echo "$n" > "$D/run"
        f="$D/seq"; [ -f "$D/seq$n" ] && f="$D/seq$n"
        while read -r st; do echo "$st" > "$D/state"; echo event; sleep 1.5; done < "$f" ;;
    -t) echo "ethernet:unavailable:"; cat "$D/state" ;;
    -g) echo "${SSID_OVERRIDE:-ssid-of-$5}" ;;
esac
X
printf '#!/bin/bash\necho "$*" >> "%s/log"\n' "${F}" > "${F}/notify"
chmod +x "${F}/nmcli" "${F}/notify"
wifi() { # wifi QUIET START-STATE STATE...
    local q="$1" start="$2"
    shift 2
    rm -f "${F}/log" "${F}/run" "${F}"/seq?
    echo "${start}" > "${F}/state"
    printf '%s\n' "$@" > "${F}/seq"
    NMCLI="${F}/nmcli" NOTIFY="${F}/notify" QUARKOS_WIFI_QUIET="${q}" QUARKOS_WIFI_ONCE=1 timeout 30 bash "${SF}/usr/libexec/quarkos/quarkos-wifi-notify"
}
wcount() { grep -c . "${F}/log" 2> /dev/null || echo 0; }
wifi 60 "wifi:connected:Home" "wifi:connected:Home"
check "wifi: the network that is connected at the start is not news" [ "$(wcount)" = 0 ]
wifi 60 "wifi:connected:Home" "wifi:connected:Office"
check "wifi: joining another network is told, with its name" has "$(cat "${F}/log")" "Wi-Fi connected ssid-of-Office"
wifi 60 "wifi:connected:Office" "wifi:disconnected:" "wifi:connected:Office"
check "wifi: coming back to the same network within the quiet time is not told" [ "$(wcount)" = 0 ]
wifi 0 "wifi:connected:Office" "wifi:disconnected:" "wifi:connected:Office"
check "wifi: coming back after the quiet time is told" [ "$(wcount)" = 1 ]
wifi 60 "wifi:disconnected:" "wifi:connected:Home"
check "wifi: the first connection after none is told" [ "$(wcount)" = 1 ]
SSID_OVERRIDE="-evil" wifi 60 "wifi:connected:Home" "wifi:connected:Office"
check "wifi: a network name that starts with a dash comes after the end of the options" has "$(cat "${F}/log")" "-- Wi-Fi connected -evil"
# nmcli monitor ends and is started again: the network that is already connected is not told twice
rm -f "${F}/log" "${F}/run" "${F}"/seq?
echo "wifi:connected:Home" > "${F}/state"
echo "wifi:connected:Office" > "${F}/seq1"
echo "wifi:connected:Office" > "${F}/seq2"
NMCLI="${F}/nmcli" NOTIFY="${F}/notify" QUARKOS_WIFI_QUIET=0 QUARKOS_WIFI_RETRY=1 timeout 9 bash "${SF}/usr/libexec/quarkos/quarkos-wifi-notify" || true
check "wifi: a restart of nmcli monitor does not tell the connected network again" [ "$(wcount)" = 1 ]
check "wifi: ... and the monitor was started a second time" [ "$(cat "${F}/run")" -ge 2 ]
rm -f "${F}"/seq?
# Wi-Fi profiles come up by themselves, and the installer's live system can resolve names
check "wifi: NetworkManager autoconnects the saved profiles, not iwd" grep -qx 'wifi.iwd.autoconnect=false' "${SF}/usr/lib/NetworkManager/conf.d/41-quarkos-iwd.conf"
check "live: /etc/resolv.conf is NetworkManager's, not the masked resolver's" grep -qx 'L+ /etc/resolv.conf - - - - ../run/NetworkManager/resolv.conf' "${SF}/../installer/live/files/etc/tmpfiles.d/systemd-resolve.conf"

# usbguard-notify: only the outcome event counts, and the device name is never an option
U="${T}/usbn"
mkdir -p "${U}/bin"
printf '#!/bin/bash\nprintf "%%s\\n" "$@" > "%s/args"\n' "${U}" > "${U}/bin/notify-send"
chmod +x "${U}/bin/notify-send"
usbn() { rm -f "${U}/args"; PATH="${U}/bin:${PATH}" USBGUARD_IPC_SIGNAL="$1" USBGUARD_DEVICE_TARGET_NEW="$2" USBGUARD_DEVICE_ID=7 USBGUARD_DEVICE_RULE="block id 1234:abcd name \"$3\" hash x" bash "${SF}/usr/libexec/quarkos/usbguard-notify"; }
usbn Device.PolicyApplied block "-bad name"
check "usbguard-notify: a blocked device is told, after the end of the options" bash -c 'grep -qx -- "--" "$1/args" && grep -q "^USB device blocked$" "$1/args" && grep -q -- "-bad name (1234:abcd)" "$1/args"' _ "${U}"
usbn Device.Insert block "x"
check "usbguard-notify: an Insert event is not told" [ ! -e "${U}/args" ]
usbn Device.PolicyApplied allow "x"
check "usbguard-notify: an allowed device is not told" [ ! -e "${U}/args" ]


# quarkos screenshot: two shots in one second, Esc at slurp, and no focused window
SH="${T}/shot"
mkdir -p "${SH}/bin" "${SH}/home/inbox"
printf '#!/bin/sh\necho 2026-01-01_10-00-00\n' > "${SH}/bin/date"
printf '#!/bin/sh\nfor a in "$@"; do last="$a"; done\necho "$*" >> "%s/grim.log"\nprintf png > "$last"\n' "${SH}" > "${SH}/bin/grim"
printf '#!/bin/sh\n[ -e "%s/cancel" ] && exit 1\necho 1,2 3x4\n' "${SH}" > "${SH}/bin/slurp"
printf '#!/bin/sh\ncat > /dev/null\n' > "${SH}/bin/wl-copy"
printf '#!/bin/sh\nexit 0\n' > "${SH}/bin/notify-send"
printf '#!/bin/sh\nexit 1\n' > "${SH}/bin/xdg-user-dir"
printf '#!/bin/sh\necho "{}"\n' > "${SH}/bin/swaymsg"
printf '#!/bin/sh\ncat > /dev/null\n' > "${SH}/bin/jq"
chmod +x "${SH}"/bin/*
shot() { HOME="${SH}/home" PATH="${SH}/bin:${PATH}" bash "${SF}/usr/libexec/quarkos/cmd/screenshot" "$@" 2>&1; }
shot screen > /dev/null
shot screen > /dev/null
shot area > /dev/null
check "screenshot: two shots in the same second are two files" bash -c '[ "$(ls "$1" | wc -l)" = 3 ] && [ -e "$1/2026-01-01_10-00-00-2.png" ] && [ -e "$1/2026-01-01_10-00-00-3.png" ]' _ "${SH}/home/inbox/screenshots"
touch "${SH}/cancel"
: > "${SH}/grim.log"
shot area > "${SH}/out" 2>&1; rc=$?
check "screenshot: Esc at slurp takes nothing, says nothing and is not an error" bash -c '[ "$2" = 0 ] && [ ! -s "$1/out" ] && [ ! -s "$1/grim.log" ] && [ "$(ls "$1/home/inbox/screenshots" | wc -l)" = 3 ]' _ "${SH}" "${rc}"
rm "${SH}/cancel"
shot window > "${SH}/out" 2>&1; rc=$?
check "screenshot: a window shot with no focused window says so" bash -c '[ "$2" = 1 ] && grep -q "no window has the focus" "$1/out"' _ "${SH}" "${rc}"

# small structural facts of the code: a private key is born private, and the recipes stage notes a
# program that does not answer
check "gen-brave: the signing key is created with mode 0600, not chmod-ed after" bash -c 'grep -q "os.O_EXCL, 0o600" "$1" && ! grep -q "os.chmod(key" "$1"' _ "${SF}/../design/gen-brave.py"
check "recipes stage: a program that does not answer --version is noted" grep -qF 'if out=$(timeout 20 "$bin" --version' "${SF}/../ci/stages/recipes.sh"

check "design: oklch.py is the colour maths and nothing of the old palette" bash -c 'cd "$1/design" && python3 -c "import oklch; assert callable(oklch.lch) and callable(oklch.fit) and callable(oklch.cr); assert not hasattr(oklch, \"HUES\") and not hasattr(oklch, \"build\")" && [ ! -e earth.py ]' _ "${SF}/.."
# installer/flash.sh: writes the installer ISO to a stick only when the device is a safe target
F="${T}/flash"
mkdir -p "${F}/bin"
printf 'iso-bytes-iso-bytes' > "${F}/q.iso"
printf 'dev' > "${F}/stick"
for n in dd sudo run0; do printf '#!/bin/sh\nprintf "%%s %%s\\n" "$(basename "$0")" "$*" >> "%s/calls"\n' "${F}" > "${F}/bin/${n}"; done
printf '#!/bin/sh\ncase "$*" in *MOUNTPOINTS*) cat "%s/mounted" 2>/dev/null ;; *PKNAME*) echo sda ;; *"-bdno SIZE"*) cat "%s/size" ;; *) echo "sdz 1G Test usb" ;; esac\n' "${F}" "${F}" > "${F}/bin/lsblk"
printf '#!/bin/sh\necho /dev/sda1\n' > "${F}/bin/findmnt"
# blockdev opens the device, so for a person who is not root it fails
printf '#!/bin/sh\necho "blockdev: Permission denied" >&2\nexit 1\n' > "${F}/bin/blockdev"
chmod +x "${F}"/bin/*
flash() { # flash ANSWER ARGS... -> the output and the status of flash.sh
    local answer="$1"
    shift
    printf '%s\n' "${answer}" | PATH="${F}/bin:${PATH}" QUARKOS_FLASH_TEST=1 bash installer/flash.sh "$@" 2>&1
    echo "rc=$?"
}
echo 1000 > "${F}/size"
: > "${F}/calls"
out="$(flash "${F}/stick" --iso "${F}/q.iso" "${F}/stick")"
check "flash: a confirmed write runs dd on the device with fsync" has "$(cat "${F}/calls")" "dd if=${F}/q.iso of=${F}/stick bs=4M conv=fsync"
check "flash: and ends well" has "${out}" "rc=0"
# a fake id that is not root, and no sudo, as on quarkos
mkdir -p "${F}/user"
printf '#!/bin/sh\necho 1000\n' > "${F}/user/id"
chmod +x "${F}/user/id"
: > "${F}/calls"
out="$(PATH="${F}/user:${PATH}" QUARKOS_SUDO=no-such-sudo flash "${F}/stick" --iso "${F}/q.iso" "${F}/stick")"
check "flash: where there is no sudo, run0 writes" has "$(cat "${F}/calls")" "run0 dd if=${F}/q.iso of=${F}/stick"
: > "${F}/calls"
out="$(flash "wrong" --iso "${F}/q.iso" "${F}/stick")"
check "flash: a wrong confirmation writes nothing" [ ! -s "${F}/calls" ]
check "flash: and says so" has "${out}" "not confirmed"
echo 5 > "${F}/size"
out="$(flash "${F}/stick" --iso "${F}/q.iso" "${F}/stick")"
check "flash: a stick smaller than the ISO is refused" has "${out}" "smaller than the ISO"
echo 1000 > "${F}/size"
echo "/media/stick" > "${F}/mounted"
out="$(flash "${F}/stick" --iso "${F}/q.iso" "${F}/stick")"
check "flash: a mounted device is refused" has "${out}" "mounted file system"
# the signature of the installer image: checked with the key of the channel when cosign is there
rm -f "${F}/mounted"
printf '%s\n' '#!/bin/sh' 'case "$1" in' \
    '  pull) echo "podman pull $2" >> "$(dirname "$0")/../calls" ;;' \
    '  create) echo ctr ;;' \
    '  cp) case "$2" in *.sha256) (cd "$(dirname "$0")/.." && sha256sum q.iso | sed "s| q.iso| quarkos-installer.iso|" > "$3") ;; *) cp "$(dirname "$0")/../q.iso" "$3" ;; esac ;;' \
    '  rm) ;;' 'esac' > "${F}/bin/podman"
printf '%s\n' '#!/bin/sh' 'echo "cosign $*" >> "$(dirname "$0")/../calls"' \
    'key=""; while [ $# -gt 0 ]; do [ "$1" = --key ] && key="$2"; shift; done' \
    'cp "$key" "$(dirname "$0")/../usedkey"' '[ -e "$(dirname "$0")/../badsig" ] && exit 1' 'exit 0' > "${F}/bin/cosign"
chmod +x "${F}/bin/podman" "${F}/bin/cosign"
: > "${F}/calls"
out="$(flash "${F}/stick" "${F}/stick")"
check "flash: a pulled image is checked with cosign and the stable key" bash -c 'grep -q "^cosign verify --key .* --insecure-ignore-tlog=true ghcr.io/htcosta/quarkos-installer:stable$" "$1/calls" && cmp -s "$1/usedkey" "$2"' _ "${F}" "${SF}/etc/pki/containers/quarkos-cosign.pub"
check "flash: and then written" has "$(cat "${F}/calls")" "dd if="
: > "${F}/calls"
out="$(flash "${F}/stick" --image ghcr.io/htcosta/quarkos-installer:testing "${F}/stick")"
check "flash: a reference that ends in :testing is checked with the testing key" cmp -s "${F}/usedkey" "${SF}/etc/pki/containers/quarkos-cosign-testing.pub"
: > "${F}/calls"
touch "${F}/badsig"
out="$(flash "${F}/stick" "${F}/stick")"
check "flash: a signature that is not valid writes nothing" bash -c '! grep -q "dd if=" "$1/calls"' _ "${F}"
check "flash: and says so" has "${out}" "signature of ghcr.io/htcosta/quarkos-installer:stable is not valid"
rm -f "${F}/badsig"
: > "${F}/calls"
out="$(QUARKOS_COSIGN=no-such-cosign flash "${F}/stick" "${F}/stick")"
check "flash: without cosign it says the signature was not checked, and goes on" bash -c 'grep -q "signature was NOT checked" <<< "$1" && grep -q "dd if=" "$2/calls"' _ "${out}" "${F}"
rm -f "${F}/mounted"
out="$(flash "/dev/sda" --iso "${F}/q.iso" /dev/sda)"
check "flash: the disk of the running system is refused" has "${out}" "holds the running system"
out="$(flash "x" --iso "${F}/q.iso")"
check "flash: no device is an error, not a guess" has "${out}" "name the device"

# quarkos workspace: the name goes after the number, and nothing odd reaches the sway command
# (a fake swaymsg that lists one focused workspace and records the commands)
RW="${T}/rename"
mkdir -p "${RW}/bin"
cat > "${RW}/bin/swaymsg" << 'X'
#!/bin/sh
case "$*" in
    *get_workspaces*) cat "${QUARKOS_TEST_WS}" ;;
    rename*) printf '%s\n' "$*" >> "${QUARKOS_TEST_CALLS}" ;;
esac
X
chmod +x "${RW}/bin/swaymsg"
rn() { # rn CURRENT-NAME NEW-NAME: prints the commands that were sent to sway
    printf '[{"num":3,"name":"%s","focused":true},{"num":1,"name":"1","focused":false}]\n' "$1" > "${RW}/ws.json"
    : > "${RW}/calls"
    QUARKOS_TEST_WS="${RW}/ws.json" QUARKOS_TEST_CALLS="${RW}/calls" PATH="${RW}/bin:${PATH}" \
        "${SF}/usr/libexec/quarkos/cmd/workspace" "$2" > /dev/null 2>&1
    cat "${RW}/calls"
}
check "workspace-rename: the number stays in front" [ "$(rn 3 mail)" = 'rename workspace to "3: mail"' ]
check "workspace-rename: a name replaces the old one" [ "$(rn "3: mail" chat)" = 'rename workspace to "3: chat"' ]
check "workspace-rename: an empty name goes back to the number" [ "$(rn "3: mail" "")" = 'rename workspace to "3"' ]
check "workspace-rename: the same name sends nothing" [ -z "$(rn "3: mail" mail)" ]
check "workspace-rename: quotes, semicolons and commas are dropped" [ "$(rn 3 'a "b"; c, d\x')" = 'rename workspace to "3: a b c dx"' ]
check "workspace-rename: spaces around the name are cut" [ "$(rn 3 '   x   ')" = 'rename workspace to "3: x"' ]
check "workspace-rename: a name is cut to 24 characters" [ "$(rn 3 abcdefghijklmnopqrstuvwxyz0123)" = 'rename workspace to "3: abcdefghijklmnopqrstuvwx"' ]
printf '' > "${RW}/ws.json"
check "workspace-rename: no sway session is an error" bash -c '! QUARKOS_TEST_WS='"${RW}"'/ws.json PATH="'"${RW}"'/bin:${PATH}" "'"${SF}"'/usr/libexec/quarkos/cmd/workspace" x'
check "sway config: Super+Shift+r renames the workspace" grep -q 'bindsym $mod+Shift+r exec quarkos workspace' "${SF}/usr/share/quarkos/sway/config"
check "sway config: Super+3 goes by number, so a named workspace is still found" grep -q 'bindsym $mod+3 workspace number 3' "${SF}/usr/share/quarkos/sway/config"
popup_id=$(sed -n 's/^for_window \[app_id="\(\^brave-\[a-p\][^"]*\)"\] floating enable.*/\1/p' "${SF}/usr/share/quarkos/sway/config" | head -1)
check "sway config: an extension's own window (Bitwarden popped out) floats" bash -c '[ -n "$1" ] && echo brave-nngceckbapebfimnlniiiahkandclblb-Default | grep -qE -- "$1"' _ "${popup_id}"
check "sway config: the browser window and the viewer do not match the extension rule" bash -c '! printf "%s\n" brave-origin brave-__usr_share_quarkos_viewer_index.html-Default | grep -qE -- "$1"' _ "${popup_id}"
meet_title=$(sed -n 's/^for_window \[app_id="^brave-origin\$" title="\([^"]*\)"\] floating enable.*/\1/p' "${SF}/usr/share/quarkos/sway/config")
check "sway config: Meet's small call window floats" bash -c '[ -n "$1" ] && echo "Meet - abc-defg-hij" | grep -qE -- "$1"' _ "${meet_title}"
check "sway config: a browser window that shows a Meet call stays tiled" bash -c '! echo "Meet - abc-defg-hij - Brave Origin" | grep -qE -- "$1"' _ "${meet_title}"
teams_title=$(sed -n 's/^for_window \[app_id="^brave-origin\$" title="\([^"]*Teams\$\)"\] floating enable.*/\1/p' "${SF}/usr/share/quarkos/sway/config")
check "sway config: Teams' small call window floats" bash -c '[ -n "$1" ] && echo "Chat | Echo | Microsoft Teams" | grep -qE -- "$1"' _ "${teams_title}"
check "sway config: a browser window that shows Teams stays tiled" bash -c '! echo "Chat | Echo | Microsoft Teams - Brave Origin" | grep -qE -- "$1"' _ "${teams_title}"
check "sway config: the rename window floats" grep -q 'app_id="quarkos-prompt"] floating enable' "${SF}/usr/share/quarkos/sway/config"

# A scratch machine for the theme scripts: /etc/quarkos and /usr/share/quarkos in a folder, with two
# themes (empty pictures), a fake id so that the steps that need root can run, and a fake gsettings
TH="${T}/theme"
mkdir -p "${TH}/etc" "${TH}/share/themes" "${TH}/bin" "${TH}/home"
cp "${SF}/usr/share/quarkos/theme-lib.sh" "${TH}/share/theme-lib.sh"
cp "${SF}/usr/share/quarkos/ui.sh" "${SF}/usr/share/quarkos/ui.py" "${SF}/usr/share/quarkos/kv.sh" "${TH}/share/"
for t in iris signal; do
    d="${TH}/share/themes/${t}"
    mkdir -p "${d}/wallpapers" "${d}/dark/gtk" "${d}/light/gtk"
    printf '{"name": "%s"}\n' "${t}" > "${d}/tokens.json"
    printf 'name = "%s"\nwallpaper = "haze"\n' "${t}" > "${d}/theme.toml"
    printf '! quarkos brave search begin (written by quarkos theme, do not edit between the lines)\nrule-%s\n! quarkos brave search end\n' "${t}" > "${d}/brave-search.filters"
    for n in haze silk; do : > "${d}/wallpapers/${n}-dark.png"; : > "${d}/wallpapers/${n}-light.png"; done
    for m in dark light; do
        for f in sway-colors.conf waybar.css mako.conf gtklock.css alacritty.toml sofka-skin.toml btop.theme helix.toml atuin.toml starship.toml brave-policy.json; do
            printf '%s %s\n' "${t}" "${m}" > "${d}/${m}/${f}"
        done
    done
done
# the helper that switches Brave's policy as root, in the scratch folder
mkdir -p "${TH}/libexec"
printf '#!/bin/sh\necho "brave-theme $*" >> "${QUARKOS_TEST_LOG:-/dev/null}"\n' > "${TH}/libexec/brave-theme"
chmod +x "${TH}/libexec/brave-theme"
printf '#!/bin/sh\necho 0\n' > "${TH}/bin/id"
printf '#!/bin/sh\ncase "$1" in get) echo "${QUARKOS_TEST_SCHEME:-'"'"'prefer-dark'"'"'}" ;; esac\n' > "${TH}/bin/gsettings"
printf '#!/bin/sh\nexit 1\n' > "${TH}/bin/pgrep"
chmod +x "${TH}/bin/id" "${TH}/bin/gsettings" "${TH}/bin/pgrep"
th() { # th NAME ARGS...: a program of libexec/quarkos/cmd on the scratch machine, as root
    local s="$1"
    shift
    QUARKOS_ETC="${TH}/etc" QUARKOS_SHARE="${TH}/share" QUARKOS_RUN_DIR="${QTEST_RUN_DIR-${TH}/run}" HOME="${TH}/home" PATH="${QTEST_PREPATH:-}${TH}/bin:${PATH}" \
        QUARKOS_LIBEXEC="${TH}/libexec" QUARKOS_BRAVE_POLICY="${TH}/brave-live.json" \
        LC_ALL=C QUARKOS_UI_COLOR="${QTEST_COLOR:-0}" NO_COLOR=1 ${QTEST_WRAP:-} "${SF}/usr/libexec/quarkos/cmd/${s}" "$@" 2>&1
}
# the same, but as a user who is not root, with a run0 that records how it was called and then runs
# the command as root (the fake id of ${TH}/bin)
mkdir -p "${TH}/user"
printf '#!/bin/sh\necho 1000\n' > "${TH}/user/id"
cat > "${TH}/user/run0" << 'X'
#!/bin/sh
# the log has the unit without its number (tests name the unit of a program); .raw has it as it was
echo "$*" >> "${QUARKOS_TEST_RUN0}.raw"
echo "$*" | sed -E 's/(--unit=quarkos-run-[a-z0-9]+)-[0-9a-f]{8} /\1 /' >> "${QUARKOS_TEST_RUN0}"
while [ $# -gt 0 ]; do case "$1" in --*) shift ;; *) break ;; esac; done
PATH="${QUARKOS_TEST_ROOTBIN}:${PATH}" exec "$@"
X
chmod +x "${TH}/user/id" "${TH}/user/run0"
# runs a program under a pseudo terminal (QTEST_WRAP=...), for the steps that ask only with one
cat > "${TH}/ptyrun.py" << 'X'
import os, pty, sys
sys.exit(os.waitstatus_to_exitcode(pty.spawn(sys.argv[1:])))
X
thu() { # thu NAME ARGS...: th as a user, the calls of run0 go to ${TH}/run0.log
    local s="$1"
    shift
    QUARKOS_TEST_RUN0="${TH}/run0.log" QUARKOS_TEST_ROOTBIN="${TH}/bin" QTEST_PREPATH="${TH}/user:" th "${s}" "$@"
}

# quarkos theme wallpaper: the two links name the dark and the light picture of one wallpaper of
# the theme in use
check "wallpaper: with no setting the wallpaper is the theme's own" bash -c '. "'"${TH}"'/share/theme-lib.sh"; QUARKOS_ETC="'"${TH}"'/etc" QUARKOS_SHARE="'"${TH}"'/share"; link_wallpaper | grep -qx haze'
check "wallpaper: the dark link names the dark picture" [ "$(readlink "${TH}/etc/background/dark.png")" = "${TH}/share/themes/iris/wallpapers/haze-dark.png" ]
check "wallpaper: the light link names the light picture" [ "$(readlink "${TH}/etc/background/light.png")" = "${TH}/share/themes/iris/wallpapers/haze-light.png" ]
th wallpaper set silk > /dev/null
check "wallpaper: set links the dark picture for the dark theme" [ "$(readlink "${TH}/etc/background/dark.png")" = "${TH}/share/themes/iris/wallpapers/silk-dark.png" ]
check "wallpaper: and the light picture for the light theme" [ "$(readlink "${TH}/etc/background/light.png")" = "${TH}/share/themes/iris/wallpapers/silk-light.png" ]
check "wallpaper: the choice is in theme.conf" grep -qx 'wallpaper=silk' "${TH}/etc/theme.conf"
check "wallpaper: current is the name" [ "$(th wallpaper current)" = "silk" ]
check "wallpaper: list marks the current one" has "$(th wallpaper list)" "* silk"
check "wallpaper: list names the other one without a mark" has "$(th wallpaper list)" "  haze"
check "wallpaper: an unknown name is refused" has "$(th wallpaper set nosuch)" "no wallpaper named"
check "wallpaper: the refused one changed nothing" [ "$(th wallpaper current)" = "silk" ]
check "wallpaper: --help is the usage, not the whole header" hasnt "$(th wallpaper --help)" "Every wallpaper is a pair"
check "wallpaper: --help reads as quarkos theme wallpaper" has "$(th wallpaper --help)" "quarkos theme wallpaper"
check "wallpaper: --help has the examples" has "$(th wallpaper --help)" "quarkos theme wallpaper set silk"
check "wallpaper: list is exactly the marked lines, for scripts" bash -c '[ "$(cat)" = "  haze
* silk" ]' <<< "$(th wallpaper list)"
check "wallpaper: with no word it is the list" [ "$(th wallpaper)" = "$(th wallpaper list)" ]
check "wallpaper: set starts with the title and the theme" bash -c '[[ "$(head -n1)" == "quarkos theme wallpaper "*" iris" ]]' <<< "$(th wallpaper set silk)"
check "wallpaper: set says what it did" has "$(th wallpaper set silk)" "ok wallpaper     silk"
th wallpaper set > /dev/null; wrc=$?
check "wallpaper: set with no name is a usage error, status 2" [ "${wrc}" = 2 ]
check "wallpaper: a word it does not know is a usage error" has "$(th wallpaper nosuch)" "quarkos theme wallpaper has no verb 'nosuch'"
check "wallpaper: forced colour draws the glyph in green" has "$(QTEST_COLOR=1 th wallpaper set silk)" $'\033[32m'
: > "${TH}/run0.log"
thu wallpaper set haze > "${TH}/out.txt"
check "wallpaper: as a user the link step runs through run0, in the unit of the program" grep -qxF -- '--unit=quarkos-run-wallpaper --background= '"$(readlink -f "${SF}")"'/usr/libexec/quarkos/cmd/wallpaper _link haze' "${TH}/run0.log"
check "wallpaper: and run0 is asked for once" [ "$(wc -l < "${TH}/run0.log")" = 1 ]
check "wallpaper: the one line before the password is muted text, once" [ "$(grep -c 'asks for the administrator password' "${TH}/out.txt")" = 1 ]
check "wallpaper: the choice reached the link" [ "$(readlink "${TH}/etc/background/dark.png")" = "${TH}/share/themes/iris/wallpapers/haze-dark.png" ]
: > "${TH}/run0.log"
thu wallpaper list > /dev/null; thu wallpaper current > /dev/null; thu wallpaper set nosuch > /dev/null
check "wallpaper: reading, and a refused name, never ask for the password" [ ! -s "${TH}/run0.log" ]
th wallpaper set silk > /dev/null

# quarkos theme: the list, the setting, the wallpaper that follows it and what it refuses
check "theme: list names the themes and marks the one in use" bash -c '[ "$(cat)" = "* iris
  signal" ]' <<< "$(th theme list)"
check "theme: current is the name" [ "$(th theme current)" = "iris" ]
check "theme: path is the folder" [ "$(th theme path signal)" = "${TH}/share/themes/signal" ]
check "theme: an unknown theme is refused" has "$(th theme set nosuch)" "no theme named"
th theme set signal > /dev/null
check "theme: set writes the setting" grep -qx 'theme=signal' "${TH}/etc/theme.conf"
check "theme: and the wallpaper stays the one chosen, in the colours of the new theme" [ "$(readlink "${TH}/etc/background/dark.png")" = "${TH}/share/themes/signal/wallpapers/silk-dark.png" ]
check "theme: current follows" [ "$(th theme current)" = "signal" ]
check "theme: set also asked for the other setting to be kept" grep -qx 'wallpaper=silk' "${TH}/etc/theme.conf"
check "theme: the theme in use cannot be removed" has "$(th theme remove signal)" "cannot be removed"
check "theme: set makes the login screen follow the variant (dark here)" grep -qx 'login=dark' "${TH}/etc/theme.conf"
th theme set signal --variant light > /dev/null
check "theme: and the light variant makes it light" grep -qx 'login=light' "${TH}/etc/theme.conf"
th theme set signal --variant dark > /dev/null
check "theme: there is no verb for the login screen alone" has "$(th theme login light)" "quarkos theme has no verb 'login'"
setlogin() { # setlogin dark|light: set login= of the scratch machine
    { grep -v '^login=' "${TH}/etc/theme.conf" || true; printf 'login=%s\n' "$1"; } > "${TH}/etc/theme.conf.new"
    mv "${TH}/etc/theme.conf.new" "${TH}/etc/theme.conf"
}
check "theme: the list is plain, one marked line, for scripts" bash -c '[ "$(cat)" = "  iris
* signal" ]' <<< "$(th theme list)"
check "theme: with no word it is the list" [ "$(th theme)" = "$(th theme list)" ]
th theme set > /dev/null; trc=$?
check "theme: set with no name is a usage error, status 2" [ "${trc}" = 2 ]
check "theme: a word it does not know is a usage error" has "$(th theme nosuch)" "quarkos theme has no verb 'nosuch'"
check "theme: --variant needs dark, light or toggle" has "$(th theme --variant blue)" "usage: quarkos theme --variant"
check "theme: --help reads as quarkos theme" has "$(th theme --help)" "quarkos theme"
check "theme: --help lists wallpaper as a verb" has "$(th theme --help)" "wallpaper"
check "theme: --help has the examples" has "$(th theme --help)" "quarkos theme --variant toggle"
check "theme: --help is the usage, not the whole header" hasnt "$(th theme --help)" "A theme is a small file"
check "theme: --help fits 64 columns" bash -c '! awk "length > 64 { bad = 1 } END { exit !bad }"' <<< "$(COLUMNS=64 th theme --help)"
check "wallpaper: --help fits 64 columns" bash -c '! awk "length > 64 { bad = 1 } END { exit !bad }"' <<< "$(COLUMNS=64 th wallpaper --help)"

# ui_run_root: as root it only runs the command, as a user it says why once and goes through run0
check "ui_run_root: as root it runs the command, with no note" bash -c '. "$1/share/ui.sh"; [ "$(PATH="$1/bin:$PATH" ui_run_root x echo hi)" = hi ]' _ "${TH}"
: > "${TH}/run0.log"
rootout=$(QUARKOS_TEST_RUN0="${TH}/run0.log" QUARKOS_TEST_ROOTBIN="${TH}/bin" NO_COLOR=1 PATH="${TH}/user:${PATH}" bash -c '. "$1/share/ui.sh"; ui_run_root nm echo hi' _ "${TH}")
check "ui_run_root: as a user it says why, once, then runs the command" [ "${rootout}" = "this changes the system: it asks for the administrator password
hi" ]
check "ui_run_root: through run0, in a unit named after the program" [ "$(cat "${TH}/run0.log")" = "--unit=quarkos-run-nm --background= echo hi" ]
check "ui_run_root: the unit has a number of its own, 8 hex digits" grep -qE '^--unit=quarkos-run-nm-[0-9a-f]{8} --background= echo hi$' "${TH}/run0.log.raw"
: > "${TH}/run0.log.raw"
for _ in 1 2 3 4 5 6; do
    QUARKOS_TEST_RUN0="${TH}/run0.log" QUARKOS_TEST_ROOTBIN="${TH}/bin" NO_COLOR=1 PATH="${TH}/user:${PATH}" bash -c '. "$1/share/ui.sh"; ui_run_root nm true' _ "${TH}" > /dev/null
done
check "ui_run_root: two elevations of the same program never meet the same unit name" [ "$(sort -u "${TH}/run0.log.raw" | wc -l)" = 6 ]
check "ui_run_root: its status is the command's" bash -c '. "$1/share/ui.sh"; PATH="$1/user:$PATH" QUARKOS_TEST_RUN0=/dev/null QUARKOS_TEST_ROOTBIN="$1/bin" ui_run_root nm false > /dev/null; [ "$?" = 1 ]' _ "${TH}"

# set: the steps, one line each (the login screen follows the variant)
: > "${TH}/log.txt"
setout=$(QUARKOS_TEST_LOG="${TH}/log.txt" th theme set iris --variant dark)
check "theme: set starts with the title" bash -c '[[ "$(head -n1)" == "quarkos theme "*" iris" ]]' <<< "${setout}"
check "theme: set says the theme and the variant" has "${setout}" "ok theme         iris, dark"
check "theme: set says the wallpaper that follows" has "${setout}" "ok wallpaper     silk, in the colours of iris"
check "theme: set says Brave was switched" has "${setout}" "ok Brave         theme extension switched"
check "theme: set says the terminals follow" has "${setout}" "ok terminals     open windows recoloured"
check "theme: set says the login screen follows" has "${setout}" "ok login screen  dark"
check "theme: set has nothing left to do, so no next block" hasnt "${setout}" "next"
check "theme: set leaves the boot menu alone, it has no theme" hasnt "${setout}" "boot menu"
check "theme: and does not run the boot menu helper" bash -c '! grep -q grub "$1"' _ "${TH}/log.txt"
check "theme: and Brave's, for the variant that was asked for" grep -qx 'brave-theme dark' "${TH}/log.txt"
check "theme: the light variant says the login screen is light" has "$(th theme set iris --variant light)" "ok login screen  light"
check "theme: set with a wrong variant is a usage error" has "$(th theme set iris --variant blue)" "usage: quarkos theme set"
check "theme: set with an unknown theme says how to list them" has "$(th theme set nosuch)" "quarkos theme list"
check "theme: forced colour draws the glyph in green" has "$(QTEST_COLOR=1 th theme set iris --variant light)" $'\033[32m'
th theme set signal --variant dark > /dev/null

# a user who is not root: the steps that write system state go through run0, once per command, in
# the unit of the program, after one muted line
: > "${TH}/run0.log"; : > "${TH}/log.txt"
setout=$(QUARKOS_TEST_LOG="${TH}/log.txt" thu theme set iris --variant dark)
check "theme: as a user, set calls run0 once" [ "$(wc -l < "${TH}/run0.log")" = 1 ]
check "theme: in the unit quarkos-run-theme" grep -qF -- '--unit=quarkos-run-theme --background= ' "${TH}/run0.log"
check "theme: for the internal step _set" grep -qF -- ' _set iris dark' "${TH}/run0.log"
check "theme: the muted line is printed once" [ "$(grep -c 'asks for the administrator password' <<< "${setout}")" = 1 ]
check "theme: Brave was switched in the same run, with no second password" grep -qx 'brave-theme dark' "${TH}/log.txt"
check "theme: the steps still print as a user" has "${setout}" "ok theme         iris, dark"
: > "${TH}/run0.log"
thu theme list > /dev/null; thu theme current > /dev/null; thu theme path > /dev/null; thu theme --variant > /dev/null
thu theme set nosuch > /dev/null; thu theme set iris --variant blue > /dev/null; thu theme remove iris > /dev/null
check "theme: reading verbs and refused commands never ask for the password" [ ! -s "${TH}/run0.log" ]
check "theme: set as a user also writes the login screen, in that one run" grep -qx 'login=dark' "${TH}/etc/theme.conf"
th theme set signal > /dev/null
setlogin light

# The boot menu helper: the same neutral files whatever the theme and the look, written on /boot
# and not touching what else custom.cfg holds. A scratch /boot and a scratch image root.
GB="${T}/grub"
mkdir -p "${GB}/boot/grub2" "${GB}/root/usr/share/quarkos/boot/grub" "${GB}/root/etc/quarkos"
for f in theme.txt wordmark.png select_w.png; do printf 'boot %s\n' "${f}" > "${GB}/root/usr/share/quarkos/boot/grub/${f}"; done
printf '# my own line\nset timeout=3\n' > "${GB}/boot/grub2/custom.cfg"
printf 'theme=signal\nlogin=light\n' > "${GB}/root/etc/quarkos/theme.conf"
mkdir -p "${GB}/boot/grub2/themes/quarkos"; printf 'old\n' > "${GB}/boot/grub2/themes/quarkos/leftover.png"
check "grub theme: the helper runs" sh "${SF}/usr/libexec/quarkos/quarkos-grub-theme" "${GB}/boot" "${GB}/root"
check "grub theme: the files are the neutral ones of the image" grep -qx 'boot theme.txt' "${GB}/boot/grub2/themes/quarkos/theme.txt"
check "grub theme: a theme and a light look change nothing (signal, light)" [ "$(cat "${GB}/boot/grub2/themes/quarkos/wordmark.png")" = "boot wordmark.png" ]
check "grub theme: a piece of an older theme is removed" [ ! -e "${GB}/boot/grub2/themes/quarkos/leftover.png" ]
check "grub theme: custom.cfg keeps the lines that are not ours" grep -qx 'set timeout=3' "${GB}/boot/grub2/custom.cfg"
check "grub theme: and has the theme block" grep -q 'set theme=\$prefix/themes/quarkos/theme.txt' "${GB}/boot/grub2/custom.cfg"
cp "${GB}/boot/grub2/custom.cfg" "${GB}/first.cfg"
printf 'theme=iris\nlogin=dark\n' > "${GB}/root/etc/quarkos/theme.conf"
sh "${SF}/usr/libexec/quarkos/quarkos-grub-theme" "${GB}/boot" "${GB}/root"
check "grub theme: a second run, with another theme, changes nothing" cmp -s "${GB}/first.cfg" "${GB}/boot/grub2/custom.cfg"
check "grub theme: an image without the boot files is left alone" sh -c 'rm -rf "$1/root/usr/share/quarkos/boot" && sh "$2" "$1/boot" "$1/root"' _ "${GB}" "${SF}/usr/libexec/quarkos/quarkos-grub-theme"

# the variant: the same lines, Brave's step last. With no terminal there is no prompt: Brave keeps
# its other theme and the command says how to change it
varout=$(th theme --variant dark)
check "theme: --variant starts with the title" bash -c '[[ "$(head -n1)" == "quarkos theme "*" signal" ]]' <<< "${varout}"
check "theme: --variant says the theme and the variant" has "${varout}" "ok theme         signal, dark"
check "theme: --variant says the terminals follow" has "${varout}" "ok terminals     open windows recoloured"
check "theme: --variant says which picture follows" has "${varout}" "ok wallpaper     silk, the dark picture"
check "theme: --variant without a terminal leaves Brave in its other theme" has "${varout}" "! Brave         keeps its other theme"
check "theme: and says how to switch it" has "${varout}" "quarkos theme sync"
check "theme: --variant without a terminal leaves the login screen as it was" has "${varout}" "! login screen  stays light"
check "theme: --variant toggle from dark goes to light" has "$(th theme --variant toggle)" "ok theme         signal, light"
check "theme: toggle from light goes to dark" has "$(QUARKOS_TEST_SCHEME=default th theme --variant toggle)" "ok theme         signal, dark"
check "theme: toggle prints the same shape as --variant dark" bash -c '[ "$(cat | sed 1d | wc -l)" = "$(echo "$1" | sed 1d | wc -l)" ]' <<< "$(QUARKOS_TEST_SCHEME=default th theme --variant toggle)" _ "${varout}"
setlogin dark
cp "${TH}/share/themes/signal/dark/brave-policy.json" "${TH}/brave-live.json"
quietout=$(th theme --variant dark)
check "theme: Brave already in the variant is a quiet line, no prompt" has "${quietout}" "- Brave         already in the dark theme"
check "theme: and so is the login screen" has "${quietout}" "- login screen  already dark"
rm -f "${TH}/brave-live.json"
setlogin light
check "theme: sync is a verb of its own" has "$(th theme sync)" "Brave"
check "theme: forced colour draws the next block's command in bold" has "$(QTEST_COLOR=1 th theme --variant dark)" $'\033[1mquarkos theme sync'
# with a terminal the password is asked, once, in the unit of the program
: > "${TH}/run0.log"
ptyout=$(QTEST_WRAP="python3 ${TH}/ptyrun.py" thu theme --variant dark < /dev/null)
check "theme: with a terminal Brave's step goes through run0, once" [ "$(wc -l < "${TH}/run0.log")" = 1 ]
check "theme: in the unit of the program, for the internal step _variant" grep -qF -- "--unit=quarkos-run-theme --background= ${SF}/usr/libexec/quarkos/cmd/theme _variant dark" "${TH}/run0.log"
check "theme: and says the login screen and Brave switched" has "${ptyout}" "ok login screen  dark"
check "theme: Brave too" has "${ptyout}" "ok Brave         theme extension switched"
check "theme: the login screen is dark now" grep -qx 'login=dark' "${TH}/etc/theme.conf"
check "theme: after one muted line" [ "$(grep -c 'asks for the administrator password' <<< "${ptyout}")" = 1 ]
th theme --variant dark > /dev/null

# the Brave Search colours: the block of the theme goes into the custom filters of the profile
BSD="${TH}/home/.config/BraveSoftware/Brave-Origin"
mkdir -p "${BSD}"
printf '{"brave":{"origin":{"free_tier_accepted":true},"ad_block":{"custom_filters":"my own rule\\n"}}}' > "${BSD}/Local State"
bsf() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["brave"]["ad_block"]["custom_filters"], end="")' "${BSD}/Local State"; }
th theme set iris > /dev/null
check "search: the block of the theme is written" has "$(bsf)" "rule-iris"
check "search: the rule you added is still there" has "$(bsf)" "my own rule"
check "search: the other keys of Local State are kept" grep -q free_tier_accepted "${BSD}/Local State"
bsflags() { python3 -c 'import json,sys; print(",".join(json.load(open(sys.argv[1]))["browser"]["enabled_labs_experiments"]))' "${BSD}/Local State"; }
check "search: an older profile gets Brave's filter cache turned off" [ "$(bsflags)" = "brave-adblock-dat-cache@2" ]
th theme set signal > /dev/null
check "search: a theme change replaces the block" has "$(bsf)" "rule-signal"
check "search: and leaves no second block" [ "$(bsf | grep -c 'brave search begin')" = 1 ]
check "search: and not the old one" hasnt "$(bsf)" "rule-iris"
check "search: a second run says nothing changed" has "$(th theme apply)" "already in the colours of signal"
python3 -c 'import json,sys; p=sys.argv[1]; d=json.load(open(p)); d["browser"]["enabled_labs_experiments"]=["other-flag@1","brave-adblock-dat-cache@1"]; json.dump(d,open(p,"w"))' "${BSD}/Local State"
th theme apply > /dev/null
check "search: your own choice for that flag, and your other flags, stay" [ "$(bsflags)" = "other-flag@1,brave-adblock-dat-cache@1" ]
mkdir -p "${TH}/runbin"
printf '#!/bin/sh\nexit 0\n' > "${TH}/runbin/pgrep"
chmod +x "${TH}/runbin/pgrep"
th theme set iris > /dev/null
out=$(QTEST_PREPATH="${TH}/runbin:" th theme set signal)
check "search: a running Brave is left alone" has "$(bsf)" "rule-iris"
check "search: and the command says when it will follow" has "${out}" "colours follow once Brave is closed"
th theme set signal > /dev/null

# check, add and remove: a file that is not readable costs no password
D="${PWD}/design"
cp "${D}/themes/iris.toml" "${TH}/mine.toml"
sed -i 's/^name = "iris"/name = "mine"/' "${TH}/mine.toml"
sed 's/^name = "iris"/name = "dim"/; s/^text-muted = "#9FA1A7"/text-muted = "#2a2b30"/' "${D}/themes/iris.toml" > "${TH}/dim.toml"
check "theme: check says a readable theme is readable" has "$(QUARKOS_DESIGN="${D}" th theme check "${TH}/mine.toml")" "ok readable"
check "theme: and what to do next" has "$(QUARKOS_DESIGN="${D}" th theme check "${TH}/mine.toml")" "quarkos theme add"
dimout=$(COLUMNS=64 QUARKOS_DESIGN="${D}" th theme check "${TH}/dim.toml"); drc=$?
check "theme: check fails a theme that is not readable" [ "${drc}" = 1 ]
check "theme: check says how many colours are not readable" has "${dimout}" "x not readable  6 colours are below their contrast floor"
check "theme: and shows which colour, on which ground" has "${dimout}" "x dark text-muted on canvas"
check "theme: with the measure" has "${dimout}" "#2a2b30 on #0D0E11 = 1.37, needs 4.5"
check "theme: the report fits 64 columns" bash -c '! awk "length > 64 { bad = 1 } END { exit !bad }"' <<< "${dimout}"
: > "${TH}/run0.log"
QUARKOS_DESIGN="${D}" thu theme add "${TH}/dim.toml" > /dev/null
check "theme: add refuses a theme that is not readable before any password" [ ! -s "${TH}/run0.log" ]
check "theme: add refuses the name of a theme of the image" has "$(QUARKOS_DESIGN="${D}" th theme add "${D}/themes/iris.toml")" "name of a theme of the image"
printf '#!/bin/sh\nmkdir -p "$1/wallpapers"\n' > "${TH}/libexec/theme-render"
chmod +x "${TH}/libexec/theme-render"
addout=$(QUARKOS_DESIGN="${D}" thu theme add "${TH}/mine.toml")
check "theme: add builds the theme, through run0 as _add" grep -qF -- ' _add ' "${TH}/run0.log"
check "theme: add says it was checked" has "${addout}" "ok checked"
check "theme: and built" has "${addout}" "ok built"
check "theme: and what to type next" has "${addout}" "quarkos theme set mine"
check "theme: the added theme is in the list" has "$(th theme list)" "  mine"
check "theme: path finds it" [ "$(th theme path mine)" = "${TH}/etc/themes/mine" ]
check "theme: remove says it removed it" has "$(thu theme remove mine)" "ok removed       mine"
check "theme: and it is gone" hasnt "$(th theme list)" "mine"
check "theme: a theme of the image cannot be removed" has "$(th theme remove iris)" "cannot be removed"

# quarkos theme init: one link at the folder of the theme and the mode, and a link for each
# program
sw() { th theme "$@"; }
mkdir -p "${TH}/home/.config/helix" "${TH}/home/.config/btop" "${TH}/home/.config/atuin"
printf 'theme = "quarkos-dark"\n' > "${TH}/home/.config/helix/config.toml"
printf 'color_theme = "quarkos-dark"\n' > "${TH}/home/.config/btop/btop.conf"
printf '[theme]\nname = "quarkos-light"\n' > "${TH}/home/.config/atuin/config.toml"
sw init
H="${TH}/home/.config"
check "switch: the theme link names the dark folder of the theme in use" [ "$(readlink "${H}/quarkos/theme")" = "${TH}/share/themes/signal/dark" ]
check "switch: Alacritty has a file link of its own" [ "$(readlink "${H}/quarkos/alacritty-theme.toml")" = "${TH}/share/themes/signal/dark/alacritty.toml" ]
check "switch: Helix finds the theme named quarkos" [ -e "${H}/helix/themes/quarkos.toml" ] && grep -q 'signal dark' "${H}/helix/themes/quarkos.toml"
check "switch: so does btop" grep -q 'signal dark' "${H}/btop/themes/quarkos.theme"
check "switch: so does Atuin" grep -q 'signal dark' "${H}/atuin/themes/quarkos.toml"
check "switch: sofka has its skin" grep -q 'signal dark' "${H}/sofka/conf.d/10-quarkos-skin.toml"
check "switch: GTK finds quarkos-dark" [ "$(readlink "${TH}/home/.local/share/themes/quarkos-dark")" = "${TH}/share/themes/signal/dark/gtk" ]
check "switch: and quarkos-light" [ "$(readlink "${TH}/home/.local/share/themes/quarkos-light")" = "${TH}/share/themes/signal/light/gtk" ]
check "switch: the old Helix theme line is now just quarkos" grep -qx 'theme = "quarkos"' "${H}/helix/config.toml"
check "switch: so is the btop one" grep -qx 'color_theme = "quarkos"' "${H}/btop/btop.conf"
check "switch: and the Atuin one" grep -qx 'name = "quarkos"' "${H}/atuin/config.toml"
check "switch: the mode is written for the prompt" [ "$(cat "${TH}/run/theme_switcher.mode")" = "dark" ]
check "switch: with the theme in the stamp" [ "$(cat "${TH}/run/theme_switcher.stamp")" = "signal-dark" ]
# the mode and the stamp go to the runtime folder of the session, and nowhere when there is none
mkdir -p "${T}/xdg-run"
QTEST_RUN_DIR='' XDG_RUNTIME_DIR="${T}/xdg-run" sw init > /dev/null
check "switch: without QUARKOS_RUN_DIR the mode goes to XDG_RUNTIME_DIR" [ "$(cat "${T}/xdg-run/theme_switcher.mode" 2> /dev/null)" = dark ]
tmp_before="$(stat -c '%Y %n' /tmp/theme_switcher.mode /tmp/theme_switcher.stamp 2>&1)"
QTEST_RUN_DIR='' XDG_RUNTIME_DIR='' sw init > /dev/null
check "switch: with no runtime folder nothing is written in /tmp" [ "$(stat -c '%Y %n' /tmp/theme_switcher.mode /tmp/theme_switcher.stamp 2>&1)" = "${tmp_before}" ]
QUARKOS_TEST_SCHEME=default sw init
check "switch: the light scheme moves the link to the light folder" [ "$(readlink "${H}/quarkos/theme")" = "${TH}/share/themes/signal/light" ]
printf 'theme = "mine"\n' > "${H}/helix/config.toml"
sw init
check "switch: a user's own Helix theme is not touched" grep -qx 'theme = "mine"' "${H}/helix/config.toml"
check "switch: update-themes is gone, a word it does not know is a usage error" has "$(sw update-themes)" "quarkos theme has no verb 'update-themes'"
check "switch: init prints nothing (it runs at login)" [ -z "$(sw init)" ]
rm -f "${H}/quarkos/theme"; sw init
check "switch: init makes the link again" [ -L "${H}/quarkos/theme" ]
check "switch: --variant says which variant is in use" [ "$(QUARKOS_TEST_SCHEME=default sw --variant)" = "light" ]
check "switch: --variant with a wrong word is refused" has "$(sw --variant blue 2>&1)" "usage"

# quarkos view: the window is Brave in app mode on the viewer page; a fake browser records what it
# was given
V="${T}/view"
mkdir -p "${V}/home/inbox" "${V}/home/data" "${V}/home/.cache/BraveSoftware" "${V}/bin"
cat > "${V}/bin/browser" << 'X'
#!/bin/sh
printf '%s\n' "$@" > "${QUARKOS_TEST_ARGS}"
for a in "$@"; do case "$a" in --user-data-dir=*) cp "${a#--user-data-dir=}/Local State" "${QUARKOS_TEST_ARGS}.state"; echo "${a#--user-data-dir=}" > "${QUARKOS_TEST_ARGS}.profile" ;; esac; done
ls -A "${HOME}/inbox" > "${QUARKOS_TEST_ARGS}.inbox"
X
chmod +x "${V}/bin/browser"
for n in a.png b.jpg c.pdf d.txt "e f%g#.png"; do : > "${V}/home/inbox/${n}"; done
touch -d '2019-01-01' "${V}/home/inbox/e f%g#.png"
touch -d '2020-01-01' "${V}/home/inbox/a.png"
touch -d '2021-01-01' "${V}/home/inbox/b.jpg"
touch -d '2022-01-01' "${V}/home/inbox/c.pdf"
: > "${V}/home/data/out.mp4"
view() { # view ARGS... -> runs quarkos view with the fake browser (its arguments land in ${V}/args)
    rm -f "${V}/args"*
    HOME="${V}/home" QUARKOS_VIEW_BROWSER="${V}/bin/browser" QUARKOS_VIEWER="${SF}/usr/share/quarkos/viewer" QUARKOS_TEST_ARGS="${V}/args" \
        bash "${SF}/usr/libexec/quarkos/cmd/view" "$@" 2>&1
}
viewed() { grep -- '^--app=' "${V}/args" 2> /dev/null; }
out="$(view)"
check "view: no argument shows ~/inbox, the viewable files only" [ "$(viewed | grep -o 'f=' | wc -l)" = 4 ]
check "view: newest first" has "$(viewed)" "f=file://${V}/home/inbox/c.pdf&f=file://${V}/home/inbox/b.jpg&f=file://${V}/home/inbox/a.png&f=file://${V}/home/inbox/e%2520f%2525g%2523.png"
check "view: a name with a space, a % and a # is encoded twice" has "$(viewed)" "e%2520f%2525g%2523.png"
check "view: the page is the viewer page of the image" has "$(viewed)" "--app=file://${SF}/usr/share/quarkos/viewer/index.html#i=0"
check "view: the window is an app window with its own profile, no extensions and no network" \
    has "$(cat "${V}/args")" "--disable-extensions"
check "view: no network for the viewer" has "$(cat "${V}/args")" "--proxy-server=http://127.0.0.1:9"
check "view: the new profile has accepted Brave Origin's free edition" has "$(cat "${V}/args.state")" '"free_tier_accepted":true'
check "view: the profile is deleted when the window closes" [ ! -e "$(cat "${V}/args.profile")" ]
out="$(view "${V}/home/inbox/b.jpg")"
check "view: a file of ~/inbox starts at that file, the others of the folder follow" has "$(viewed)" "index.html#i=1&"
out="$(view "${V}/home/data/out.mp4")"
check "view: a file outside ~/inbox is copied into ~/inbox while it is shown" has "$(cat "${V}/args.inbox" 2> /dev/null)" ".viewing-"
check "view: the copy of a file from elsewhere is what the window gets" has "$(viewed)" "/inbox/.viewing-"
check "view: ... and it is removed when the window closes" [ -z "$(find "${V}/home/inbox" -maxdepth 1 -name '.viewing-*')" ]
mkdir -p "${V}/home/inbox/.viewing-OLD" "${V}/home/inbox/.viewing-NEW"
touch -d '2 days ago' "${V}/home/inbox/.viewing-OLD"
view > /dev/null
check "view: a copy a day old, left by a viewer that was killed, is swept away" [ ! -e "${V}/home/inbox/.viewing-OLD" ]
check "view: a recent one is left alone" [ -d "${V}/home/inbox/.viewing-NEW" ]
rm -r "${V}/home/inbox/.viewing-NEW"
check "view: a file that is not an image, video or PDF is refused" has "$(view "${V}/home/inbox/d.txt")" "not an image, a video or a PDF"
# with SELinux on and no browser named, the binary runs in the viewer domain (a fake runcon and a
# fake selinuxenabled)
printf '#!/bin/sh\nprintf "%%s\\n" "$@" > "${QUARKOS_TEST_ARGS}.runcon"\n' > "${V}/bin/runcon"
printf '#!/bin/sh\nexit 0\n' > "${V}/bin/selinuxenabled"
printf '#!/bin/sh\n' > "${V}/bin/brave"
chmod +x "${V}/bin/runcon" "${V}/bin/selinuxenabled" "${V}/bin/brave"
rm -f "${V}/args"*
HOME="${V}/home" PATH="${V}/bin:${PATH}" QUARKOS_VIEW_BRAVE="${V}/bin/brave" QUARKOS_VIEWER="${SF}/usr/share/quarkos/viewer" QUARKOS_TEST_ARGS="${V}/args" \
    bash "${SF}/usr/libexec/quarkos/cmd/view" "${V}/home/inbox/a.png" > /dev/null 2>&1
check "view: with SELinux on it runs the browser in quarkos_viewer_t" has "$(tr '\n' ' ' < "${V}/args.runcon")" "-t quarkos_viewer_t -- ${V}/bin/brave --app="
mkdir -p "${V}/home/empty"
check "view: a folder with nothing to show says so" has "$(view "${V}/home/empty")" "nothing to show"
check "view: a missing file says so" has "$(view "${V}/home/nope.png")" "no such file"

# quarkos system dns, disk and home: their output on the scratch machine of the theme tests (a fake
# id says root; XB puts a fake id of an ordinary user in front, and a run0 that only writes its
# arguments down, so the elevation can be seen without running anything)
XB="${T}/xbin"
XH="${T}/xhome"
XDNS="${T}/resolved.conf.d"
mkdir -p "${XB}" "${XH}" "${XDNS}"
cat > "${TH}/bin/resolvectl" << 'X'
#!/bin/sh
printf 'Global\n       Protocols: -LLMNR -mDNS +DNSOverTLS DNSSEC=yes/supported\n'
printf '       DNS Servers: 1.1.1.3#family.cloudflare-dns.com 9.9.9.9#dns.quad9.net\n        DNS Domain: ~.\n\nLink 2 (eth0)\n'
X
cat > "${TH}/bin/systemctl" << 'X'
#!/bin/sh
echo "systemctl $*" >> "${QUARKOS_TEST_LOG}"
X
# the disk of the test computer: /var is on /dev/mapper/luks-x, which sits on the LUKS partition
# /dev/vda3. The flat listing has a LUKS stick (/dev/sda1) in front of it, as lsblk sorts them
cat > "${TH}/bin/lsblk" << 'X'
#!/bin/sh
if [ "$1" = -nrpso ]; then
    echo "/dev/mapper/luks-x btrfs"
    [ -n "${QUARKOS_TEST_PLAINVAR:-}" ] || echo "/dev/vda3 crypto_LUKS"
    echo "/dev/vda "
elif [ -n "${QUARKOS_TEST_ONELUKS:-}" ]; then
    echo "/dev/vda3 crypto_LUKS"
else
    printf '%s\n' "/dev/sda1 crypto_LUKS" "/dev/vda3 crypto_LUKS"
fi
X
cat > "${TH}/bin/findmnt" << 'X'
#!/bin/sh
[ -n "${QUARKOS_TEST_NOVAR:-}" ] || echo "/dev/mapper/luks-x[/ostree/deploy/default/var]"
X
cat > "${TH}/bin/mokutil" << 'X'
#!/bin/sh
echo "${QUARKOS_TEST_SB:-SecureBoot enabled}"
X
printf '#!/bin/sh\ncat "${QUARKOS_TEST_LUKS}"\n' > "${TH}/bin/cryptsetup"
printf '#!/bin/sh\necho "cryptenroll $*" >> "${QUARKOS_TEST_LOG}"\n' > "${TH}/bin/systemd-cryptenroll"
printf '#!/bin/sh\necho 1000\n' > "${XB}/id"
printf '#!/bin/sh\necho "run0 $*" >> "${QUARKOS_TEST_LOG}.raw"\necho "run0 $*" | sed -E "s/(--unit=quarkos-run-[a-z0-9]+)-[0-9a-f]{8} /\\1 /" >> "${QUARKOS_TEST_LOG}"\n' > "${XB}/run0"
# jq of this machine by its real path: a mise shim does not work with the fake HOME
ln -sf "$(mise which jq 2> /dev/null || command -v jq)" "${TH}/bin/jq"
chmod +x "${TH}/bin/"* "${XB}/id" "${XB}/run0"
echo '{"tokens":{}}' > "${T}/luks-none.json"
echo '{"tokens":{"0":{"type":"systemd-tpm2","tpm2-pin":true}}}' > "${T}/luks-pin.json"
echo '{"tokens":{"0":{"type":"systemd-tpm2"}}}' > "${T}/luks-tpm.json"
mkdir -p "${T}/tpm0"
echo 2 > "${T}/tpm0/tpm_version_major"
: > "${T}/tpmrm0"
thx() { # thx NAME ARGS...: like th, as an ordinary user (XB: id 1000, run0 that logs), HOME in XH
    local s="$1"
    shift
    QUARKOS_SHARE="${TH}/share" HOME="${XH}" PATH="${XB}:${TH}/bin:${PATH}" QUARKOS_RESOLVED_DIR="${XDNS}" QUARKOS_SKEL="${T}/skel" \
        QUARKOS_UI_COLOR="${XCOLOR:-0}" NO_COLOR=1 QUARKOS_TEST_LOG="${T}/log" QUARKOS_TEST_LUKS="${T}/luks-none.json" \
        QUARKOS_SYS_TPM="${T}/tpm0" QUARKOS_TPMRM="${T}/tpmrm0" "${SF}/usr/libexec/quarkos/cmd/${s}" "$@" 2>&1
}
tdns() { QUARKOS_RESOLVED_DIR="${XDNS}" QUARKOS_TEST_LOG="${T}/log" th dns "$@"; }
tdisk() { QUARKOS_TEST_LOG="${T}/log" QUARKOS_SYS_TPM="${QUARKOS_SYS_TPM:-${T}/tpm0}" QUARKOS_TPMRM="${T}/tpmrm0" th disk "$@"; }
: > "${T}/log"

out="$(tdns)"
check "dns: the state starts with the title and the mode" has "${out}" "quarkos system dns"
check "dns: strict is the mode with no file" has "${out}" "strict"
check "dns: the state shows the protocols and the servers of resolved" has "${out}" "protocols     -LLMNR -mDNS +DNSOverTLS"
check "dns: the servers are listed one under the other" has "${out}" "9.9.9.9#dns.quad9.net"
check "dns: strict has no next step" hasnt "${out}" "next"
check "dns: current is the mode word and nothing else" [ "$(tdns current)" = strict ]
out="$(tdns off)"
check "dns: off writes the mode file" grep -qx 'DNSOverTLS=no' "${XDNS}/90-quarkos-mode.conf"
check "dns: off restarts resolved" grep -q 'systemctl restart systemd-resolved.service' "${T}/log"
check "dns: off says what it did and how to go back" has "${out}" "next"
check "dns: off names the way back" has "${out}" "quarkos system dns strict"
check "dns: current follows" [ "$(tdns current)" = off ]
check "dns: the state of off has the way back" has "$(tdns status)" "quarkos system dns strict"
tdns opportunistic > /dev/null
check "dns: opportunistic is written" [ "$(tdns current)" = opportunistic ]
tdns strict > /dev/null
check "dns: strict removes the mode file" [ ! -e "${XDNS}/90-quarkos-mode.conf" ]
check "dns: an unknown mode is refused with the fix" has "$(tdns sideways)" "quarkos system dns has no mode 'sideways'"
check "dns: the refused mode exits 2" [ "$(tdns sideways > /dev/null; echo $?)" = 2 ]
out="$(tdns --help)"
check "dns: --help has usage, modes and examples" bash -c '[[ "$1" == *usage* && "$1" == *modes* && "$1" == *examples* ]]' _ "${out}"
check "dns: --help is short, not the header of the file" hasnt "${out}" "Writes or removes"
: > "${T}/log"
out="$(thx dns off)"
check "dns: an ordinary user is sent to run0 with the unit of the command" has "$(cat "${T}/log")" "run0 --unit=quarkos-run-dns --background= ${SF}/usr/libexec/quarkos/cmd/dns off"
check "dns: ... after one line that says why" has "${out}" "asks for the administrator password"
check "dns: ... and nothing was written by the user" [ ! -e "${XDNS}/90-quarkos-mode.conf" ]
: > "${T}/log"
thx dns sideways > /dev/null
check "dns: a typo costs no password" [ ! -s "${T}/log" ]
thx dns > /dev/null
thx dns current > /dev/null
check "dns: showing the state never asks for root" [ ! -s "${T}/log" ]
check "dns: colour is used when forced" has "$(XCOLOR=1 thx dns)" $'\033[32m'

# disk: the TPM unlock
: > "${T}/log"
export QUARKOS_TEST_LUKS="${T}/luks-none.json"
out="$(tdisk status)"
check "disk: status shows the TPM, Secure Boot and how the disk unlocks" bash -c '[[ "$1" == *"TPM 2.0"*present* && "$1" == *"Secure Boot"*on* && "$1" == *"disk unlock"*passphrase* ]]' _ "${out}"
check "disk: status names the volume" has "${out}" "volume        /dev/vda3"
check "disk: status suggests the PIN way when the TPM can be used" has "${out}" "quarkos system disk enroll --pin"
check "disk: the volume is the one under /var, not the first LUKS device (a stick sorts first)" has "$(tdisk status)" "volume        /dev/vda3"
check "disk: enroll names the volume under /var" has "$(tdisk enroll)" "disk key of /dev/vda3"
: > "${T}/log"
tdisk enroll > /dev/null
check "disk: enroll seals the volume under /var and never the stick" bash -c 'grep -q "cryptenroll .* /dev/vda3$" "$1" && ! grep -q "/dev/sda1" "$1"' _ "${T}/log"
check "disk: when /var is not on LUKS there is no volume, whatever is plugged in" has "$(QUARKOS_TEST_PLAINVAR=1 tdisk status)" "no encrypted volume found"
: > "${T}/log"
QUARKOS_TEST_PLAINVAR=1 QUARKOS_TEST_LUKS="${T}/luks-tpm.json" tdisk remove > /dev/null
check "disk: remove with /var not on LUKS touches nothing" bash -c '! grep -q cryptenroll "$1"' _ "${T}/log"
check "disk: without a mount of /var two LUKS devices are refused" has "$(QUARKOS_TEST_NOVAR=1 tdisk status)" "no encrypted volume found"
check "disk: without a mount of /var a single LUKS device is taken" has "$(QUARKOS_TEST_NOVAR=1 QUARKOS_TEST_ONELUKS=1 tdisk status)" "volume        /dev/vda3"
check "disk: status of a TPM and a PIN" has "$(QUARKOS_TEST_LUKS="${T}/luks-pin.json" tdisk status)" "the TPM and a PIN"
check "disk: status of a sealed disk says PCR 7 and the recovery" has "$(QUARKOS_TEST_LUKS="${T}/luks-tpm.json" tdisk status)" "PCR 7"
check "disk: status of a sealed disk has no next step" hasnt "$(QUARKOS_TEST_LUKS="${T}/luks-tpm.json" tdisk status)" "next"
check "disk: status without Secure Boot warns" has "$(QUARKOS_TEST_SB="SecureBoot disabled" tdisk status)" "off: the TPM key would be sealed to nothing"
check "disk: status without a TPM warns" has "$(QUARKOS_SYS_TPM="${T}/none" tdisk status)" "none: the TPM cannot unlock the disk here"
: > "${T}/log"
out="$(tdisk enroll --pin)"
check "disk: enroll --pin seals to PCR 7 with a PIN, replacing the old slot" has "$(cat "${T}/log")" "cryptenroll --wipe-slot=tpm2 --tpm2-device=auto --tpm2-pcrs=7 --tpm2-with-pin=yes /dev/vda3"
check "disk: enroll says what the next start does" has "${out}" "the next start unlocks with the TPM and your PIN"
check "disk: enroll says the passphrase still works" has "${out}" "passphrase"
: > "${T}/log"
tdisk enroll > /dev/null
check "disk: enroll has no PIN without --pin" hasnt "$(cat "${T}/log")" "with-pin"
check "disk: enroll refuses when there is no TPM" has "$(QUARKOS_SYS_TPM="${T}/none" tdisk enroll)" "this computer has no TPM 2.0"
check "disk: enroll refuses when Secure Boot is off" has "$(QUARKOS_TEST_SB="SecureBoot disabled" tdisk enroll)" "Secure Boot is off"
check "disk: an unknown option is refused" has "$(tdisk enroll --nope)" "quarkos system disk enroll has no option '--nope'"
check "disk: an unknown verb is refused" has "$(tdisk sideways)" "quarkos system disk has no verb 'sideways'"
: > "${T}/log"
out="$(tdisk remove)"
check "disk: remove of a disk with no TPM key says there is nothing to do" has "${out}" "nothing to remove"
check "disk: ... and removes nothing" [ ! -s "${T}/log" ]
out="$(QUARKOS_TEST_LUKS="${T}/luks-pin.json" tdisk remove)"
check "disk: remove wipes the TPM slot" has "$(cat "${T}/log")" "cryptenroll --wipe-slot=tpm2 /dev/vda3"
check "disk: remove says the next start asks for the passphrase" has "${out}" "asks for the disk passphrase"
out="$(tdisk --help)"
check "disk: --help has the verbs and examples, not the header" bash -c '[[ "$1" == *verbs* && "$1" == *examples* && "$1" != *"PCR 7, the Secure Boot state"* ]]' _ "${out}"
: > "${T}/log"
thx disk enroll --nope > /dev/null
check "disk: a wrong option costs no password" [ ! -s "${T}/log" ]
out="$(thx disk enroll --pin)"
check "disk: enroll starts itself again as root, with its own unit" has "$(cat "${T}/log")" "run0 --unit=quarkos-run-disk --background= ${SF}/usr/libexec/quarkos/cmd/disk enroll --pin"
check "disk: ... after one line that says why" has "${out}" "asks for the administrator password"
: > "${T}/log"
thx disk remove > /dev/null
check "disk: remove asks for root too" has "$(cat "${T}/log")" "quarkos-run-disk --background= ${SF}/usr/libexec/quarkos/cmd/disk remove"
: > "${T}/log"
thx disk status > /dev/null
check "disk: status needs root to read the LUKS header" has "$(cat "${T}/log")" "disk status"
unset QUARKOS_TEST_LUKS

# home: the layout of an existing home folder, as the user, never root
mkdir -p "${T}/skel/.config"
printf 'XDG_DOWNLOAD_DIR="$HOME/inbox"\n' > "${T}/skel/.config/user-dirs.dirs"
mkdir -p "${XH}/Documents" "${XH}/Music" "${XH}/Downloads" "${XH}/Pictures/Screenshots"
: > "${XH}/Music/song.ogg"
: > "${XH}/Downloads/paper.pdf"
: > "${XH}/Pictures/Screenshots/shot.png"
mkdir -p "${XH}/.config"
printf 'old\n' > "${XH}/.config/user-dirs.dirs"
: > "${T}/log"
out="$(thx home)"
check "home: the state starts with the title" has "${out}" "quarkos system home"
# shellcheck disable=SC2088
check "home: an old folder with files is listed with what to do" has "${out}" "~/Music"
check "home: an empty old folder is said to be removed by apply" has "${out}" "empty, apply removes it"
check "home: a missing inbox is said to be made by apply" has "${out}" "missing, apply makes it"
check "home: a different user-dirs.dirs is named" has "${out}" "differs from /etc/skel"
check "home: the next step is apply" has "${out}" "quarkos system home apply"
out="$(thx home apply)"
check "home: apply asks for no root" [ ! -s "${T}/log" ]
check "home: apply replaces user-dirs.dirs and keeps the old one" bash -c 'cmp -s "$1/skel/.config/user-dirs.dirs" "$2/.config/user-dirs.dirs" && grep -qx old "$2/.config/user-dirs.dirs.bak"' _ "${T}" "${XH}"
check "home: apply renames Downloads to inbox" [ -e "${XH}/inbox/paper.pdf" ]
check "home: apply moves the screenshots" [ -e "${XH}/inbox/screenshots/shot.png" ]
check "home: apply makes data" [ -d "${XH}/data" ]
check "home: apply removes an empty old folder" [ ! -e "${XH}/Documents" ]
check "home: apply keeps an old folder that has files" [ -e "${XH}/Music/song.ogg" ]
check "home: apply says what it did" has "${out}" "renamed to ~/inbox"
check "home: apply warns about the folder it kept" has "${out}" "kept, has files: move to ~/data"
rm -f "${XH}/Music/song.ogg"
thx home apply > /dev/null
out="$(thx home apply)"
check "home: apply on a home folder in the layout says so" has "${out}" "already as it should be"
out="$(thx home)"
check "home: the state of a home folder in the layout has no next step" hasnt "${out}" "next"
check "home: the state of a home folder in the layout has ticks" has "${out}" "as in /etc/skel"
check "home: an unknown verb is refused" has "$(thx home sideways)" "quarkos system home has no verb 'sideways'"
check "home: --help has the verbs, not the header" hasnt "$(thx home --help)" "brings an EXISTING"
check "home: no line is wider than 64 columns" bash -c 'COLUMNS=64; [ -z "$(printf "%s\n" "$1" | awk "length(\$0) > 64")" ]' _ "$(COLUMNS=64 thx home)"

# quarkos status: the box of a new shell. It reads this machine when it is drawn, and takes only
# what needs the network or minutes from the state file. It is built with the library of the look
# (ui.sh) and adapts to the width of the terminal
M="${T}/motd"
mkdir -p "${M}/bin" "${M}/rr/a" "${M}/rr/b" "${M}/rr-good/a" "${M}/rr-good/b"
cat > "${M}/state" << 'X'
timestamp=2026-12-15T21:00:00Z
scan_timestamp=2026-12-15T15:00:00Z
mise_checked=2026-12-15T21:00:00Z
grype_available=true
grype_high=0
grype_critical=0
secrets_available=true
secrets_findings=83

[mise_outdated]
X
# five tools that are still on the version the check saw, and one that was upgraded since
for i in 1 2 3 4 5; do printf 't%s\t1.0\t1.1\n' "${i}"; done >> "${M}/state"
printf 't6\t0.9\t1.0\n\n[secrets_incidents]\na\tb\t1\tunknown\n' >> "${M}/state"
# a state in which nothing needs a look
sed -e 's/^secrets_findings=.*/secrets_findings=0/' -e '/^t[0-9]\t/d' "${M}/state" > "${M}/good"
mise_ls() { # mise_ls INSTALLED MISSING: the answer of mise ls --json
    local i sep=""
    printf '{'
    for ((i = 1; i <= $1 + $2; i++)); do
        printf '%s"t%s":[{"version":"1.0","installed":%s,"active":true}]' "${sep}" "${i}" "$([ "${i}" -le "$1" ] && echo true || echo false)"
        sep=,
    done
    printf '}\n'
}
mise_ls 15 2 > "${M}/ls.json"
mise_ls 15 0 > "${M}/ls-good.json"
cat > "${M}/bin/mise" << 'X'
#!/bin/sh
echo "${MISE_OFFLINE:-online} $1" >> "${QUARKOS_TEST_LS%/*}/mise.log"
case "$1" in
    ls) cat "${QUARKOS_TEST_LS}" ;;
    hook-env) [ -z "${QUARKOS_TEST_UNLOCKED:-}" ] || printf 'mise WARN  x is not in the lockfile\nmise WARN  y is not in the lockfile\n' >&2 ;;
esac
X
printf '#!/bin/sh\nprintf "Filesystem Size Used Avail Use%%%% Mounted on\\n/dev/a 237G 18G 219G 8%%%% /var\\n"\n' > "${M}/bin/df"
chmod +x "${M}/bin/mise" "${M}/bin/df"
for r in rr rr-good; do
    printf '{"version": "1.0"}\n' > "${M}/${r}/a/state.json"
    printf '{"version": "1.0"}\n' > "${M}/${r}/b/state.json"
done
printf '{"a":{"latest":"1.1"},"b":{"latest":"1.1"}}\n' > "${M}/rr/updates.json"
printf '{"a":{"latest":"1.0"},"b":{"latest":"1.0"}}\n' > "${M}/rr-good/updates.json"
printf 'PRETTY_NAME="quarkos 45"\nIMAGE_VERSION=45.20261209.0\n' > "${M}/os-release"
printf 'btime 1797292800\n' > "${M}/proc-stat" # 2026-12-15T00:00:00Z
printf 'checked=2026-12-15T20:00:00Z\nupdate=staged\nversion=45.1\n' > "${M}/os-staged"
printf 'checked=2026-12-15T20:00:00Z\nupdate=none\nversion=45.1\n' > "${M}/os-none"
printf 'checked=2026-12-14T20:00:00Z\nupdate=staged\nversion=45.1\n' > "${M}/os-old"
printf 'changed=0\nwatched=0\n' > "${M}/etc-drift"
printf 'changed=3\nwatched=1\n' > "${M}/etc-changed"
echo 767 > "${M}/rpm-count"
machine() { # machine STATE-FILE-NAME COMMAND...: the command on the fake machine of the box
    local v="$1" os=os-staged rr=rr ls=ls.json
    shift
    case "${v}" in good*) os=os-none rr=rr-good ls=ls-good.json ;; esac
    QUARKOS_MOTD_STATE="${M}/${v}" QUARKOS_TRASH_STAT="${M}/none" QUARKOS_OS_RELEASE="${M}/os-release" QUARKOS_PROC_STAT="${M}/proc-stat" \
        QUARKOS_OS_STATUS="${M_OS:-${M}/${os}}" QUARKOS_ETC_DRIFT="${M_ETC:-${M}/etc-drift}" QUARKOS_RECIPES_ROOT="${M}/${rr}" \
        QUARKOS_RPM_COUNT="${M_RPM:-${M}/rpm-count}" QUARKOS_TEST_LS="${M}/${ls}" "$@"
}
motd() { # motd COLUMNS [STATE-FILE-NAME]: the box, in plain text with the letters of the console
    COLUMNS="$1" TERM=xterm QTEST_PREPATH="${M}/bin:" machine "${2:-state}" th status
}
motd_utf() { # motd_utf COLUMNS [COLOUR]: with the Unicode glyphs, and colour when asked
    COLUMNS="$1" TERM=xterm LC_ALL=C.UTF-8 QUARKOS_UI_COLOR="${2:-0}" NO_COLOR=1 QUARKOS_SHARE="${SF}/usr/share/quarkos" HOME="${M}" \
        PATH="${M}/bin:${PATH}" machine state bash "${SF}/usr/libexec/quarkos/cmd/status" 2> /dev/null
}
longest() { local n=0 l; while IFS= read -r l; do [ "${#l}" -gt "${n}" ] && n="${#l}"; done; echo "${n}"; }
out="$(motd 64)"
check "status: the box opens with a rule" [ "$(head -n1 <<< "${out}")" = "$(printf '%*s' 61 '' | tr ' ' -)" ]
check "status: the title is quarkos and status, with the state at the right edge of the box" [ "$(sed -n 2p <<< "${out}")" = " quarkos  status                             needs attention " ]
check "status: a rule under the title, and one that closes the box" bash -c '[ "$(sed -n 3p <<< "$1")" = "$(sed -n 1p <<< "$1")" ] && [ "$(tail -n1 <<< "$1")" = "$(sed -n 1p <<< "$1")" ]' _ "${out}"
check "status: no line is longer than a 64 column terminal" [ "$(longest <<< "${out}")" -le 64 ]
check "status: the labels are the rows of the canvas" bash -c 'for k in disk image rpm etc tools recipes grype secrets; do grep -q "^ $k " <<< "$1" || exit 1; done' _ "${out}"
check "status: a row that does not fit goes on to the line under it, under the values" has "${out}" $'quarkos 45 (45.20261209.0)\n          ! update staged: reboot to apply'
check "status: a state of its own is a glyph and a word" has "${out}" "x 83 finding(s)"
check "status: the fix of a row is the command that fixes it" has "${out}" "! 2 not installed  mise install"
check "status: the outdated tools have their fix" has "${out}" "mise upgrade"
check "status: the recipes fix is the new command" has "${out}" "quarkos recipes update"
check "status: no run0 quarkos in the box" hasnt "${out}" "run0 quarkos"
check "status: no arrow" hasnt "${out}" "->"
check "status: the details row names the state file" has "${out}" "details  ${M}/state"
check "status: the age of the data" has "${out}" "checked"
out="$(motd 100)"
check "status: on a wide terminal the box stays as wide as its rows, not as the terminal" [ "$(longest <<< "${out}")" -le 64 ]
check "status: and the rules are as wide as the box" [ "$(head -n1 <<< "${out}" | wc -c)" -le 65 ]
out="$(motd 44)"
check "status: on a narrow terminal the title keeps two spaces between its parts" has "$(sed -n 2p <<< "${out}")" "status  "
check "status: and every state goes on a line of its own under the values" has "${out}" $'          ! 5 outdated  mise upgrade'
out="$(motd 64 good)"
check "status: nothing to look at is 'all good'" has "$(sed -n 2p <<< "${out}")" "all good"
check "status: and its glyphs are ticks" has "${out}" "ok 0 findings"
out="$(M_ETC="${M}/etc-changed" motd 64 good)"
check "status: a change of /etc where it matters is red, with the command that shows it" has "${out}" "x 3 changed, 1 where it matters  quarkos check etc"
check "status: and the box needs attention" has "$(sed -n 2p <<< "${out}")" "needs attention"
out="$(motd 64)"
check "status: the disk, the packages of the image, /etc and the recipes are read when it is drawn" bash -c 'for s in "18G of 237G (8%)" "767 installed" "ok unchanged since the install" "2 installed  ! 2 update(s)"; do grep -qF -- "$s" <<< "$1" || exit 1; done' _ "${out}"
check "status: without a count of the packages there is no rpm row" hasnt "$(M_RPM="${M}/none" motd 64)" " rpm "
out="$(M_OS="${M}/os-old" motd 64)"
check "status: what a check before this boot found says nothing about now" has "${out}" "- not checked"
check "status: ... so no update is said to be staged" hasnt "${out}" "update staged"
check "status: ... and the version is still the one of the running system" has "${out}" "45.20261209.0"
check "status: a tool that the lock file does not have is said" has "$(QUARKOS_TEST_UNLOCKED=1 motd 64)" "! 2 tool(s) not in your lock file"
sed "s/^scan_timestamp=.*/scan_timestamp=$(date -u -d '5 hours ago' +%FT%TZ)/" "${M}/good" > "${M}/good-5h"
check "status: the age at the bottom is the age of the scans, the only old results" has "$(motd 64 good-5h)" "checked  5h ago"
check "status: no state file by hand says so, with the command that makes one" has "$(QUARKOS_MOTD_STATE="${M}/none" th status)" "systemctl --user start quarkos-motd.service"
check "status: and fails" bash -c '! QUARKOS_SHARE="$1/usr/share/quarkos" QUARKOS_MOTD_STATE=/nonexistent bash "$1/usr/libexec/quarkos/cmd/status" > /dev/null 2>&1' _ "${SF}"
check "status: --quiet prints nothing without a state file" [ -z "$(QUARKOS_MOTD_STATE="${M}/none" th status --quiet)" ]
check "status: and succeeds" bash -c 'QUARKOS_SHARE="$1/usr/share/quarkos" QUARKOS_MOTD_STATE=/nonexistent bash "$1/usr/libexec/quarkos/cmd/status" --quiet' _ "${SF}"
check "status: the shell start asks for --quiet" grep -q 'quarkos status --quiet' "${SF}/etc/quarkos/zshrc"
check "status: an option it does not know is a usage error" bash -c 'QUARKOS_SHARE="$1/usr/share/quarkos" bash "$1/usr/libexec/quarkos/cmd/status" --nope > /dev/null 2>&1; [ $? = 2 ]' _ "${SF}"
check "status: --help is short, not the header of the file" [ "$(th status --help | wc -l)" -lt 14 ]
out="$(motd_utf 64)"
check "status: the Unicode glyphs are used where the terminal has them" has "${out}" "✗ 83 finding(s)"
check "status: no colour code without a terminal" hasnt "${out}" $'\033'
out="$(motd_utf 64 1)"
check "status: with colour forced the state is the terminal's own red" has "${out}" $'\033[31mneeds attention'
check "status: the accent is colour 16 of the 256 table, not a 24-bit colour" has "${out}" $'\033[1;38;5;16mquarkos'
check "status: it has no colour codes of its own" bash -c '! grep -q "38;2\|\\\\e\[\|033\[[0-9]" "$1/usr/libexec/quarkos/cmd/status"' _ "${SF}"
mkdir -p "${M}/heavy"
for p in bootc rpm grype betterleaks curl podman systemctl; do printf '#!/bin/sh\necho "$0" >> "${QUARKOS_TEST_LOG}"\n' > "${M}/heavy/${p}"; chmod +x "${M}/heavy/${p}"; done
: > "${M}/heavy.log"
: > "${M}/mise.log"
out="$(PATH="${M}/heavy:${M}/bin:${PATH}" QUARKOS_TEST_LOG="${M}/heavy.log" QUARKOS_SHARE="${SF}/usr/share/quarkos" machine state bash "${SF}/usr/libexec/quarkos/cmd/status" 2>&1)"
check "status: it asks no program that is slow or uses the network" [ ! -s "${M}/heavy.log" ]
check "status: mise is only asked offline, and never for newer releases" bash -c 'grep -qx "1 ls" "$1" && ! grep -qv "^1 " "$1" && ! grep -q outdated "$1"' _ "${M}/mise.log"
check "status: and it did show the state (the control of the checks above)" has "${out}" "quarkos"

# quarkos check etc: the status, the baseline and the scan, against a fake ostree and a fake /etc
EA="${T}/etcd"
mkdir -p "${EA}/state" "${TH}/etc/pam.d"
printf 'a\n' > "${TH}/etc/hosts"
printf 'a\n' > "${TH}/etc/pam.d/system-auth"
printf '#!/bin/sh\ncat "%s/changed"\n' "${EA}" > "${EA}/ostree"
chmod +x "${EA}/ostree"
printf 'M    hosts\nM    pam.d/system-auth\n' > "${EA}/changed"
etc() { QUARKOS_STATE="${EA}/state" OSTREE="${EA}/ostree" th etc "$@"; }
etcu() { QUARKOS_STATE="${EA}/state" OSTREE="${EA}/ostree" thu etc "$@"; }
out="$(etc)"
check "etc: before the first scan it says so, and shows the command" has "${out}" "no scan yet"
check "etc: ... as a next step" has "${out}" "quarkos check etc scan"
check "etc: the title is the first line" [ "$(head -n1 <<< "${out}" | cut -c1-17)" = "quarkos check etc" ]
etc scan > /dev/null
check "etc: the scan writes the summary the status box and quarkos-control read" [ "$(head -n1 "${EA}/state/etc-drift" | cut -c1-8)" = "checked=" ]
check "etc: the first scan is the baseline: nothing changed" has "$(cat "${EA}/state/etc-drift")" $'changed=0\nwatched=0\n---'
out="$(etc)"
check "etc: no change is one tick line" has "${out}" "ok no change since the baseline"
printf 'b\n' > "${TH}/etc/pam.d/system-auth"
printf 'b\n' > "${TH}/etc/hosts"
etc scan > /dev/null
check "etc: the summary counts the changes and those in places that matter" has "$(cat "${EA}/state/etc-drift")" $'changed=2\nwatched=1\n---'
check "etc: the list marks a file in a place that matters with a bang after the sign" has "$(cat "${EA}/state/etc-drift")" "~! pam.d/system-auth"
check "etc: and the others without" has "$(cat "${EA}/state/etc-drift")" "~ hosts"
out="$(etc)"
check "etc: the status says how many changed and how many matter" has "${out}" "x 2 changed since the baseline, 1 in places that matter"
check "etc: it lists the files" has "${out}" "! pam.d/system-auth (in a place that matters)"
check "etc: ... the others quieter" has "${out}" "- hosts"
check "etc: it names the command that accepts them" has "${out}" "quarkos check etc accept"
check "etc: no line of it runs past 64 columns" [ "$(COLUMNS=64 etc | longest)" -le 64 ]
# the security-key file and the login screen config are places that matter (audit 2026-12-25)
printf 'M    u2f_mappings\nM    greetd/config.toml\n' >> "${EA}/changed"
printf 'k\n' > "${TH}/etc/u2f_mappings"
mkdir -p "${TH}/etc/greetd"
printf 'k\n' > "${TH}/etc/greetd/config.toml"
etc scan > /dev/null
check "etc: the security-key file u2f_mappings is a place that matters" has "$(etc)" "! u2f_mappings (in a place that matters)"
check "etc: the login screen config greetd is a place that matters" has "$(etc)" "! greetd/config.toml (in a place that matters)"
: > "${TH}/run0.log"
etcu > /dev/null
check "etc: reading as a user never asks for the password" [ ! -s "${TH}/run0.log" ]
etcu accept > /dev/null
check "etc: accept as a user starts itself again as root in a unit that has a name" grep -qxF -- '--unit=quarkos-run-etc --background= '"$(readlink -f "${SF}")"'/usr/libexec/quarkos/cmd/etc accept' "${TH}/run0.log"
out="$(etc)"
check "etc: after accept nothing has changed" has "${out}" "no change since the baseline"
: > "${TH}/run0.log"
etcu scan > /dev/null
check "etc: a scan by hand as a user asks for the password too" [ "$(wc -l < "${TH}/run0.log")" = 1 ]
# a path with spaces keeps its spaces, and an ostree that fails changes nothing
printf 'M    my dir/a file.conf\n' >> "${EA}/changed"
mkdir -p "${TH}/etc/my dir"
printf 'a\n' > "${TH}/etc/my dir/a file.conf"
etc accept > /dev/null
printf 'b\n' > "${TH}/etc/my dir/a file.conf"
etc scan > /dev/null
check "etc: a changed file whose path has spaces is listed whole" has "$(cat "${EA}/state/etc-drift")" "~ my dir/a file.conf"
printf 'c\n' > "${TH}/etc/my dir/a file.conf"
cp "${EA}/state/etc-baseline" "${EA}/baseline.before"
cp "${EA}/state/etc-current" "${EA}/current.before"
printf '#!/bin/sh\nexit 1\n' > "${EA}/ostree-broken"
chmod +x "${EA}/ostree-broken"
etcb() { QUARKOS_STATE="${EA}/state" OSTREE="${EA}/ostree-broken" th etc "$@"; }
etcb scan > /dev/null 2>&1; rc=$?
check "etc: a scan with an ostree that fails exits 1" [ "${rc}" = 1 ]
check "etc: ... and leaves the baseline and the last snapshot as they were" bash -c 'cmp -s "$1/baseline.before" "$1/state/etc-baseline" && cmp -s "$1/current.before" "$1/state/etc-current" && [ ! -e "$1/state/etc-current.new" ]' _ "${EA}"
etcb accept > /dev/null 2>&1; rc=$?
check "etc: accept with an ostree that fails exits 1 and does not change the baseline" bash -c '[ "$2" = 1 ] && cmp -s "$1/baseline.before" "$1/state/etc-baseline" && [ ! -e "$1/state/etc-baseline.new" ]' _ "${EA}" "${rc}"
mkdir -p "${EA}/state2"
QUARKOS_STATE="${EA}/state2" OSTREE="${EA}/ostree-broken" th etc scan > /dev/null 2>&1 || true
check "etc: the first scan with an ostree that fails makes no baseline" [ ! -e "${EA}/state2/etc-baseline" ]
# the du of the shell: alone it sums up the present folder, with arguments it is the real du
DU="${T}/du"
mkdir -p "${DU}/big" "${DU}/small"
head -c 300000 /dev/zero > "${DU}/big/f"
head -c 2000 /dev/zero > "${DU}/small/f"
check "shell: du with an argument is the real du" bash -c 'eval "$(sed -n "/^du() {/,/^}/p" "$2")"; out=$(du -sh "$1/big" 2>&1); case "$out" in *"$1/big"*) [ "$(printf "%s\n" "$out" | wc -l)" = 1 ] ;; *) false ;; esac' _ "${DU}" "${SF}/etc/quarkos/zsh-aliases.zsh"
check "shell: du alone lists the folders of the present one, the biggest first" bash -c 'eval "$(sed -n "/^du() {/,/^}/p" "$2")"; cd "$1" && [ "$(du | head -n1 | cut -f2)" = big ]' _ "${DU}" "${SF}/etc/quarkos/zsh-aliases.zsh"
check "shell: du is a function, not an alias that puts arguments after head" bash -c '! grep -q "^alias du=" "$1"' _ "${SF}/etc/quarkos/zsh-aliases.zsh"

# cat is bat: the image's cache and theme unless the account has its own
BT="${T}/bat"
mkdir -p "${BT}/bin" "${BT}/home"
cat > "${BT}/bin/bat" << 'X'
#!/bin/sh
echo "theme=${BAT_THEME-unset} cache=${BAT_CACHE_PATH-unset} args=$*"
X
chmod +x "${BT}/bin/bat"
bat_run() { # bat_run SHELLFLAGS COMMAND
    env -u BAT_THEME -u BAT_CACHE_PATH -u BAT_CONFIG_PATH -u XDG_CONFIG_HOME -u XDG_CACHE_HOME HOME="${BT}/home" PATH="${BT}/bin:${PATH}" \
        bash --norc --noprofile "$1" "shopt -s expand_aliases; . '${SF}/etc/profile.d/quarkos-bat.sh'; eval '$2'" 2> /dev/null
}
out=$(bat_run -ic 'cat x')
check "shell: cat is bat without frame, numbers, pager or hard wrapping" has "${out}" "args=--paging=never --style=plain --wrap=never --color=auto x"
check "shell: bat reads the theme of the image from its cache" has "${out}" "theme=quarkos cache=/usr/share/quarkos/bat"
check "shell: a script's cat stays cat" bash -c '! grep -q "args=" <<< "$1"' _ "$(bat_run -c 'alias cat')"
mkdir -p "${BT}/home/.config/bat"
echo '--theme=ansi' > "${BT}/home/.config/bat/config"
check "shell: a theme in the bat config of the account wins" has "$(bat_run -ic 'bat x')" "theme=unset cache=/usr/share/quarkos/bat"
rm -r "${BT}/home/.config"
check "shell: bat cache writes the account's own cache" has "$(bat_run -ic 'bat cache --build')" "cache=unset"
mkdir -p "${BT}/home/.cache/bat"
touch "${BT}/home/.cache/bat/themes.bin"
check "shell: a bat cache of the account is used instead" has "$(bat_run -ic 'bat x')" "theme=unset cache=unset"
check "shell: the bat themes hold terminal colour numbers only, so printed text follows the theme" bash -c '! grep -hoE "#[0-9a-fA-F]{6,8}" "$1"/usr/share/quarkos/themes/*/*/bat.tmTheme | grep -vqE "^#(0|1)[0-9a-f]000000$|^#00000001$"' _ "${SF}"
check "etc: a verb it does not know is a usage error" [ "$(etc nope > /dev/null; echo $?)" = 2 ]
check "etc: --help is short and names the verbs" bash -c 'out="$1"; [ "$(wc -l <<< "$out")" -lt 16 ] && grep -q accept <<< "$out" && grep -q scan <<< "$out"' _ "$(etc --help)"
check "etc: the daily timer's unit runs the dispatcher with the scan verb" grep -q '^ExecStart=/usr/bin/quarkos check etc scan$' "${SF}/usr/lib/systemd/system/quarkos-etc-drift.service"
check "etc: and the dispatcher hands it to the program" grep -q 'etc) run etc' "${SF}/usr/bin/quarkos"

# quarkos check audit: on an empty tree everything is missing, enough to see its shapes
AU="${T}/audit"
mkdir -p "${AU}/root"
au() { # au ARGS...: the audit of the empty tree, plain text, the letters of the console
    LC_ALL=C COLUMNS=64 TERM=xterm QUARKOS_UI_COLOR="${QUARKOS_UI_COLOR:-0}" NO_COLOR=1 QUARKOS_SHARE="${SF}/usr/share/quarkos" QUARKOS_ROOT="${AU}/root" \
        bash "${SF}/usr/libexec/quarkos/cmd/audit" "$@" 2>&1
}
au --static > "${AU}/human"
au --static --all > "${AU}/all"
au --static --plain > "${AU}/plain"
check "audit: the exit status is 1 when something fails" [ "$(au --static > /dev/null; echo $?)" = 1 ]
check "audit: the first line is the title" [ "$(head -n1 "${AU}/human" | cut -c1-19)" = "quarkos check audit" ]
check "audit: the summary has three lines: passed, skipped, failed" bash -c 'sed -n 3,5p "$1" | grep -q "^ok [0-9]* passed" && sed -n 3,5p "$1" | grep -q "skipped" && sed -n 3,5p "$1" | grep -q "^x [0-9]* failed"' _ "${AU}/human"
check "audit: a failure gets its text, why and fix" bash -c 'grep -q "^x missing /" "$1" && grep -q "^  why   " "$1" && grep -q "^  fix   " "$1"' _ "${AU}/human"
check "audit: nothing that passed is spelled out" bash -c '! grep -q "^ok [a-z/]" "$1"' _ "${AU}/human"
check "audit: the default says how to see every check" has "$(cat "${AU}/human")" "quarkos check audit --all"
check "audit: --all lists every check, one line each, so it is much longer" [ "$(wc -l < "${AU}/all")" -gt "$(($(wc -l < "${AU}/human") + 20))" ]
check "audit: --all names the sections" has "$(cat "${AU}/all")" "Kernel arguments (A)"
# below the title: it names the tree under test, whose path is as long as the temporary folder's
check "audit: no line is longer than 64 columns" [ "$(tail -n +2 "${AU}/human" | longest)" -le 64 ]
check "audit: no line of --all is longer than 64 columns" [ "$(tail -n +2 "${AU}/all" | longest)" -le 64 ]
check "audit: --plain is the old list: indented FAIL lines under section names" bash -c 'grep -q "^  FAIL  missing /" "$1" && grep -q "^Kernel arguments (A)$" "$1"' _ "${AU}/plain"
check "audit: --plain ends with the line that quarkos-control and the CI read" bash -c 'tail -n1 "$1" | grep -qE "^[0-9]+ OK, [0-9]+ FAIL, [0-9]+ SKIP$"' _ "${AU}/plain"
check "audit: --plain has nothing but section names, check lines and the total" bash -c '! grep -vE "^$|^  (OK|FAIL|SKIP)  |^[0-9]+ OK, |^[A-Za-z]" "$1"' _ "${AU}/plain"
check "audit: --plain has no colour even when it is asked for" bash -c '! LC_ALL=C QUARKOS_UI_COLOR=1 QUARKOS_SHARE="$1/usr/share/quarkos" QUARKOS_ROOT="$2" bash "$1/usr/libexec/quarkos/cmd/audit" --static --plain | grep -q "$(printf "\033")"' _ "${SF}" "${AU}/root"
check "audit: the CI grep for ' 0 FAIL' reads the total of the plain list" bash -c 'echo "12 OK, 0 FAIL, 3 SKIP" | grep -q " 0 FAIL" && ! echo "12 OK, 10 FAIL, 3 SKIP" | grep -q " 0 FAIL"'
# the promised kernel arguments and settings, and the mode of SELinux, are checked on a tree with
# the real files of the image: the audit passes on it, and fails when a promise is taken out
AR="${T}/audit-real"
mkdir -p "${AR}/usr/lib" "${AR}/etc/selinux"
cp -a "${SF}/usr/lib/bootc" "${SF}/usr/lib/sysctl.d" "${AR}/usr/lib/"
printf 'SELINUX=enforcing\nSELINUXTYPE=targeted\n' > "${AR}/etc/selinux/config"
# the signature policy and the keys it names, as they are in the image
mkdir -p "${AR}/etc/containers" "${AR}/etc/pki"
cp -a "${SF}/etc/containers/policy.json" "${SF}/etc/containers/registries.d" "${AR}/etc/containers/"
cp -a "${SF}/etc/pki/containers" "${AR}/etc/pki/"
aur() { # the audit of that tree, plain
    LC_ALL=C COLUMNS=64 TERM=xterm QUARKOS_UI_COLOR=0 NO_COLOR=1 QUARKOS_SHARE="${SF}/usr/share/quarkos" QUARKOS_ROOT="${AR}" \
        bash "${SF}/usr/libexec/quarkos/cmd/audit" --static --plain 2>&1
}
aur > "${AR}/out-good"
check "audit: the real kernel arguments pass, all promised ones are in the list" grep -q "OK    all 17 promised arguments are in the list" "${AR}/out-good"
check "audit: the real sysctl settings pass, all promised ones are in the list" grep -q "OK    all 34 promised settings are in the list" "${AR}/out-good"
check "audit: the real container policy passes, with the key lists of the testing tags" grep -q "OK    container policy: default reject" "${AR}/out-good"
check "audit: SELinux set to enforcing and targeted passes" bash -c 'grep -q "OK    SELinux is set to enforcing" "$1" && grep -q "OK    the SELinux policy is targeted" "$1"' _ "${AR}/out-good"
sed -i '/lockdown=integrity/d' "${AR}/usr/lib/bootc/kargs.d/20-quarkos-hardening.toml"
sed -i '/kernel.io_uring_disabled/d' "${AR}/usr/lib/sysctl.d/55-quarkos-hardening.conf"
printf 'SELINUX=permissive\nSELINUXTYPE=targeted\n' > "${AR}/etc/selinux/config"
rm -f "${AR}/etc/pki/containers/quarkos-cosign-testing.pub"
aur > "${AR}/out-bad"
check "audit: a kernel argument taken out of the file fails" grep -q "FAIL  kernel argument lockdown=integrity is not in the image's list" "${AR}/out-bad"
check "audit: a setting taken out of the file fails" grep -q "FAIL  setting kernel.io_uring_disabled=2 is not in the image's list" "${AR}/out-bad"
check "audit: a key of a key list that is missing fails, and names the file and the scope" grep -q "FAIL  container policy: the signing key /etc/pki/containers/quarkos-cosign-testing.pub of ghcr.io/htcosta/quarkos:testing is missing" "${AR}/out-bad"
check "audit: SELinux set to permissive fails" grep -q "FAIL  /etc/selinux/config does not say SELINUX=enforcing" "${AR}/out-bad"
# the file capabilities under /usr: exactly five files, with a fake getcap that reads a list
mkdir -p "${AR}/fake"
printf '%s\n' "${AR}/usr/bin/fusermount3 cap_sys_admin=ep" "${AR}/usr/bin/newgidmap cap_setgid=ep" \
    "${AR}/usr/bin/newuidmap cap_setuid=ep" "${AR}/usr/bin/sway cap_sys_nice=ep" \
    "${AR}/usr/bin/unix_chkpwd cap_dac_read_search,cap_audit_write=ep" > "${AR}/fake/caps.txt"
cat > "${AR}/fake/getcap" << 'X'
#!/bin/bash
f="$(dirname "$0")/caps.txt"
if [ "$1" = -r ]; then cat "$f"; else grep "^${1/\/sbin\//\/bin\/} " "$f"; fi
X
chmod +x "${AR}/fake/getcap"
aurc() { PATH="${AR}/fake:${PATH}" aur; }
aurc > "${AR}/out-caps-good"
check "audit: the five known files with a capability pass" grep -q "OK    only five files under /usr keep a file capability" "${AR}/out-caps-good"
echo "${AR}/usr/bin/arping cap_net_raw=p" >> "${AR}/fake/caps.txt"
aurc > "${AR}/out-caps-bad"
check "audit: a sixth file with a capability fails and is named" grep -q "FAIL  files with a capability: .*/usr/bin/arping .*expected" "${AR}/out-caps-bad"
# the temporary folders: the real unit files pass, and a mount without noexec fails
mkdir -p "${AR}/usr/lib/systemd/system" "${AR}/usr/share/user-tmpfiles.d" "${AR}/etc/mise" "${AR}/etc/systemd/system/sysinit.target.wants"
cp -a "${SF}/usr/lib/systemd/system/tmp.mount.d" "${SF}/usr/lib/systemd/system/var-tmp.mount" "${AR}/usr/lib/systemd/system/"
cp "${SF}/usr/share/user-tmpfiles.d/quarkos-go-tmp.conf" "${AR}/usr/share/user-tmpfiles.d/"
cp "${SF}/etc/mise/config.toml" "${AR}/etc/mise/"
ln -s "${AR}/usr/lib/systemd/system/var-tmp.mount" "${AR}/etc/systemd/system/sysinit.target.wants/var-tmp.mount"
aur > "${AR}/out-tmp-good"
check "audit: the real tmp.mount drop-in and var-tmp.mount pass" bash -c 'grep -q "OK    tmp.mount mounts /tmp nosuid and noexec" "$1" && grep -q "OK    var-tmp.mount mounts /var/tmp nosuid, nodev and noexec" "$1" && grep -q "OK    var-tmp.mount is enabled" "$1" && grep -q "OK    Go has a folder of its own" "$1"' _ "${AR}/out-tmp-good"
sed -i 's/,noexec//' "${AR}/usr/lib/systemd/system/var-tmp.mount" "${AR}/usr/lib/systemd/system/tmp.mount.d/50-quarkos-noexec.conf"
sed -i '/^GOTMPDIR/d' "${AR}/etc/mise/config.toml"
rm "${AR}/etc/systemd/system/sysinit.target.wants/var-tmp.mount"
aur > "${AR}/out-tmp-bad"
check "audit: a /tmp or /var/tmp mount without noexec fails" bash -c 'grep -q "FAIL  the tmp.mount drop-in does not say nosuid and noexec" "$1" && grep -q "FAIL  var-tmp.mount is missing or lacks its options" "$1"' _ "${AR}/out-tmp-bad"
check "audit: var-tmp.mount that is not enabled fails" grep -q "FAIL  var-tmp.mount is not enabled" "${AR}/out-tmp-bad"
check "audit: no GOTMPDIR fails" grep -q "FAIL  GOTMPDIR or its tmpfiles line is missing" "${AR}/out-tmp-bad"
# the bootupd rules: the real policy sources pass, and without the rule for the aleph file it fails
mkdir -p "${AR}/usr/share/quarkos"
cp -a "${SF}/usr/share/quarkos/selinux" "${AR}/usr/share/quarkos/"
aur > "${AR}/out-aleph-good"
check "audit: the real policy sources have the bootupd rules" grep -q "OK    SELinux: bootupd may read the file bootc writes at install time and mount the EFI partition" "${AR}/out-aleph-good"
sed -i '/allow bootupd_t default_t:file/d' "${AR}/usr/share/quarkos/selinux/quarkos.te"
aur > "${AR}/out-aleph-bad"
check "audit: a policy without the rule for the aleph file fails" grep -q "FAIL  quarkos.te lacks the rules for what bootupd does" "${AR}/out-aleph-bad"
# every promise of the docs that used to have no check, and the checks that passed for a weaker
# reason than their text: a copy of the whole tree, the audit of it, then one setting taken out at a
# time
AN="${T}/audit-all"
cp -a "${SF}" "${AN}"
mkdir -p "${AN}/etc/systemd/system/sockets.target.wants" "${AN}/etc/systemd/system/timers.target.wants" \
    "${AN}/etc/systemd/system/multi-user.target.wants" "${AN}/etc/systemd/user/timers.target.wants"
for l in sockets.target.wants/pcscd.socket timers.target.wants/quarkos-os-status.timer; do
    ln -s /dev/null "${AN}/etc/systemd/system/${l}"
done
ln -s /dev/null "${AN}/etc/systemd/user/timers.target.wants/quarkos-motd.timer"
mkdir -p "${AN}/etc/selinux"
printf '%s\n' 'SELINUX=enforcing' 'SELINUXTYPE=targeted' > "${AN}/etc/selinux/config"
aun() { # the audit of that tree, plain
    LC_ALL=C COLUMNS=64 TERM=xterm QUARKOS_UI_COLOR=0 NO_COLOR=1 QUARKOS_SHARE="${SF}/usr/share/quarkos" QUARKOS_ROOT="${AN}" \
        bash "${SF}/usr/libexec/quarkos/cmd/audit" --static --plain 2>&1
}
# the PAM files of the packages, with the line that build.sh puts first
mkdir -p "${AN}/usr/lib/pam.d" "${AN}/etc/pam.d"
printf '%s\n' '#%PAM-1.0' 'auth       include     quarkos-key' 'auth       substack    system-auth' > "${AN}/usr/lib/pam.d/greetd"
printf '%s\n' '#%PAM-1.0' 'auth       include     quarkos-key' 'auth       include      system-auth' > "${AN}/usr/lib/pam.d/polkit-1"
printf '%s\n' '#%PAM-1.0' 'auth       include     quarkos-key' 'auth       substack    system-auth' > "${AN}/usr/lib/pam.d/quarkos-lock"
printf '%s\n' '#%PAM-1.0' 'auth       include     quarkos-key' 'auth       required    pam_deny.so' > "${AN}/usr/lib/pam.d/quarkos-lock-key"
printf '%s\n' '#%PAM-1.0' 'auth sufficient pam_unix.so' > "${AN}/usr/lib/pam.d/system-auth"
aun > "${AN}/out-good"
for want in "OK    pcscd.socket enabled" "OK    quarkos-os-status.timer is enabled" \
    "OK    quarkos-motd.timer is enabled for users" "OK    chrony: 3 NTS sources, no plain NTP" "OK    chrony: at least two sources must agree" \
    "OK    chrony: no log of the clients" "OK    resolved: no fallback servers" "OK    resolved: DNSSEC is checked" \
    "OK    nftables.service reloads and stops only the quarkos table" "OK    input chain policy is drop" \
    "OK    faillock: 10 failures in 15 minutes" "OK    pwquality: 14 characters" "OK    the session and the greeter set GTK_A11Y=none" \
    "OK    the user services get NO_AT_BRIDGE and GTK_A11Y from sway" \
    "OK    quarkos status collects its data under MemoryHigh=400M" "OK    the slow scans of quarkos status run at most once in 11 hours" \
    "OK    greetd tries the key first" "OK    polkit-1 tries the key first" \
    "OK    quarkos-lock tries the key first (the PIN and the password are separate steps)" \
    "OK    quarkos-lock-key asks the key and nothing else" \
    "OK    the key stack has no nouserok and no alwaysok" "OK    the key needs its PIN as well as the touch" \
    "OK    pam_u2f is in quarkos-key only" "OK    run0 can reach the security key" \
    "OK    mise: paranoid mode" "OK    mise: nothing is installed by itself" "OK    NetworkManager leaves the Wi-Fi MAC address to iwd" \
    "OK    sway opens quarkos-control with Super+n" "OK    the global mise list is small (4 tools)" "OK    needed modules are allowed"; do
    check "audit: the real files pass: ${want#OK    }" grep -qF "${want}" "${AN}/out-good"
done
# the settings, taken out one at a time
sed -i 's/policy drop;/policy accept;/; 1i # policy drop' "${AN}/etc/nftables/quarkos.nft"
printf 'ExecStop=/usr/sbin/nft flush ruleset\n' >> "${AN}/usr/lib/systemd/system/nftables.service.d/quarkos.conf"
printf 'wifi.cloned-mac-address=stable-ssid\n' >> "${AN}/usr/lib/NetworkManager/conf.d/40-quarkos.conf"
sed -i '/ptbtime1/d; /nts.time.nl/d; /^minsources/d; /^noclientlog/d' "${AN}/etc/chrony.conf"
sed -i '/^FallbackDNS=/d; /^DNSSEC=/d' "${AN}/usr/lib/systemd/resolved.conf.d/20-quarkos-dot.conf"
sed -i '/^bindsym \$mod+n /d' "${AN}/usr/share/quarkos/sway/config"
sed -i '/^paranoid/d; /^minimum_release_age/d' "${AN}/etc/mise/config.toml"
printf 'a1 = "1.0"\na2 = "1.0"\na3 = "1.0"\na4 = "1.0"\na5 = "1.0"\n' >> "${AN}/etc/skel/.config/mise/config.toml"
sed -i 's/^deny = 10/deny = 3/' "${AN}/etc/security/faillock.conf"
sed -i 's/^minlen = 14/minlen = 8/' "${AN}/etc/security/pwquality.conf.d/10-quarkos.conf"
sed -i 's/ GTK_A11Y=none//' "${AN}/usr/libexec/quarkos/sway-session"
sed -i '/import-environment/s/ NO_AT_BRIDGE GTK_A11Y//g' "${AN}/usr/share/quarkos/sway/config"
sed -i '/^MemoryHigh=/d' "${AN}/usr/lib/systemd/user/quarkos-motd.service"
sed -i 's/:-39600/:-0/' "${AN}/usr/libexec/quarkos/quarkos-motd-gather"
rm "${AN}/etc/systemd/system/sockets.target.wants/pcscd.socket" "${AN}/etc/systemd/system/timers.target.wants/quarkos-os-status.timer" \
    "${AN}/etc/systemd/user/timers.target.wants/quarkos-motd.timer"
mkdir -p "${AN}/usr/lib/modprobe.d"
printf 'install uvcvideo /bin/false\n' >> "${AN}/usr/lib/modprobe.d/quarkos-blacklist.conf"
# the key: nouserok and a service that does not try it first
sed -i 's/pinverification=1/pinverification=1 nouserok/' "${AN}/usr/lib/pam.d/quarkos-key"
sed -i '/quarkos-key/d' "${AN}/usr/lib/pam.d/greetd"
sed -i '/quarkos-key/d' "${AN}/usr/lib/pam.d/quarkos-lock"
sed -i 's/required    pam_deny.so/substack    system-auth/' "${AN}/usr/lib/pam.d/quarkos-lock-key"
printf '%s\n' 'auth sufficient pam_u2f.so authfile=/etc/u2f_mappings' >> "${AN}/usr/lib/pam.d/system-auth"
sed -i '/^PrivateDevices=no/d' "${AN}/usr/lib/systemd/system/polkit-agent-helper@.service.d/10-quarkos-key.conf"
aun > "${AN}/out-bad"
for want in "FAIL  the input chain of ${AN}/etc/nftables/quarkos.nft does not have 'policy drop'" \
    "FAIL  nftables.service.d/quarkos.conf is missing or can flush other tables" "FAIL  the Wi-Fi MAC address is not left to iwd" \
    "FAIL  chrony.conf: 1 NTS sources (three promised)" "FAIL  chrony.conf lacks minsources 2" "FAIL  chrony.conf lacks noclientlog" \
    "FAIL  20-quarkos-dot.conf lacks an empty FallbackDNS=" "FAIL  20-quarkos-dot.conf lacks DNSSEC=allow-downgrade" \
    "FAIL  the first auth line of greetd is not 'auth include quarkos-key'" \
    "FAIL  the first auth line of quarkos-lock is not 'auth include quarkos-key'" \
    "FAIL  the auth lines of quarkos-lock-key are not the key and then pam_deny" \
    "FAIL  quarkos-key has nouserok or alwaysok: a user with no key would be let in" \
    "FAIL  pam_u2f is used outside quarkos-key" \
    "FAIL  polkit-agent-helper@.service cannot reach the security key" \
    "FAIL  the sway config does not bind Super+n" "FAIL  /etc/mise/config.toml lacks paranoid = true" \
    "FAIL  the global mise list has 9 tools" "FAIL  faillock.conf lacks deny = 10" "FAIL  pwquality 10-quarkos.conf lacks minlen = 14" \
    "FAIL  GTK_A11Y=none is missing" "FAIL  the sway config does not hand NO_AT_BRIDGE and GTK_A11Y" \
    "FAIL  quarkos-motd.service lacks MemoryHigh=400M" "FAIL  quarkos-motd-gather does not limit its scans" \
    "FAIL  pcscd.socket is not enabled" "FAIL  quarkos-os-status.timer is not enabled" \
    "FAIL  quarkos-motd.timer is not enabled for users" "FAIL  uvcvideo must not be blocked"; do
    check "audit: taken out, it fails: ${want#FAIL  }" grep -qF -- "${want}" "${AN}/out-bad"
done
check "audit: a failed module check is not followed by a green line about the modules" bash -c '! grep -q "OK    needed modules are allowed" "$1"' _ "${AN}/out-bad"
# a stable-ssid line next to preserve is a contradiction, the old check passed on it
check "audit: the dead stable-ssid line is gone from the real file" bash -c '! grep -q "^wifi.cloned-mac-address=" "$1"' _ "${SF}/usr/lib/NetworkManager/conf.d/40-quarkos.conf"
# the per-module check of a running system: modprobe uses the first install line of a module and
# prints names with underscores
eval "$(sed -n '/^unblocked_modules() {/,/^}/p' "${SF}/usr/libexec/quarkos/cmd/audit")"
printf '%s\n' 'install n-hdlc /bin/false' 'install sctp /bin/false' 'install dccp /bin/false' 'install tipc /bin/false' > "${AN}/list.txt"
printf '%s\n' 'install n_hdlc /bin/false' 'install sctp /bin/true' 'install sctp /bin/false' 'install dccp /bin/false' 'install other /bin/false' > "${AN}/config.txt"
check "audit: a module with a first install line that is not /bin/false is unblocked, and a missing one too" [ "$(unblocked_modules "${AN}/list.txt" "${AN}/config.txt")" = "sctp tipc" ]
check "audit: hyphens and underscores are the same module" [ "$(unblocked_modules "${AN}/list.txt" "${AN}/config.txt" | grep -c n_hdlc)" = 0 ]
printf '%s\n' 'install n_hdlc /bin/false' 'install sctp /bin/false' 'install sctp /bin/true' 'install dccp /bin/false' 'install tipc /bin/false' > "${AN}/config.txt"
check "audit: a later install line does not matter, modprobe uses the first" [ -z "$(unblocked_modules "${AN}/list.txt" "${AN}/config.txt")" ]
# the initramfs: a fake lsinitrd lists its dracut modules, with and without the three left out
mkdir -p "${AN}/fake-initrd" "${AN}/usr/lib/modules/6.0.0"
: > "${AN}/usr/lib/modules/6.0.0/initramfs.img"
printf '%s\n' '#!/bin/bash' 'if [ "$1" = -m ]; then cat "$(dirname "$0")/mods.txt"; else printf "%s\n" libcryptsetup-token-systemd-tpm2.so libtss2-esys.so libtss2-tcti-device.so plymouth/label-freetype.so usr/share/fonts/Plymouth.ttf; fi' > "${AN}/fake-initrd/lsinitrd"
chmod +x "${AN}/fake-initrd/lsinitrd"
printf 'dracut modules:\nsystemd\nbtrfs\ncrypt\n' > "${AN}/fake-initrd/mods.txt"
PATH="${AN}/fake-initrd:${PATH}" aun > "${AN}/out-initrd-good"
printf 'lvm\n' >> "${AN}/fake-initrd/mods.txt"
PATH="${AN}/fake-initrd:${PATH}" aun > "${AN}/out-initrd-bad"
check "audit: an initramfs without lvm, mdraid and dmraid passes" grep -q "OK    the initramfs is built without the lvm, mdraid and dmraid modules" "${AN}/out-initrd-good"
check "audit: an initramfs with the lvm module fails and names it" grep -q "FAIL  the initramfs holds dracut modules that the image leaves out: lvm" "${AN}/out-initrd-bad"
# rpm that cannot answer: one SKIP, no green line for a package that was never looked for
mkdir -p "${AN}/rpm-blind" "${AN}/rpm-ok"
printf '#!/bin/bash\nexit 127\n' > "${AN}/rpm-blind/rpm"
printf '%s\n' '#!/bin/bash' 'for a in "$@"; do [ "$a" = -a ] && { echo somepkg-1.0-1; exit 0; }; done' \
    'pkg="${*: -1}"; [ "$pkg" = wpa_supplicant ] && { echo "$pkg-2.0"; exit 0; }; exit 1' > "${AN}/rpm-ok/rpm"
chmod +x "${AN}/rpm-blind/rpm" "${AN}/rpm-ok/rpm"
PATH="${AN}/rpm-blind:${PATH}" aun > "${AN}/out-blind"
PATH="${AN}/rpm-ok:${PATH}" aun > "${AN}/out-rpm"
check "audit: when rpm cannot answer, the package checks are a SKIP" grep -q "SKIP  rpm cannot read the package database" "${AN}/out-blind"
check "audit: when rpm cannot answer, no package is reported as absent" bash -c '! grep -q "OK    package .* is not in the image" "$1"' _ "${AN}/out-blind"
check "audit: when rpm answers, a package that is there fails" grep -q "FAIL  package wpa_supplicant is in the image" "${AN}/out-rpm"
check "audit: when rpm answers, a package that is not there passes" grep -q "OK    package passim is not in the image" "${AN}/out-rpm"
check "audit: a resolver in opportunistic or off mode is a failure, not a skip" bash -c 'grep -q "opportunistic | off) fail" "$1"' _ "${SF}/usr/libexec/quarkos/cmd/audit"
check "audit: no section is called Phase 2a" bash -c '! grep -q "Phase 2a" "$1"' _ "${SF}/usr/libexec/quarkos/cmd/audit"
check "iso: the stage installs the GNU tools that the builder uses, which the Wolfi container does not have" bash -c 'grep -qE "^# apk: .*[[:space:]]coreutils([[:space:]]|$)" "$1" && grep -qE "^# apk: .*[[:space:]]gnutar([[:space:]]|$)" "$1"' _ "${SF}/../ci/stages/iso.sh"
check "iso: the stage runs the builder's containers without cgroups, as the container has none to give" grep -q '^export PODMAN_RUN_OPTS=--cgroups=disabled$' "${SF}/../ci/stages/iso.sh"
check "iso: every podman run and create of the builder takes those options" bash -c '! grep -E "\\\$PODMAN (run|create)" "$1" | grep -v "PODMAN_RUN_OPTS"' _ "${SF}/../installer/build-iso.sh"
check "audit: the stage of the CI asks for the plain list" grep -q 'check audit --static --plain' "${SF}/../ci/stages/audit.sh"
check "audit: it names no program that was renamed" bash -c '! grep -nE "usr/bin/quarkos-(dns|mise|recipes|tpm|etc-drift|wallpaper|theme-switch|theme|home|disk|lock|view|screenshot|workspace|status|tools|setup|etc|channel|idle|osd)|run0 quarkos-audit" "$1"' _ "${SF}/usr/libexec/quarkos/cmd/audit"
check "audit: an option it does not know is a usage error" [ "$(au --nope > /dev/null; echo $?)" = 2 ]
check "audit: --help is short" [ "$(au --help | wc -l)" -lt 16 ]
out="$(QUARKOS_UI_COLOR=1 au --static)"
check "audit: with colour forced the failure is the terminal's red" has "${out}" $'\033[31mx\033[0m'
: > "${TH}/run0.log"
check "audit: --root asks for root once, in a unit that has a name, and runs the audit again" bash -c '
    QUARKOS_TEST_RUN0="$1/run0.log" QUARKOS_TEST_ROOTBIN="$1/bin" PATH="$1/user:$1/bin:$PATH" LC_ALL=C QUARKOS_SHARE="$2/usr/share/quarkos" QUARKOS_ROOT="$3" \
        bash "$2/usr/libexec/quarkos/cmd/audit" --root --static --plain > /dev/null 2>&1; grep -q -- "--unit=quarkos-run-audit --background= .*cmd/audit --root --static --plain" "$1/run0.log"' _ "${TH}" "${SF}" "${AU}/root"

# trash-it: the trash of a scratch folder; a dot file is an item like any other
TR="${T}/trash"
TW="${T}/trashwork"
mkdir -p "${TW}"
tr_() { QUARKOS_TRASH="${TR}" QUARKOS_TRASH_HOME="${TW}" "${SF}/usr/bin/trash-it" "$@" 2>&1; }
tr_name() { tr_ --report | awk -F'\t' -v w="$1" '$1 == "item" && index($2, w) == 1 {print $2; exit}'; }
printf 'plain\n' > "${TW}/plain.txt"
printf 'SECRET=1\n' > "${TW}/.env"
mkdir -p "${TW}/.git/objects" "${TW}/with space"
printf 'x\n' > "${TW}/.git/objects/a"
printf 'y\n' > "${TW}/with space/f"
for prot in /usr/bin /var/lib /usr /home /etc; do
    [ -e "${prot}" ] || continue
    out="$(tr_ "${prot}")"
    check "trash-it: ${prot} is refused" has "${out}" "too important"
    check "trash-it: ${prot} is still there" [ -e "${prot}" ]
done
# is_protected on its own, so the paths do not have to exist (/var/home does not, on this machine)
isp() { bash -c 'TRASH=/nowhere/trash HOME_DIR=/nowhere/me; eval "$(sed -n "/^is_protected()/,/^}/p" "$1")"; is_protected "$2"' _ "${SF}/usr/bin/trash-it" "$1"; }
for prot in /usr/bin /var/lib /home/alice /var/home/alice /var/home; do
    check "trash-it: ${prot} is protected" isp "${prot}"
done
for free in /usr/bin/x /var/lib/x/y /home/alice/f /var/home/alice/f /var/home/alice/a/b /opt/x /srv/data/x; do
    check "trash-it: ${free} is not" bash -c '! "$@"' _ isp "${free}"
done
check "trash-it: an ordinary file moves to the trash and says so" has "$(tr_ "${TW}/plain.txt")" "Trashed"
check "trash-it: the file is gone from where it was" [ ! -e "${TW}/plain.txt" ]
tr_ "${TW}/.env" > /dev/null
tr_ -r "${TW}/.git" > /dev/null
tr_ -r "${TW}/with space" > /dev/null
out="$(tr_ --list)"
check "trash-it: --list shows an ordinary file with where it came from" has "${out}" "plain.txt_"
check "trash-it: --list shows a trashed dot file (it was invisible)" has "${out}" ".env_"
check "trash-it: --list shows a trashed dot folder" has "${out}" ".git_"
check "trash-it: --list shows a name with a space" has "${out}" "with space_"
check "trash-it: the list does not show the bookkeeping folders" bash -c '! grep -qE "[ ](\.info|\.stat)( |$)" <<< "$1"' _ "${out}"
check "trash-it: --size counts the dot items too" has "$(tr_ --size)" "4 items"
check "trash-it: --report has the total with the dot items" bash -c 'grep -q "^total	[0-9]*	4$" <<< "$1"' _ "$(tr_ --report)"
check "trash-it: --report has one item line per item with the original path" bash -c '[ "$(grep -c "^item	" <<< "$1")" = 4 ] && grep -q "	${2}/.env$" <<< "$1"' _ "$(tr_ --report)" "${TW}"
env_name="$(tr_name .env_)"
check "trash-it: a dot item is found by name" [ -n "${env_name}" ]
tr_ --restore "${env_name}" > /dev/null
check "trash-it: --restore puts a dot file back where it was, with its content" [ "$(cat "${TW}/.env" 2> /dev/null)" = "SECRET=1" ]
check "trash-it: ... and it is no longer in the trash" hasnt "$(tr_ --list)" ".env_"
git_name="$(tr_name .git_)"
tr_ --restore "${git_name}" > /dev/null
check "trash-it: a dot folder is restored whole" [ "$(cat "${TW}/.git/objects/a" 2> /dev/null)" = x ]
printf 'new\n' > "${TW}/plain.txt"
check "trash-it: --restore does not overwrite what is there" has "$(tr_ --restore "$(tr_name plain.txt_)")" "exists already"
check "trash-it: --restore of the bookkeeping folder is refused" has "$(tr_ --restore .info)" "is not in the trash"
check "trash-it: --restore of a path is refused" has "$(tr_ --restore ../x)" "is not in the trash"
tr_ "${TW}/.env" > /dev/null
purge_name="$(tr_name .env_)"
check "trash-it: the dot item to purge is found" [ -n "${purge_name}" ]
tr_ --purge "${purge_name}" > /dev/null
check "trash-it: --purge deletes a dot item for good" [ ! -e "${TR}/${purge_name}" ]
tr_ -r "${TW}/.git" > /dev/null 2>&1
tr_ --empty -y > /dev/null
left="$(find "${TR}" -mindepth 1 -maxdepth 1 ! -name .info ! -name .stat -printf '%f\n')"
check "trash-it: --empty -y deletes everything, dot items too" [ -z "${left}" ]
check "trash-it: after --empty the count is zero" has "$(tr_ --size)" "0 items"
check "trash-it: the home folder is refused" has "$(tr_ "${TW}")" "too important"
check "trash-it: a top level system folder is refused" has "$(tr_ /etc)" "too important"
check "trash-it: a missing file is an error with a message" bash -c 'out=$(QUARKOS_TRASH="$1" "$2" "$3/nope" 2>&1); rc=$?; [ "$rc" = 1 ] && grep -q "No such file" <<< "$out"' _ "${TR}" "${SF}/usr/bin/trash-it" "${TW}"
check "trash-it: rm -f of a missing file says nothing and succeeds" bash -c 'out=$(QUARKOS_TRASH="$1" "$2" -f "$3/nope" 2>&1); [ -z "$out" ]' _ "${TR}" "${SF}/usr/bin/trash-it" "${TW}"

# the Brave starting point of a new account (a profile made from /etc/skel)
BS="${SF}/etc/skel/.config/BraveSoftware/Brave-Origin"
check "brave: a new profile has a First Run file, so Brave shows no welcome tour" [ -e "${BS}/First Run" ]
check "brave: a new profile draws web text in Inter and code in the terminal font" python3 -c '
import json, sys
f = json.load(open(sys.argv[1]))["webkit"]["webprefs"]["fonts"]
assert f["standard"] == f["sansserif"] == {"Zyyy": "Inter"}, f
assert f["fixed"] == {"Zyyy": "JetBrainsMono Nerd Font Mono"}, f
' "${BS}/Default/Preferences"
check "fonts: the image installs an emoji font, or emoji are empty boxes" grep -qE '^ +google-noto-color-emoji-fonts \\$' "${SF}/../build_files/build.sh"
check "brave: the bookmarks file is valid and has the quarkos docs in the bar" python3 -c '
import json, sys
b = json.load(open(sys.argv[1]))
bar = b["roots"]["bookmark_bar"]["children"]
assert [x["url"] for x in bar] == ["https://quarkos.org/start/what-is-quarkos/"], bar
assert len({x["guid"] for x in bar} | {r["guid"] for r in b["roots"].values()}) == 4
' "${BS}/Default/Bookmarks"
check "brave: the bookmarks bar is hidden by a recommended policy, so Ctrl+Shift+B still works" python3 -c '
import json, sys
assert json.load(open(sys.argv[1])) == {"BookmarkBarEnabled": False}
' "${SF}/etc/brave/policies/recommended/20-quarkos-defaults.json"
check "brave: the open address box is the toolbar mixed toward the text, like the idle field" python3 - "${SF}" << 'X'
import json, sys, zipfile, glob
for crx in glob.glob(sys.argv[1] + "/usr/share/quarkos/themes/*/*/brave.crx"):
    data = open(crx, "rb").read()
    z = zipfile.ZipFile(__import__("io").BytesIO(data[data.index(b"PK\x03\x04"):]))
    c = json.loads(z.read("manifest.json"))["theme"]["colors"]
    # the toolbar mixed a little toward the text colour: between the two, nearer the toolbar
    for o, t, x in zip(c["omnibox_background"], c["toolbar"], c["tab_text"]):
        assert min(t, x) <= o <= max(t, x) and abs(o - t) < abs(o - x) and o != t, (crx, c)
X
# a failing command in the middle of an && list does not stop a `set -e` script: the audit of the
# tool policy must be a command of its own, or the build goes on when it fails
check "build: set -e does not stop a failing command in the middle of an && list (why the audit is not one)" bash -c 'out=$(bash -c "set -e; false && true && true; echo continues"); [ "$out" = continues ]'
check "build: the audit of the tool policy is a command of its own" grep -qx 'HOME="${SKELHOME}" /usr/bin/quarkos tools audit' "${SF}/../build_files/build.sh"
check "build: no && list in build.sh puts the audit of the tool policy in the middle" bash -c '! grep -nE "&&.*quarkos tools audit.*&&" "$1"' _ "${SF}/../build_files/build.sh"
check "build: q is a link to quarkos, next to qctl" grep -q '^ln -s quarkos /usr/bin/q$' "${SF}/../build_files/build.sh"

# the sway title bars: tabs and stacks outlined, the title from the shell
SC="${SF}/usr/share/quarkos/themes/iris/dark/sway-colors.conf"
check "sway: the title bars are taller, outlined and aligned left" bash -c 'g="$1/usr/share/quarkos/sway/config"; grep -q "^titlebar_padding 12 6" "$g" && grep -q "^titlebar_border_thickness 1" "$g" && grep -q "^title_align left" "$g"' _ "${SF}"
check "zsh: the line editor does not ring the bell for its own errors" grep -q "^unsetopt BEEP" "${SF}/etc/quarkos/zshrc"
check "zsh: the title is the folder at the prompt and the command while it runs" bash -c 'z="$1/etc/quarkos/zshrc"; grep -q "precmd_functions+=(_quarkos_title_idle)" "$z" && grep -q "preexec_functions+=(_quarkos_title_run)" "$z"' _ "${SF}"

# sway-focus-fade: the window in focus at full strength, the others at the level, hidden tabs too
FD="${T}/fade"
mkdir -p "${FD}/home"
cat > "${FD}/swaymsg" << 'X'
#!/bin/bash
case "$*" in
    "-t get_tree") cat "$(dirname "$0")/tree.json" ;;
    "-m -t subscribe"*) exit 0 ;;
    *) echo "$*" >> "$(dirname "$0")/cmds" ;;
esac
X
chmod +x "${FD}/swaymsg"
cat > "${FD}/tree.json" << 'X'
{"type":"root","nodes":[{"type":"workspace","layout":"splith","focus":[11,20],"nodes":[
  {"type":"con","id":10,"pid":100,"focused":false},
  {"type":"con","id":11,"layout":"tabbed","focus":[13,12,14],"nodes":[
    {"type":"con","id":12,"pid":120,"focused":false},
    {"type":"con","id":13,"pid":130,"focused":true},
    {"type":"con","id":14,"pid":140,"focused":false}]},
  {"type":"con","id":20,"layout":"tabbed","focus":[21,22],"nodes":[
    {"type":"con","id":21,"pid":210,"focused":false},
    {"type":"con","id":22,"pid":220,"focused":false}]}],
  "floating_nodes":[{"type":"floating_con","id":30,"pid":300,"focused":false}]}]}
X
fade() { rm -f "${FD}/cmds"; (cd "${FD}" && HOME="${FD}/home" SWAYMSG="${FD}/swaymsg" bash "${SF}/usr/libexec/quarkos/sway-focus-fade" < /dev/null > /dev/null 2>&1); cat "${FD}/cmds" 2> /dev/null; }
out="$(fade)"
check "fade: the window in focus is at full strength" has "${out}" "[con_id=13] opacity 1;"
check "fade: a tile that is not in focus is at 0.6" has "${out}" "[con_id=10] opacity 0.6;"
check "fade: a floating window too" has "${out}" "[con_id=30] opacity 0.6"
check "fade: the front tab of a group that is not in focus fades" has "${out}" "[con_id=21] opacity 0.6;"
check "fade: the tabs that are not shown stay at full strength, so their titles are readable" has "${out}" "[con_id=12] opacity 1; [con_id=13]"
check "fade: and the hidden tab of the other group" has "${out}" "[con_id=22] opacity 1;"
mkdir -p "${FD}/home/.config/quarkos"
echo 0.8 > "${FD}/home/.config/quarkos/fade.conf"
check "fade: the level comes from fade.conf" has "$(fade)" "[con_id=10] opacity 0.8;"
echo 5 > "${FD}/home/.config/quarkos/fade.conf"
check "fade: a value that is not a level is ignored" has "$(fade)" "[con_id=10] opacity 0.6;"
echo 1 > "${FD}/home/.config/quarkos/fade.conf"
check "fade: 1 switches it off" has "$(fade)" "[con_id=10] opacity 1;"
check "sway config: the fade program is started" grep -q '^exec /usr/libexec/quarkos/sway-focus-fade' "${SF}/usr/share/quarkos/sway/config"
SC="${SF}/usr/share/quarkos/themes/iris/dark/sway-colors.conf"
check "sway: one normal line on every tab and window" bash -c '[ "$(grep -c "^client\.\(focused\|focused_inactive\|unfocused\|urgent\)  *#44464A " "$1")" = 4 ]' _ "${SC}"
check "sway: the tab in focus is the solid accent with the text of the active workspace" grep -q '^client.focused  *#44464A #8E9AFF #0D0E11 ' "${SC}"
check "sway: the other tabs have the fill of an inactive workspace button and full text" grep -q '^client.unfocused  *#44464A #16171A #E6E8EB ' "${SC}"
check "sway: a bell gives the tab the soft error fill" grep -q '^client.urgent  *#44464A #2A1B19 #CD948F ' "${SC}"

# quarkos system dns status: which links have DNS servers of their own, and which claims every name
D="${T}/dns"
mkdir -p "${D}/bin"
cat > "${D}/bin/resolvectl" << 'X'
#!/bin/sh
cat "${QUARKOS_TEST_STATUS}"
X
chmod +x "${D}/bin/resolvectl"
cat > "${D}/status-vpn" << 'X'
Global
         Protocols: -LLMNR -mDNS +DNSOverTLS DNSSEC=allow-downgrade/unsupported
  resolv.conf mode: stub
Current DNS Server: 1.1.1.3#family.cloudflare-dns.com
       DNS Servers: 1.1.1.3#family.cloudflare-dns.com 1.0.0.3#family.cloudflare-dns.com
                    9.9.9.9#dns.quad9.net
        DNS Domain: ~.

Link 2 (enp0s3)
    Current Scopes: DNS
         Protocols: +DefaultRoute -LLMNR -mDNS DNSOverTLS=opportunistic
Current DNS Server: 10.0.2.3
       DNS Servers: 10.0.2.3
        DNS Domain: home.lan

Link 3 (wt0)
    Current Scopes: DNS
         Protocols: +DefaultRoute -LLMNR -mDNS -DNSOverTLS
       DNS Servers: 100.64.0.1
                    100.64.0.2
        DNS Domain: ~.
                    corp.test

Link 4 (docker0)
    Current Scopes: none
         Protocols: -DefaultRoute
X
cat > "${D}/status-quiet" << 'X'
Global
         Protocols: -LLMNR -mDNS +DNSOverTLS DNSSEC=allow-downgrade/unsupported
        DNS Domain: ~.

Link 2 (enp0s3)
    Current Scopes: DNS
         Protocols: +DefaultRoute -LLMNR -mDNS DNSOverTLS=opportunistic
       DNS Servers: 192.168.1.1
X
dns_status() { QUARKOS_TEST_STATUS="$1" PATH="${D}/bin:${PATH}" bash "${SF}/usr/libexec/quarkos/cmd/dns" status 2>&1; }
out="$(dns_status "${D}/status-vpn")"
check "dns status: the links with servers of their own are listed" has "${out}" "links with DNS servers of their own"
check "dns status: a network with a search domain shows its names" has "${out}" "enp0s3     servers 10.0.2.3  names home.lan"
check "dns status: a link that claims every name is said to" has "${out}" "wt0        servers 100.64.0.1 100.64.0.2  names ~. corp.test  CLAIMS EVERY NAME"
check "dns status: a network that claims every name is the only one flagged" bash -c "[ \"\$(printf '%s\n' \"\$1\" | grep -c 'CLAIMS EVERY NAME')\" = 1 ]" _ "${out}"
check "dns status: a link without servers is not listed" hasnt "${out}" "docker0"
check "dns status: the global servers are still shown" has "${out}" "1.1.1.3#family.cloudflare-dns.com"
out="$(dns_status "${D}/status-quiet")"
check "dns status: a default route without a domain says that it is asked for no name" has "${out}" "default route, asked for no name unless it claims it"
check "dns status: nothing is flagged when nothing claims every name" hasnt "${out}" "CLAIMS EVERY NAME"

# the Helix grammar list of the build: plain names, no duplicates, and the grammars the build checks
# (build.sh loads these ten) are in it
G="$(grep -v '^#' build_files/helix-grammars.txt | grep -v '^$')"
check "grammars: every line is one plain grammar name" bash -c "! printf '%s\n' \"\$1\" | grep -qv '^[a-z0-9_-]*\$'" _ "${G}"
check "grammars: no name twice" bash -c "[ -z \"\$(printf '%s\n' \"\$1\" | sort | uniq -d)\" ]" _ "${G}"
for g in python rust go bash toml yaml json markdown markdown_inline hcl sql comment regex; do
    check "grammars: ${g} is in the list" bash -c "printf '%s\n' \"\$1\" | grep -qx \"\$2\"" _ "${G}" "${g}"
done

# thinkpad_acpi is in the initramfs; without the sound core it logs "Unknown symbol snd_*"
check "initramfs: snd and soundcore are not left out (thinkpad_acpi needs them)" \
    bash -c '! grep "^omit_drivers" "$1" | grep -qE "[ \"](snd|soundcore)[ \"]"' _ system_files/etc/dracut.conf.d/92-quarkos-slim.conf

# brave_t may not create ~/.config/pulse: the sound library's key file is in Brave's own folder
check "brave: the sound cookie is in Brave's own folder" \
    grep -qF 'PULSE_COOKIE="${XDG_CONFIG_HOME:-${HOME}/.config}/BraveSoftware/' \
    "${SF}/usr/libexec/quarkos/brave-origin"

echo "${passes} passed, ${fails} failed"
[ "${fails}" = 0 ]
