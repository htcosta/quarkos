#!/bin/bash
# Tests of the shipped programs that test_scripts.sh does not run: the console font, the scale of
# the laptop panel, the first USBGuard rules, the Brave theme helper, the theme pictures, the login
# and the sway session, the traffic collector, the generator of the recipes' units and the
# collector of the status. Each runs against fake programs and a scratch folder, and a program that
# has a path of the machine written in it is run from a copy with that path changed (sed), so
# nothing real is touched. A failed check prints FAIL and the exit status is 1.
set -u
cd "$(dirname "$0")/.." || exit 1
SF="$PWD/system_files"
export QUARKOS_SHARE="${SF}/usr/share/quarkos"
LIBX="${SF}/usr/libexec/quarkos"
T="$(mktemp -d)"
trap 'jobs -p | xargs -r kill 2> /dev/null; rm -rf "${T}"' EXIT
fails=0 passes=0
check() { # check NAME CONDITION-COMMAND...
    local name="$1"
    shift
    if "$@" > /dev/null 2>&1; then passes=$((passes + 1)); else fails=$((fails + 1)); echo "FAIL  ${name}"; fi
}
has() { case "$1" in *"$2"*) return 0 ;; esac; return 1; }
hasnt() { ! has "$1" "$2"; }
fake() { # fake DIR NAME BODY: a program of DIR (put DIR first in PATH)
    mkdir -p "$1"
    printf '#!/bin/sh\n%s\n' "$3" > "$1/$2"
    chmod +x "$1/$2"
}
# jq of this machine by its real path: a mise shim does not work with a fake HOME
JQ="$(mise which jq 2> /dev/null || command -v jq)"
real_jq() { mkdir -p "$1" && ln -sf "${JQ}" "$1/jq"; }
wait_for() { # wait_for SECONDS COMMAND...: until the command succeeds
    local n="$1" i
    shift
    for ((i = 0; i < n * 10; i++)); do "$@" > /dev/null 2>&1 && return 0; sleep 0.1; done
    return 1
}

# console-font: the font from the width of the screen
CF="${LIBX}/console-font"
cf() { QUARKOS_FONT_DRY_RUN=1 sh "${CF}"; }
check "console-font: a 2880 px panel keeps the big font" [ "$(QUARKOS_FB_WIDTH=2880 cf)" = latarcyrheb-sun32 ]
check "console-font: 2200 px is the first width with the big font" [ "$(QUARKOS_FB_WIDTH=2200 cf)" = latarcyrheb-sun32 ]
check "console-font: 2199 px gets the ordinary font" [ "$(QUARKOS_FB_WIDTH=2199 cf)" = latarcyrheb-sun16 ]
check "console-font: a 1366 px panel gets the ordinary font" [ "$(QUARKOS_FB_WIDTH=1366 cf)" = latarcyrheb-sun16 ]
check "console-font: a width that is not a number changes nothing and is no error" bash -c '[ -z "$(QUARKOS_FB_WIDTH=wide QUARKOS_FONT_DRY_RUN=1 sh "$1")" ] && QUARKOS_FB_WIDTH=wide QUARKOS_FONT_DRY_RUN=1 sh "$1"' _ "${CF}"
CS="${T}/sys"
mkdir -p "${CS}/class/graphics/fb0"
echo "2880,1800" > "${CS}/class/graphics/fb0/virtual_size"
check "console-font: the width comes from the framebuffer" [ "$(QUARKOS_SYS="${CS}" cf)" = latarcyrheb-sun32 ]
rm -rf "${CS}"
mkdir -p "${CS}/class/drm/card0-HDMI-A-1" "${CS}/class/drm/card0-eDP-1" "${CS}/class/drm/card0-DP-2"
printf 'connected\n' > "${CS}/class/drm/card0-HDMI-A-1/status"; printf '3840x2160\n1920x1080\n' > "${CS}/class/drm/card0-HDMI-A-1/modes"
printf 'connected\n' > "${CS}/class/drm/card0-eDP-1/status"; printf '1366x768\n' > "${CS}/class/drm/card0-eDP-1/modes"
printf 'disconnected\n' > "${CS}/class/drm/card0-DP-2/status"; printf '7680x4320\n' > "${CS}/class/drm/card0-DP-2/modes"
check "console-font: without a framebuffer the built-in panel decides, not an external monitor" [ "$(QUARKOS_SYS="${CS}" cf)" = latarcyrheb-sun16 ]
rm -rf "${CS}/class/drm/card0-eDP-1"
check "console-font: with no built-in panel the first connected one decides" [ "$(QUARKOS_SYS="${CS}" cf)" = latarcyrheb-sun32 ]
rm -rf "${CS}/class/drm/card0-HDMI-A-1"
check "console-font: a disconnected connector is not asked, and nothing is said" [ -z "$(QUARKOS_SYS="${CS}" cf)" ]
check "console-font: no screen information at all is no error" bash -c 'QUARKOS_SYS="$1/none" QUARKOS_FONT_DRY_RUN=1 sh "$2"' _ "${T}" "${CF}"

# sway-lid: with an external screen on, a closed lid turns the panel off and opening turns it on
SL="${LIBX}/sway-lid"
LD="${T}/sl"
real_jq "${LD}/bin"
fake "${LD}/bin" swaymsg 'if [ "$1" = -t ]; then cat "${QUARKOS_TEST_OUTPUTS}"; else echo "$*" >> "${QUARKOS_TEST_LOG}"; fi'
fake "${LD}/bin" pgrep 'exit "${QUARKOS_TEST_MIRROR:-1}"'
lid() { # lid close|open: what the program asks sway for, one line
    : > "${LD}/log"
    XDG_RUNTIME_DIR="${LD}" PATH="${LD}/bin:${PATH}" QUARKOS_TEST_OUTPUTS="${LD}/outputs.json" QUARKOS_TEST_LOG="${LD}/log" bash "${SL}" "$1" > /dev/null 2>&1
    tr '\n' ';' < "${LD}/log"
}
screens() { # screens PANEL_ACTIVE [EXTERNAL_ACTIVE]; without the second there is no external screen
    printf '[{"name":"eDP-1","active":%s}%s]\n' "$1" "${2:+,{\"name\":\"DP-1\",\"active\":$2\}}" > "${LD}/outputs.json"
}
screens true
check "sway-lid: with no external screen the panel is left alone" [ -z "$(lid close)" ]
screens true false
check "sway-lid: an external screen that is off does not count" [ -z "$(lid close)" ]
screens true true
check "sway-lid: a mirror keeps both screens" [ -z "$(QUARKOS_TEST_MIRROR=0 lid close)" ]
check "sway-lid: closing with an external screen turns the panel off" [ "$(lid close)" = "output eDP-1 disable;" ]
check "sway-lid: opening turns it on again" [ "$(lid open)" = "output eDP-1 enable;" ]
check "sway-lid: a panel the lid did not turn off stays as it is" [ -z "$(lid open)" ]
screens false true
check "sway-lid: a panel you switched off yourself is not noted" [ -z "$(lid close)$(lid open)" ]

# sway-scale: a starting scale for the laptop panel
SS="${LIBX}/sway-scale"
SW="${T}/ss"
real_jq "${SW}/bin"
fake "${SW}/bin" swaymsg 'if [ "$1" = -t ]; then cat "${QUARKOS_TEST_OUTPUTS}"; else echo "$*" >> "${QUARKOS_TEST_LOG}"; fi'
scale() { # scale WIDTH [NAME] [ACTIVE]: what the program asks sway for, one line
    local home="${SW}/home-$$-$RANDOM"
    mkdir -p "${home}"
    printf '[{"name":"%s","active":%s,"current_mode":{"width":%s}},{"name":"HDMI-A-1","active":true,"current_mode":{"width":3840}}]\n' \
        "${2:-eDP-1}" "${3:-true}" "$1" > "${SW}/outputs.json"
    : > "${SW}/log"
    HOME="${home}" PATH="${SW}/bin:${PATH}" QUARKOS_TEST_OUTPUTS="${SW}/outputs.json" QUARKOS_TEST_LOG="${SW}/log" bash "${SS}" > /dev/null 2>&1
    echo "${home}" > "${SW}/lasthome"
    tr '\n' ';' < "${SW}/log"
}
check "sway-scale: 2880 px gets scale 2" [ "$(scale 2880)" = "output eDP-1 scale 2;" ]
check "sway-scale: 2800 px gets scale 2" [ "$(scale 2800)" = "output eDP-1 scale 2;" ]
check "sway-scale: 2560 px gets scale 1.5" [ "$(scale 2560)" = "output eDP-1 scale 1.5;" ]
check "sway-scale: 2000 px gets scale 1.5" [ "$(scale 2000)" = "output eDP-1 scale 1.5;" ]
check "sway-scale: 1920 px is left alone" [ -z "$(scale 1920)" ]
check "sway-scale: an external monitor is never touched, whatever its width" [ -z "$(scale 3840 DP-3)" ]
check "sway-scale: a panel that is off is left alone" [ -z "$(scale 2880 eDP-1 false)" ]
home="${SW}/home-set"
mkdir -p "${home}/.config/sway/config.d"
printf 'output eDP-1 scale 1.75\n' > "${home}/.config/sway/config.d/outputs.conf"
printf '[{"name":"eDP-1","active":true,"current_mode":{"width":2880}}]\n' > "${SW}/outputs.json"
: > "${SW}/log"
HOME="${home}" PATH="${SW}/bin:${PATH}" QUARKOS_TEST_OUTPUTS="${SW}/outputs.json" QUARKOS_TEST_LOG="${SW}/log" bash "${SS}" > /dev/null 2>&1
check "sway-scale: an output line of the person's own settings is respected" [ ! -s "${SW}/log" ]
printf '# my own\nfloating_modifier Mod4\n' > "${home}/.config/sway/config.d/outputs.conf"
HOME="${home}" PATH="${SW}/bin:${PATH}" QUARKOS_TEST_OUTPUTS="${SW}/outputs.json" QUARKOS_TEST_LOG="${SW}/log" bash "${SS}" > /dev/null 2>&1
check "sway-scale: a settings file with no output line does not stop it" [ "$(tr '\n' ';' < "${SW}/log")" = "output eDP-1 scale 2;" ]

# usbguard-init: the first rules are the devices present
UG="${T}/ug"
mkdir -p "${UG}/rules.d" "${UG}/bin"
sed -e "s|^out=.*|out=${UG}/rules.d/10-present-devices.conf|" -e "s|/usr/bin/usbguard|${UG}/bin/usbguard|" "${LIBX}/usbguard-init" > "${UG}/init"
fake "${UG}/bin" usbguard '[ "$1" = generate-policy ] || exit 64
[ -z "${QUARKOS_TEST_FAIL:-}" ] || { echo "usbguard: no daemon" >&2; exit 1; }
echo "allow id 1d6b:0002 serial \"0000:00:14.0\" name \"xHCI Host Controller\" hash \"abc\" parent-hash \"def\" via-port \"usb1\" with-interface 09:00:00"
echo "allow id 1050:0407 serial \"\" name \"YubiKey\" hash \"ghi\" parent-hash \"def\" via-port \"1-2\" with-interface 03:01:01"'
bash "${UG}/init"
rules="$(cat "${UG}/rules.d/10-present-devices.conf")"
check "usbguard-init: every device present is allowed" [ "$(grep -c '^allow id ' "${UG}/rules.d/10-present-devices.conf")" = 2 ]
check "usbguard-init: the file says who wrote it and that it is not written again" has "${rules}" "Written by quarkos-usbguard-init.service"
check "usbguard-init: the rules are readable by root only" [ "$(stat -c %a "${UG}/rules.d/10-present-devices.conf")" = 600 ]
check "usbguard-init: nothing else is left in the folder" [ "$(ls "${UG}/rules.d")" = 10-present-devices.conf ]
rm -f "${UG}/rules.d/10-present-devices.conf"
QUARKOS_TEST_FAIL=1 bash "${UG}/init" > /dev/null 2>&1
rc=$?
check "usbguard-init: a daemon that cannot answer is an error" [ "${rc}" != 0 ]
check "usbguard-init: and writes no rules file, so the next boot tries again" [ ! -e "${UG}/rules.d/10-present-devices.conf" ]
check "usbguard-init: and leaves no half written file behind" [ -z "$(ls -A "${UG}/rules.d")" ]

# brave-theme: the managed policy of the theme in use
BT="${T}/bt"
mkdir -p "${BT}/etc/quarkos" "${BT}/etc/brave/policies/managed"
for t in iris signal; do
    for m in dark light; do
        mkdir -p "${BT}/share/themes/${t}/${m}"
        printf '{"theme":"%s","mode":"%s"}\n' "${t}" "${m}" > "${BT}/share/themes/${t}/${m}/brave-policy.json"
    done
    printf '{}\n' > "${BT}/share/themes/${t}/tokens.json"
done
cp "${SF}/usr/share/quarkos/theme-lib.sh" "${BT}/share/theme-lib.sh"
sed -e "s|/etc/quarkos|${BT}/etc/quarkos|g" -e "s|/usr/share/quarkos|${BT}/share|g" -e "s|/etc/brave|${BT}/etc/brave|g" "${LIBX}/brave-theme" > "${BT}/brave-theme"
POL="${BT}/etc/brave/policies/managed/10-quarkos-theme.json"
bt() { sh "${BT}/brave-theme" "$@" 2>&1; }
out="$(bt)"
check "brave-theme: no mode is a usage error" has "${out}" "usage: brave-theme dark|light"
check "brave-theme: a mode it does not know is a usage error, with status 2" bash -c 'sh "$1" sepia > /dev/null 2>&1; [ $? = 2 ]' _ "${BT}/brave-theme"
check "brave-theme: a path in place of a mode is refused and nothing is written" bash -c '! sh "$1" ../../etc/passwd > /dev/null 2>&1 && [ ! -e "$2" ]' _ "${BT}/brave-theme" "${POL}"
printf 'theme=signal\n' > "${BT}/etc/quarkos/theme.conf"
bt dark > /dev/null
check "brave-theme: the dark policy of the theme in use is installed" [ "$(cat "${POL}")" = '{"theme":"signal","mode":"dark"}' ]
check "brave-theme: Brave runs as the user, so the file is readable by everybody" [ "$(stat -c %a "${POL}")" = 644 ]
bt light > /dev/null
check "brave-theme: the light policy replaces it" [ "$(cat "${POL}")" = '{"theme":"signal","mode":"light"}' ]
check "brave-theme: nothing is left beside the policy" [ "$(ls -A "${BT}/etc/brave/policies/managed")" = 10-quarkos-theme.json ]
printf 'theme=gone\n' > "${BT}/etc/quarkos/theme.conf"
bt dark > /dev/null
check "brave-theme: a theme that is gone falls back to iris" [ "$(cat "${POL}")" = '{"theme":"iris","mode":"dark"}' ]
printf 'theme=../../etc\n' > "${BT}/etc/quarkos/theme.conf"
bt light > /dev/null
check "brave-theme: a theme name with a path in it falls back to iris" [ "$(cat "${POL}")" = '{"theme":"iris","mode":"light"}' ]
printf 'theme=signal\n' > "${BT}/etc/quarkos/theme.conf"
rm -f "${BT}/share/themes/signal/dark/brave-policy.json"
cp "${POL}" "${BT}/before"
out="$(bt dark)"
check "brave-theme: a theme without a policy is an error that names the file" has "${out}" "brave-policy.json is missing"
check "brave-theme: and the policy that is there is not touched" cmp -s "${BT}/before" "${POL}"
rm -rf "${BT}/share/themes"
check "brave-theme: no theme folder at all is an error" has "$(bt dark)" "no theme folder"

# theme-render: the pictures made from a theme's colours
TR="${T}/tr"
mkdir -p "${TR}/design" "${TR}/bin" "${TR}/themes/mine/dark" "${TR}/themes/mine/light"
cat > "${TR}/design/wallpapers.py" << 'PY'
import os, sys
out, name = sys.argv[1], sys.argv[2]
with open(os.environ["QUARKOS_TEST_LOG"], "a") as log:
    log.write("wallpapers %s %s theme=%s\n" % (os.path.basename(out) != "", name, os.environ.get("QUARKOS_THEME")))
for n in ("haze-dark", "haze-light"):
    open(os.path.join(out, n + ".svg"), "w").write("<svg/>")
PY
for m in dark light; do : > "${TR}/themes/mine/${m}/wordmark.svg"; done
fake "${TR}/bin" rsvg-convert 'echo "rsvg $*" | sed "s|${QUARKOS_TEST_DIR}/||g" >> "${QUARKOS_TEST_LOG}"; for a; do out="$a"; done; : > "$out"'
tr_run() { : > "${TR}/log"; PATH="${TR}/bin:${PATH}" QUARKOS_DESIGN="${TR}/design" QUARKOS_TEST_LOG="${TR}/log" QUARKOS_TEST_DIR="${TR}" sh "${LIBX}/theme-render" "$@"; }
check "theme-render: no folder is a usage error" bash -c '! PATH="$1/bin:$PATH" QUARKOS_DESIGN="$1/design" sh "$2" > /dev/null 2>&1' _ "${TR}" "${LIBX}/theme-render"
check "theme-render: it runs" tr_run "${TR}/themes/mine" mine.toml
log="$(cat "${TR}/log")"
check "theme-render: the wallpapers are drawn from the theme file it is given" has "${log}" "wallpapers True mine.toml theme=mine.toml"
check "theme-render: each wallpaper becomes a PNG of 2880 x 1800" has "${log}" "rsvg -w 2880 -h 1800 /tmp/"
check "theme-render: the PNGs are in the theme's wallpapers folder" bash -c '[ -e "$1/wallpapers/haze-dark.png" ] && [ -e "$1/wallpapers/haze-light.png" ]' _ "${TR}/themes/mine"
check "theme-render: the wordmark of both looks is drawn 96 px high" bash -c '[ -e "$1/dark/wordmark.png" ] && [ -e "$1/light/wordmark.png" ] && [ "$(grep -c "rsvg -h 96 themes/mine/" "$2")" = 2 ]' _ "${TR}/themes/mine" "${TR}/log"
tr_run "${TR}/themes/mine" > /dev/null 2>&1
check "theme-render: with no theme file the folder name is the theme" has "$(cat "${TR}/log")" "theme=mine"
check "theme-render: nothing of the work folder is left" bash -c '[ -z "$(ls -d /tmp/tmp.* 2>/dev/null | xargs -r grep -l "<svg/>" 2>/dev/null)" ]'
rm -rf "${TR}/themes/mine/dark"
check "theme-render: a theme without its wordmark is an error" bash -c '! PATH="$1/bin:$PATH" QUARKOS_DESIGN="$1/design" QUARKOS_TEST_LOG="$1/log" QUARKOS_TEST_DIR="$1" sh "$2" "$1/themes/mine" > /dev/null 2>&1' _ "${TR}" "${LIBX}/theme-render"

# quarkos-greeter-session: the keyboard and the theme of the login screen
GS="${T}/gs"
mkdir -p "${GS}/etc" "${GS}/share/themes/iris/dark" "${GS}/share/themes/iris/light" "${GS}/bin"
cp "${SF}/usr/share/quarkos/theme-lib.sh" "${GS}/share/theme-lib.sh"
printf '{}\n' > "${GS}/share/themes/iris/tokens.json"
for m in dark light; do printf 'css %s\n' "${m}" > "${GS}/share/themes/iris/${m}/greeter.css"; : > "${GS}/share/themes/iris/${m}/wordmark.png"; done
sed -e "s|/etc/quarkos/keyboard.conf|${GS}/etc/keyboard.conf|g" -e "s|/usr/share/quarkos/theme-lib.sh|${GS}/share/theme-lib.sh|" "${LIBX}/quarkos-greeter-session" > "${GS}/session"
fake "${GS}/bin" systemd-cat 'env | grep -E "^(XKB_|QUARKOS_GREETER|NO_AT_BRIDGE|GTK_A11Y)" | sort > "${QUARKOS_TEST_LOG}"; echo "args $*" >> "${QUARKOS_TEST_LOG}"'
greeter() { rm -f "${GS}/log"; env -u XKB_DEFAULT_LAYOUT -u QUARKOS_GREETER_CSS PATH="${GS}/bin:${PATH}" QUARKOS_ETC="${GS}/etc" QUARKOS_SHARE="${GS}/share" QUARKOS_TEST_LOG="${GS}/log" sh "${GS}/session"; cat "${GS}/log"; }
out="$(greeter)"
check "greeter-session: cage runs the greeter on one screen, logged under its own name" has "${out}" "args --identifier=quarkos-greeter cage -s -m last -- /usr/libexec/quarkos/quarkos-greeter"
check "greeter-session: the dark look of the theme in use is the default" has "${out}" "QUARKOS_GREETER_CSS=${GS}/share/themes/iris/dark/greeter.css"
check "greeter-session: the wordmark of that look is passed" has "${out}" "QUARKOS_GREETER_WORDMARK=${GS}/share/themes/iris/dark/wordmark.png"
check "greeter-session: the accessibility bus is switched off" has "${out}" "GTK_A11Y=none"
check "greeter-session: without a keyboard file the layout is left to the default" hasnt "${out}" "XKB_DEFAULT_LAYOUT"
printf 'XKB_DEFAULT_LAYOUT=pt\nXKB_DEFAULT_VARIANT=nodeadkeys\nXKB_DEFAULT_OPTIONS=ctrl:nocaps\n' > "${GS}/etc/keyboard.conf"
out="$(greeter)"
check "greeter-session: the layout chosen at installation reaches the login screen" has "${out}" "XKB_DEFAULT_LAYOUT=pt"
check "greeter-session: with its variant and options" has "${out}" "XKB_DEFAULT_OPTIONS=ctrl:nocaps"
printf 'login=light\n' > "${GS}/etc/theme.conf"
check "greeter-session: the light look can be chosen for the login screen" has "$(greeter)" "greeter.css" && has "$(greeter)" "/light/greeter.css"
rm -f "${GS}/share/themes/iris/light/greeter.css"
out="$(greeter)"
check "greeter-session: a look without a style sheet leaves the greeter its own defaults" hasnt "${out}" "QUARKOS_GREETER_CSS"
rm -rf "${GS}/share/themes"
check "greeter-session: no theme at all still starts the login screen" has "$(greeter)" "args --identifier=quarkos-greeter"

# sway-session: the environment of the session
SE="${T}/se"
mkdir -p "${SE}/bin" "${SE}/etc" "${SE}/home"
sed -e "s|/etc/quarkos/keyboard.conf|${SE}/etc/keyboard.conf|g" -e "s|/usr/bin/quarkos |${SE}/bin/quarkos |" "${LIBX}/sway-session" > "${SE}/session"
fake "${SE}/bin" systemd-cat 'echo "systemd-cat $*" >> "${QUARKOS_TEST_LOG}"'
fake "${SE}/bin" quarkos 'echo "quarkos $*" >> "${QUARKOS_TEST_LOG}"; [ -z "${QUARKOS_TEST_THEME_FAILS:-}" ]'
fake "${SE}/bin" sway 'echo "sway $*" >> "${QUARKOS_TEST_LOG}"; env | grep -E "^(XDG_CURRENT_DESKTOP|XDG_SESSION_TYPE|XDG_SESSION_DESKTOP|NO_AT_BRIDGE|GTK_A11Y|XKB_|MOZ_ENABLE_WAYLAND|QT_QPA_PLATFORM)" | sort >> "${QUARKOS_TEST_LOG}"'
session() { # session [VAR=value ...]: the second stage (the one that runs under systemd-cat)
    rm -f "${SE}/log"
    env -u XKB_DEFAULT_LAYOUT HOME="${SE}/home" PATH="${SE}/bin:${PATH}" QUARKOS_TEST_LOG="${SE}/log" QUARKOS_SESSION_LOGGED=1 "$@" bash "${SE}/session" -V --unsupported-gpu > /dev/null 2>&1
    cat "${SE}/log"
}
out="$(session)"
check "sway-session: sway gets the arguments of the session" has "${out}" "sway -V --unsupported-gpu"
check "sway-session: it is a sway session on Wayland" bash -c 'echo "$1" | grep -q "XDG_CURRENT_DESKTOP=sway" && echo "$1" | grep -q "XDG_SESSION_TYPE=wayland" && echo "$1" | grep -q "QT_QPA_PLATFORM=wayland"' _ "${out}"
check "sway-session: the accessibility bus is switched off" has "${out}" "GTK_A11Y=none"
check "sway-session: the per-user theme links are made before sway starts" bash -c '[ "$(grep -n "^quarkos theme init" "$1" | cut -d: -f1)" -lt "$(grep -n "^sway " "$1" | cut -d: -f1)" ]' _ "${SE}/log"
check "sway-session: the local settings folder has a file, or sway reads an empty include as an error" [ -s "${SE}/home/.config/sway/config.d/00-local.conf" ]
printf '# mine\n' > "${SE}/home/.config/sway/config.d/00-local.conf"
session > /dev/null
check "sway-session: a settings file of the person's own is not written over" [ "$(cat "${SE}/home/.config/sway/config.d/00-local.conf")" = "# mine" ]
printf 'XKB_DEFAULT_LAYOUT=de\n' > "${SE}/etc/keyboard.conf"
check "sway-session: the layout chosen at installation reaches sway" has "$(session)" "XKB_DEFAULT_LAYOUT=de"
check "sway-session: a theme that cannot be set does not stop the session" has "$(session QUARKOS_TEST_THEME_FAILS=1)" "sway -V"
rm -f "${SE}/log"
env HOME="${SE}/home" PATH="${SE}/bin:${PATH}" QUARKOS_TEST_LOG="${SE}/log" bash "${SE}/session" -V > /dev/null 2>&1
check "sway-session: the first stage restarts itself under systemd-cat, so nothing is printed on the console" has "$(cat "${SE}/log")" "systemd-cat --identifier=quarkos-session ${SE}/session -V"

# quarkos-traffic: two files in memory that quarkos-control reads
QT="${T}/qt"
mkdir -p "${QT}/bin"
sed -e "s|^D=/run/quarkos-traffic|D=${QT}/run|" "${LIBX}/quarkos-traffic" > "${QT}/traffic"
REAL_SLEEP="$(command -v sleep)"
fake "${QT}/bin" sleep "exec ${REAL_SLEEP} 0.2"
fake "${QT}/bin" ss 'echo "tcp ESTAB 0 0 10.0.0.2:44321 93.184.216.34:443 users:((\"curl\",pid=77,fd=3))"'
fake "${QT}/bin" resolvectl 'm="${QUARKOS_TEST_STATE}/asked"; [ -e "$m" ] && exit 0; : > "$m"; i=0; while [ "$i" -lt "${QUARKOS_TEST_LINES:-3}" ]; do i=$((i + 1)); echo "question $i example.org IN A"; done'
traffic_start() { rm -rf "${QT:?}/run" "${QT:?}/asked"; QUARKOS_TEST_STATE="${QT}" QUARKOS_TEST_LINES="${1:-3}" PATH="${QT}/bin:${PATH}" bash "${QT}/traffic" & TRAFFIC=$!; }
traffic_start 3
wait_for 10 grep -q question "${QT}/run/dns.log" 2> /dev/null
check "traffic: the connections of every program are written to ss.txt" has "$(cat "${QT}/run/ss.txt" 2> /dev/null)" 'users:(("curl",pid=77,fd=3))'
check "traffic: a question of the resolver is a unix time, a tab and the line" bash -c 'head -n1 "$1" | grep -qP "^[0-9]{10}\tquestion 1 example.org IN A$"' _ "${QT}/run/dns.log"
check "traffic: the files can be read by everybody" bash -c '[ "$(stat -c %a "$1/ss.txt")" = 644 ] && [ "$(stat -c %a "$1/dns.log")" = 644 ]' _ "${QT}/run"
kill -TERM "${TRAFFIC}"
wait "${TRAFFIC}"
check "traffic: systemctl stop ends it with status 0, so the unit is not failed" [ "$?" = 0 ]
sleep 0.5
check "traffic: both loops are gone after it" bash -c '[ -z "$(for f in /proc/[0-9]*/cmdline; do tr "\0" " " < "$f" 2> /dev/null; echo; done | grep -F "$1" | grep -vE "^grep|bash -c")" ]' _ "${QT}/traffic"
traffic_start 3700
wait_for 20 bash -c 'grep -q "question 3700 " "$1"' _ "${QT}/run/dns.log"
kill -TERM "${TRAFFIC}"
wait "${TRAFFIC}"
lines="$(wc -l < "${QT}/run/dns.log")"
check "traffic: the question log is cut to about the last 3000 lines" [ "${lines}" -le 3600 ] && [ "${lines}" -ge 3000 ]
check "traffic: the cut keeps the newest questions" bash -c 'tail -n1 "$1" | grep -q "question 3700 "' _ "${QT}/run/dns.log"

# quarkos-recipes-generator: the units of the recipes that are installed
RG="${T}/rg"
mkdir -p "${RG}/root/foo/unit/foo.service.d" "${RG}/root/off/unit" "${RG}/root/nostate/unit" "${RG}/out"
printf '{"enabled": true, "version": "1.0"}\n' > "${RG}/root/foo/state.json"
printf '[Service]\nExecStart=/usr/bin/foo\n' > "${RG}/root/foo/unit/foo.service"
printf '[Service]\nExecStartPre=/usr/bin/quarkos-recipes check foo\n' > "${RG}/root/foo/unit/foo.service.d/10-old.conf"
mkdir -p "${RG}/root/foo/units"
printf '[Service]\nExecStart=/usr/bin/helper\n' > "${RG}/root/foo/units/foo-helper.service"
printf '{"enabled": false}\n' > "${RG}/root/off/state.json"
printf '[Service]\nExecStart=/usr/bin/off\n' > "${RG}/root/off/unit/off.service"
printf '[Service]\nExecStart=/usr/bin/nostate\n' > "${RG}/root/nostate/unit/nostate.service"
GEN="${SF}/usr/lib/systemd/system-generators/quarkos-recipes-generator"
QUARKOS_RECIPES_ROOT="${RG}/root" sh "${GEN}" "${RG}/out"
check "recipes-generator: the unit of an installed recipe is copied" [ -f "${RG}/out/foo.service" ]
check "recipes-generator: an enabled recipe is wanted by multi-user.target" [ "$(readlink "${RG}/out/multi-user.target.wants/foo.service")" = ../foo.service ]
check "recipes-generator: a recipe that is switched off has its unit and is not wanted" bash -c '[ -f "$1/off.service" ] && [ ! -e "$1/multi-user.target.wants/off.service" ]' _ "${RG}/out"
check "recipes-generator: a folder without a state file is not a recipe" [ ! -e "${RG}/out/nostate.service" ]
check "recipes-generator: a drop-in is copied and names the program as it is called now" has "$(cat "${RG}/out/foo.service.d/10-old.conf")" "/usr/bin/quarkos recipes check foo"
check "recipes-generator: a second unit of the recipe is copied and wanted by no target" bash -c '[ -f "$1/foo-helper.service" ] && [ ! -e "$1/multi-user.target.wants/foo-helper.service" ]' _ "${RG}/out"
UG="${SF}/usr/lib/systemd/user-generators/quarkos-recipes-user-generator"
mkdir -p "${RG}/root/foo/user-units" "${RG}/root/off/user-units" "${RG}/uout"
printf '[Service]\nExecStart=/usr/bin/notify\n' > "${RG}/root/foo/user-units/foo-notify.service"
printf '[Service]\nExecStart=/usr/bin/notify\n' > "${RG}/root/off/user-units/off-notify.service"
QUARKOS_RECIPES_ROOT="${RG}/root" sh "${UG}" "${RG}/uout"
check "recipes-user-generator: the session unit of a recipe is copied and wanted by sway-session.target" [ "$(readlink "${RG}/uout/sway-session.target.wants/foo-notify.service")" = ../foo-notify.service ]
check "recipes-user-generator: a recipe that is switched off has its unit and no want" bash -c '[ -f "$1/off-notify.service" ] && [ ! -e "$1/sway-session.target.wants/off-notify.service" ]' _ "${RG}/uout"
check "recipes-user-generator: it ends with status 0 when there is nothing" bash -c 'QUARKOS_RECIPES_ROOT="$1/none" sh "$2" "$1/uout"' _ "${RG}" "${UG}"
check "recipes-generator: the unit is a copy, not a link into /var" [ ! -L "${RG}/out/foo.service" ]
check "recipes-generator: it always ends with status 0, so it cannot hold up the boot" bash -c 'QUARKOS_RECIPES_ROOT="$1/none" sh "$2" "$1/out"' _ "${RG}" "${GEN}"
mkdir -p "${RG}/empty-out"
QUARKOS_RECIPES_ROOT="${RG}/none" sh "${GEN}" "${RG}/empty-out"
check "recipes-generator: with no recipes it writes nothing" [ -z "$(ls -A "${RG}/empty-out")" ]

# quarkos-motd-gather: the slow part of what quarkos status shows
MG="${T}/mg"
mkdir -p "${MG}/bin" "${MG}/home/.config/quarkos" "${MG}/rr/foo" "${MG}/rr/bar" "${MG}/rr/baz"
sed -e "s|^EXCLUDES=.*|EXCLUDES=${SF}/usr/share/quarkos/motd/secrets-exclude.txt|" "${LIBX}/quarkos-motd-gather" > "${MG}/gather"
real_jq "${MG}/bin"
fake "${MG}/bin" df 'printf "Filesystem Size Used Avail Use%% Mounted on\n/dev/vda3 100G 40G 60G 40%% /var\n"'
fake "${MG}/bin" ionice 'shift; exec "$@"'
fake "${MG}/bin" mise 'case "$1" in
  outdated) [ -z "${QUARKOS_TEST_OFFLINE:-}" ] || exit 1; echo "{\"a\":{\"current\":\"1.0\",\"latest\":\"1.1\"},\"b\":{\"current\":\"26.6.0~aube~abc\",\"latest\":\"26.6.0\"},\"c\":{\"current\":null,\"latest\":\"2\"}}" ;;
esac'
fake "${MG}/bin" grype '[ "$1" = db ] && exit 0
echo "$*" >> "${QUARKOS_TEST_LOG}.grype"
while [ -n "${QUARKOS_TEST_HOLD:-}" ] && [ ! -e "${QUARKOS_TEST_HOLD}" ]; do sleep 0.1; done
echo "[]" > /dev/null
cat << J
{"matches":[{"vulnerability":{"id":"CVE-2026-1","severity":"High","fix":{"state":"fixed"}},"artifact":{"name":"openssl","locations":[{"path":"/usr/lib/libssl.so"}]}},
{"vulnerability":{"id":"CVE-2026-2","severity":"Critical","fix":{"state":"not-fixed"}},"artifact":{"name":"curl","locations":[]}},
{"vulnerability":{"id":"CVE-2026-3","severity":"Low","fix":{"state":"fixed"}},"artifact":{"name":"zlib","locations":[]}}]}
J'
fake "${MG}/bin" betterleaks 'echo "$*" >> "${QUARKOS_TEST_LOG}.bl"
while [ $# -gt 0 ]; do case "$1" in -o) out="$2"; shift ;; --config) cp "$2" "${QUARKOS_TEST_LOG}.blconfig"; shift ;; esac; shift; done
[ -z "${QUARKOS_TEST_BL_CRASH:-}" ] || exit 2
echo "{\"findings\":[{\"location\":{\"path\":\"/home/x/.aws/credentials\",\"start_line\":3},\"rule_id\":\"aws-access-key\"}]}" > "$out"
exit 1'
printf '{"version": "1.0"}\n' > "${MG}/rr/foo/state.json"
printf '{"version": "2.0"}\n' > "${MG}/rr/bar/state.json"
printf '{"version": "1.10"}\n' > "${MG}/rr/baz/state.json"
printf '{"foo":{"latest":"1.2"},"bar":{"latest":"1.9"},"baz":{"latest":"1.9"}}\n' > "${MG}/rr/updates.json"
printf '**/.cache2/**\n' > "${MG}/home/.config/quarkos/motd-secrets-exclude"
S="${MG}/state"
gather() { # gather [VAR=value ...]: one run
    env HOME="${MG}/home" XDG_CONFIG_HOME="${MG}/home/.config" PATH="${MG}/bin:${PATH}" QUARKOS_MOTD_STATE="${S}" \
        QUARKOS_RECIPES_ROOT="${MG}/rr" QUARKOS_TEST_LOG="${MG}/log" "$@" bash "${MG}/gather"
}
val() { sed -n "s/^$1=//p" "${S}" | head -n1; }
: > "${MG}/hold-marker"
rm -f "${MG}/hold-marker"
gather QUARKOS_TEST_HOLD="${MG}/hold-marker" &
FIRST=$!
wait_for 20 grep -q '^disk_percent=' "${S}"
check "motd-gather: the quick facts are written at once, before the scans have finished" bash -c 'grep -q "^disk_percent=40%" "$1" && grep -q "^grype_available=pending" "$1"' _ "${S}"
check "motd-gather: a second run while one is working leaves at once and changes nothing" bash -c 'cd "$3"; env HOME="$1/home" PATH="$1/bin:$PATH" QUARKOS_MOTD_STATE="$2" QUARKOS_TEST_LOG="$1/log2" bash "$1/gather"; [ "$?" = 0 ] && [ ! -e "$1/log2.grype" ]' _ "${MG}" "${S}" "${MG}"
touch "${MG}/hold-marker"
wait "${FIRST}"
check "motd-gather: the first run ends with status 0" [ "$?" = 0 ]
check "motd-gather: the newer releases are kept with the version they were seen for, and an npm tool with a hash after its version is not outdated" bash -c '[ "$(sed -n "/^\[mise_outdated\]$/,/^$/p" "$1" | grep -c .)" = 2 ] && grep -qx "$(printf "a\t1.0\t1.1")" "$1" && grep -q "^mise_checked=2" "$1"' _ "${S}"
env HOME="${MG}/home" PATH="${MG}/bin:${PATH}" QUARKOS_MOTD_STATE="${MG}/s2" QUARKOS_RECIPES_ROOT=/nonexistent QUARKOS_TEST_LOG="${MG}/log3" QUARKOS_TEST_HOLD="${MG}/hold-marker" QUARKOS_TEST_OFFLINE=1 bash "${MG}/gather"
check "motd-gather: without a network it does not say that the tools were checked" grep -qx "mise_checked=" "${MG}/s2"
check "motd-gather: a recipe with a newer release is listed, an older one is not (1.10 is newer than 1.9)" grep -qx "recipes_update_list=foo 1.2" "${S}"
check "motd-gather: vulnerabilities are counted by severity" bash -c 'grep -qx "grype_high=1" "$1" && grep -qx "grype_critical=1" "$1" && grep -qx "grype_available=true" "$1"' _ "${S}"
check "motd-gather: an incident has its id, severity, package, path and fix state" bash -c 'grep -qP "^CVE-2026-1\tHigh\topenssl\t/usr/lib/libssl.so\tfixed$" "$1" && grep -qP "^CVE-2026-2\tCritical\tcurl\tunknown\tnot-fixed$" "$1" && ! grep -q "CVE-2026-3" "$1"' _ "${S}"
check "motd-gather: the secrets found are counted, with the file, the rule and the line" bash -c 'grep -qx "secrets_findings=1" "$1" && grep -qP "^/home/x/.aws/credentials\taws-access-key\t3\tunknown$" "$1"' _ "${S}"
check "motd-gather: the scans are marked as done" bash -c '[ -n "$(sed -n "s/^scan_timestamp=//p" "$1")" ]' _ "${S}"
check "motd-gather: the state is private to the person" [ "$(stat -c %a "${S}")" = 600 ]
check "motd-gather: nothing is left beside the state file" bash -c '[ "$(ls "$1" | grep -c "^state")" = 2 ]' _ "${MG}"
gr="$(cat "${MG}/log.grype")"
check "motd-gather: grype is told the distribution, so that it does not guess" has "${gr}" "--distro"
check "motd-gather: the container store and the ostree repository are not scanned" bash -c 'echo "$1" | grep -q -- "--exclude /var/lib/containers/\*\*" && echo "$1" | grep -q -- "--exclude /ostree/\*\*"' _ "${gr}"
check "motd-gather: the patterns reach grype as globs, not as the list of what is in /proc now" bash -c 'echo "$1" | grep -q -- "--exclude /proc/\*\* " && ! echo "$1" | grep -q -- "--exclude /proc/1 "' _ "${gr}"
check "motd-gather: there is no Flatpak to leave out any more" hasnt "${gr}" "flatpak"
bl="$(cat "${MG}/log.blconfig")"
check "motd-gather: the secrets scan skips the folders of the exclude file as paths" has "${bl}" '\.ssh'
check "motd-gather: and the ones the person added" has "${bl}" '\.cache2'
check "motd-gather: and has no leftover Flatpak path" hasnt "${bl}" "flatpak"
check "motd-gather: it reads the default rules too" has "${bl}" "useDefault = true"
check "motd-gather: the report is redacted and the scan is on the home folder" has "$(cat "${MG}/log.bl")" "--redact"
n1="$(wc -l < "${MG}/log.grype")"
gather > /dev/null
check "motd-gather: a second run soon after does not scan again" [ "$(wc -l < "${MG}/log.grype")" = "${n1}" ]
check "motd-gather: and carries the results over" bash -c 'grep -qx "grype_high=1" "$1" && grep -qx "secrets_findings=1" "$1" && grep -q "CVE-2026-1" "$1"' _ "${S}"
aged() { sed -i "s/^scan_timestamp=.*/scan_timestamp=$(date -u -d "$1 hours ago" +%FT%TZ)/" "${S}"; }
aged 10
gather > /dev/null
check "motd-gather: results 10 hours old are still used" [ "$(wc -l < "${MG}/log.grype")" = "${n1}" ]
aged 12
gather > /dev/null
check "motd-gather: results 12 hours old are scanned again, so twice a day" [ "$(wc -l < "${MG}/log.grype")" = $((n1 + 1)) ]
n1=$((n1 + 1))
gather QUARKOS_MOTD_SCAN_MAX_AGE=0 > /dev/null
check "motd-gather: with a maximum age of 0 it scans every time" [ "$(wc -l < "${MG}/log.grype")" = $((n1 + 1)) ]
rm -f "${S}"
gather QUARKOS_TEST_BL_CRASH=1 > /dev/null
check "motd-gather: a secrets scan that crashed is recorded as failed" [ "$(val secrets_available)" = failed ]
check "motd-gather: and is not counted as done, so the next run tries again" [ -z "$(val scan_timestamp)" ]

echo "${passes} passed, ${fails} failed"
[ "${fails}" = 0 ]
