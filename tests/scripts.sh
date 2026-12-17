#!/bin/bash
# Tests of the shell scripts in system_files (run: mise run script-test). Each script is run against
# fake programs and fake folders, nothing on the machine is touched. A failed check prints FAIL and
# the exit status is 1.
set -u
cd "$(dirname "$0")/.." || exit 1
SF="$PWD/system_files"
T="$(mktemp -d)"
trap 'rm -rf "${T}"' EXIT
fails=0 passes=0
check() { # check NAME CONDITION-COMMAND...
    local name="$1"
    shift
    if "$@" > /dev/null 2>&1; then passes=$((passes + 1)); else fails=$((fails + 1)); echo "FAIL  ${name}"; fi
}
has() { case "$1" in *"$2"*) return 0 ;; esac; return 1; }
hasnt() { ! has "$1" "$2"; }

# ---------------------------------------------------------------------------------------------------------------------------------------------
# quarkos-idle: the swayidle arguments, on mains power and on battery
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
        timeout 10 bash "${SF}/usr/bin/quarkos-idle" > /dev/null 2>&1
    tr '\n' ' ' < "${T}/args"
}
first_arg() { set -- $1; echo "$1"; }

mains="$(idle_args mains)"
batt="$(idle_args battery)"
check "idle: swayidle starts with -w (after a timeout it is read as a command and swayidle refuses to start)" [ "$(first_arg "${mains}")" = "-w" ]
check "idle: -w first on battery too" [ "$(first_arg "${batt}")" = "-w" ]
check "idle: mains power is recognised (a bash \$(< file 2> /dev/null) is always empty)" hasnt "${mains}" "quarkos-idle dim"
check "idle: no dimming on mains power by default" hasnt "${mains}" "timeout 30 "
check "idle: dim after 30 seconds on battery" has "${batt}" "timeout 30 quarkos-idle dim resume quarkos-idle undim"
check "idle: lock after 300 seconds" has "${mains}" "timeout 300 quarkos-lock"
check "idle: lock before sleep" has "${batt}" "before-sleep quarkos-lock"
check "idle: dim=0 switches dimming off on battery" hasnt "$(idle_args battery 'dim_battery=0')" "quarkos-idle dim"
check "idle: dim time from the file" has "$(idle_args battery 'dim_battery=45')" "timeout 45 quarkos-idle dim"
check "idle: dimming can be switched on for mains power" has "$(idle_args mains 'dim_ac=20')" "timeout 20 quarkos-idle dim"
check "idle: the lock time of mains power is used on mains" has "$(idle_args mains $'lock_ac=900\nlock_battery=60')" "timeout 900 quarkos-lock"
check "idle: -w stays first when the lock is switched off" [ "$(first_arg "$(idle_args battery 'lock_battery=0')")" = "-w" ]

# dim / undim with a fake brightnessctl
cat > "${T}/bin/brightnessctl" << 'X'
#!/bin/bash
F="${QUARKOS_TEST_BRIGHT}"
case "$1" in get) cat "$F" ;; max) echo 3000 ;; set) echo "$2" > "$F" ;; esac
X
chmod +x "${T}/bin/brightnessctl"
idle_do() { PATH="${T}/bin:${PATH}" QUARKOS_TEST_BRIGHT="${T}/bright" XDG_RUNTIME_DIR="${T}" bash "${SF}/usr/bin/quarkos-idle" "$1"; }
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

# ---------------------------------------------------------------------------------------------------------------------------------------------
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
            staged) echo '{"status":{"booted":{"image":{"image":{"image":"reg/q:1"},"version":"45.1","timestamp":"t"},"cachedUpdate":null},"staged":{"image":{"imageDigest":"sha256:abc","version":"45.2"}}}}' ;;
            available) echo '{"status":{"booted":{"image":{"image":{"image":"reg/q:1"},"version":"45.1","timestamp":"t"},"cachedUpdate":{"x":1}},"staged":null}}' ;;
            *) echo '{"status":{"booted":{"image":{"image":{"image":"reg/q:1"},"version":"45.1","timestamp":"t"},"cachedUpdate":null},"staged":null}}' ;;
        esac ;;
esac
X
printf '#!/bin/bash\necho "u $(cat "$(dirname "$0")/metered" 2>/dev/null || echo 2)"\n' > "${O}/busctl"
chmod +x "${O}/bootc" "${O}/busctl"
osrun() { # osrun STATE -> the summary on one line
    echo "$1" > "${O}/state"
    QUARKOS_OS_STATUS="${O}/out" BOOTC="${O}/bootc" BUSCTL="${O}/busctl" QUARKOS_UPDATES_CONF="${O}/conf" bash "${SF}/usr/libexec/quarkos/quarkos-os-status"
    tr '\n' ' ' < "${O}/out"
}
rm -f "${O}/ups" "${O}/conf" "${O}/failup" "${O}/checkrc" "${O}/metered"
r="$(osrun available)"
check "os-status: a newer image is staged by itself" has "${r}" "update=staged"
check "os-status: the staged digest and version are recorded" has "${r}" "staged=sha256:abc staged_version=45.2"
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

# ---------------------------------------------------------------------------------------------------------------------------------------------
# quarkos-update-notify: one notification per staged image
N="${T}/nt"
mkdir -p "${N}"
printf '#!/bin/bash\necho "$*" >> %s/log\n' "${N}" > "${N}/notify"
chmod +x "${N}/notify"
notify() { QUARKOS_OS_STATUS="${N}/st" QUARKOS_STATE_DIR="${N}/state" NOTIFY="${1:-${N}/notify}" bash "${SF}/usr/libexec/quarkos/quarkos-update-notify"; }
count() { grep -c "Update downloaded" "${N}/log" 2> /dev/null || echo 0; }
printf 'update=none\n' > "${N}/st"
notify
check "notify: nothing staged, nothing shown" [ "$(count)" = 0 ]
printf 'update=staged\nstaged=sha256:aaa\nstaged_version=45.2\n' > "${N}/st"
notify
notify
check "notify: a staged image is shown once" [ "$(count)" = 1 ]
check "notify: for a minute at least" has "$(cat "${N}/log")" "--expire-time=60000"
printf 'update=staged\nstaged=sha256:bbb\n' > "${N}/st"
notify
check "notify: a new staged image is shown again" [ "$(count)" = 2 ]
printf 'update=staged\nstaged=sha256:ccc\n' > "${N}/st"
notify false
check "notify: a notification that failed is tried again later" [ "$(cat "${N}/state/update-notified")" = "sha256:bbb" ]


# ---------------------------------------------------------------------------------------------------------------------------------------------
# quarkos-osd: the volume, microphone and brightness keys, with a fake wpctl, brightnessctl and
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
osd() { NOTIFY="${W}/notify" WPCTL="${W}/wpctl" BRIGHTNESSCTL="${W}/brightnessctl" bash "${SF}/usr/bin/quarkos-osd" "$@"; }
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


# ---------------------------------------------------------------------------------------------------------------------------------------------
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


# ---------------------------------------------------------------------------------------------------------------------------------------------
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


# ---------------------------------------------------------------------------------------------------------------------------------------------
# quarkos-wifi-notify: a fake nmcli whose monitor plays a list of states
F="${T}/wifi"
mkdir -p "${F}"
cat > "${F}/nmcli" << 'X'
#!/bin/bash
D=$(dirname "$0")
case "$1" in
    monitor) while read -r st; do echo "$st" > "$D/state"; echo event; sleep 1.5; done < "$D/seq" ;;
    -t) echo "ethernet:unavailable:"; cat "$D/state" ;;
    -g) echo "ssid-of-$5" ;;
esac
X
printf '#!/bin/bash\necho "$*" >> "%s/log"\n' "${F}" > "${F}/notify"
chmod +x "${F}/nmcli" "${F}/notify"
wifi() { # wifi QUIET START-STATE STATE...
    local q="$1" start="$2"
    shift 2
    rm -f "${F}/log"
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


# ---------------------------------------------------------------------------------------------------------------------------------------------
# quarkos-motd: the lines of the box are as long as its longest text line, and the hints have no
# arrow
M="${T}/motd"
mkdir -p "${M}"
cat > "${M}/state" << 'X'
timestamp=2026-12-15T21:00:00Z
disk_used=18G
disk_total=237G
disk_percent=8%
os_update=staged
os_name=quarkos 45
os_version=45.20261209.0
rpm_installed=767
mise_installed=15
mise_outdated=5
mise_missing=2
grype_available=true
grype_high=0
grype_critical=0
secrets_available=true
secrets_findings=83

[secrets_incidents]
a	b	1	unknown
X
motd() { COLUMNS="$1" TERM=xterm QUARKOS_MOTD_STATE="${M}/state" bash "${SF}/usr/bin/quarkos-motd" 2> /dev/null; }
strip() { sed 's/\x1b\[[0-9;]*m//g'; }
out="$(motd 120 | strip)"
rule="$(printf '%s\n' "${out}" | head -n1)"
longest=0
while IFS= read -r l; do [ "${#l}" -gt "${longest}" ] && [ "${l:0:1}" != "─" ] && longest="${#l}"; done <<< "${out}"
check "motd: the lines are longer than the longest text line" [ "${#rule}" -gt "${longest}" ]
check "motd: and not much longer (the text line plus one cell)" [ "${#rule}" -le $((longest + 2)) ]
check "motd: no arrow in the hints" hasnt "${out}" "->"
check "motd: no arrow character either" hasnt "${out}" "→"
check "motd: a hint is the key and the value" has "${out}" "details: "
check "motd: the key of a hint is in the accent colour" grep -q -E $'\033\\[38;2;[0-9;]+mdetails:' <<< "$(motd 120)"
check "motd: the box is not wider than the terminal" [ "$(motd 60 | strip | head -n1 | wc -m)" -le 61 ]


# ---------------------------------------------------------------------------------------------------------------------------------------------
# quarkos-recipes (python unit tests, fake sources, nothing is downloaded)
rtest="$(python3 "${SF%/system_files}/tests/recipes_test.py" 2>&1 > /dev/null | tail -n 3)"
check "recipes: the unit tests pass" has "${rtest}" "OK"


# ---------------------------------------------------------------------------------------------------------------------------------------------
# recipes in the status box and the notification
cat > "${M}/state2" << 'X'
timestamp=2026-12-15T21:00:00Z
disk_percent=8%
os_update=none
recipes_installed=2
recipes_updates=1
recipes_update_list=op 2.43.1
X
rout="$(COLUMNS=100 TERM=xterm QUARKOS_MOTD_STATE="${M}/state2" bash "${SF}/usr/bin/quarkos-motd" 2> /dev/null | sed 's/\x1b\[[0-9;]*m//g')"
check "motd: a row for the software installed with quarkos-recipes" has "${rout}" "recipes  2 installed"
check "motd: with the number of updates" has "${rout}" "1 update(s)"
check "motd: and the command that updates" has "${rout}" "update: run0 quarkos-recipes update"
check "motd: an update makes the box ask for attention" has "${rout}" "ATTENTION"
health $'recipes_update_list=op 2.43.1\ndisk_percent=40%'
check "health: a software update is told" has "$(tail -n1 "${H}/log")" "Software update available|op 2.43.1. Update: run0 quarkos-recipes update"
n="$(hcount)"
health $'recipes_update_list=op 2.43.1\ndisk_percent=40%'
check "health: the same list is not told again" [ "$(hcount)" = "${n}" ]
health $'recipes_update_list=op 2.43.1, bw 2026.12.0\ndisk_percent=40%'
check "health: a longer list is told again" [ "$(hcount)" = "$((n + 1))" ]

echo "${passes} passed, ${fails} failed"
[ "${fails}" = 0 ]
