# shellcheck shell=bash
# The look of every quarkos command, for shell: source it, then call the ui_ functions. The Python
# commands use ui.py, which prints the same things in the same way.
#
#   ui_title TEXT [RIGHT]         the first line: the name in the accent, a note at the right
#   ui_head NAME SUB RIGHT [KIND [WIDTH]]  the top of a box: a rule, a title with a muted word
#                                 after the name and a state at the right (coloured good, warn or
#                                 bad), a rule. WIDTH is the width of the box (quarkos status)
#   ui_rule [WIDTH]               a rule of the box, to close it
#   ui_ok LABEL [DETAIL]          a step that worked           (green tick)
#   ui_warn LABEL [DETAIL]        works, but look at it         (yellow !)
#   ui_fail LABEL [DETAIL]        a step that failed            (red cross)
#   ui_note LABEL [DETAIL]        nothing to do, a quiet state  (muted dot)
#   ui_muted TEXT [INDENT]        a muted line, indented: the rest of a long detail, or a remark
#   ui_record KIND NAME NOTE [FIELD...]  one record of a list: a line, or two on a narrow terminal
#   ui_kv LABEL VALUE             a muted label and its value, aligned
#   ui_next CMD [WHY]             a line of the "next" block (the block starts at the first one)
#   ui_error MESSAGE [FIX]        a failure on stderr, with the command that fixes it
#   ui_ask QUESTION [y|n]         a question; the answer is the exit status (0 = yes)
#   ui_need_root NAME "$@"        run the rest of this command as root: asks for the password once
#   ui_run_root NAME CMD...       run one step as root (the same one line, the same unit name)
#   ui_usage / ui_section / ui_row / ui_example   the layout of --help
#
# Colours are the terminal's own 16 (so the theme and its variant change them, also for text that is
# already on the screen) and the accent, which is colour 16 of the 256 table (Alacritty sets it from
# the theme). Nothing is coloured when NO_COLOR is set or the output is not a terminal. Colour is
# never the only signal: every state has a glyph, and on the Linux console (no Unicode) the glyphs
# are plain letters. QUARKOS_UI_COLOR=1 forces colour (the tests use it).

ui_init() {
    UI_C_RESET='' UI_C_GOOD='' UI_C_WARN='' UI_C_BAD='' UI_C_MUTE='' UI_C_ACC='' UI_C_BOLD='' UI_C_RULE=''
    if [ "${QUARKOS_UI_COLOR:-}" = 1 ] || { [ -t 1 ] && [ -z "${NO_COLOR:-}" ] && [ "${TERM:-dumb}" != dumb ]; }; then
        UI_C_RESET=$'\033[0m' UI_C_GOOD=$'\033[32m' UI_C_WARN=$'\033[33m' UI_C_BAD=$'\033[31m'
        UI_C_MUTE=$'\033[90m' UI_C_ACC=$'\033[1;38;5;16m' UI_C_BOLD=$'\033[1m'
        UI_C_RULE=$'\033[38;5;18m'
    fi
    case "${LC_ALL:-${LC_CTYPE:-${LANG:-}}}:${TERM:-}" in
        *UTF-8* | *utf8* | *UTF8*) UI_G_OK='✓' UI_G_WARN='!' UI_G_BAD='✗' UI_G_NOTE='·' UI_G_RULE='─' ;;
        *) UI_G_OK=ok UI_G_WARN='!' UI_G_BAD=x UI_G_NOTE='-' UI_G_RULE='-' ;;
    esac
    case "${TERM:-}" in linux) UI_G_OK=ok UI_G_WARN='!' UI_G_BAD=x UI_G_NOTE='-' UI_G_RULE='-' UI_C_RULE=$UI_C_MUTE ;; esac
    UI_LABEL_W=${UI_LABEL_W:-13}
    UI_NEXT_OPEN=
}
ui_init

# ui_cols: the width of the terminal, 80 when it is not one
ui_cols() {
    local c=${COLUMNS:-}
    [ -n "$c" ] || { [ -t 1 ] && c=$(tput cols 2> /dev/null); }
    printf '%s\n' "${c:-80}"
}

ui_title() {
    local right=${2:-} pad=
    if [ -n "$right" ]; then
        local n=$(($(ui_cols) - ${#1} - ${#right} - 2))
        [ "$n" -gt 1 ] || n=2
        pad=$(printf '%*s' "$n" '')
        printf '%s%s%s%s%s%s%s\n\n' "$UI_C_ACC" "$1" "$UI_C_RESET" "$pad" "$UI_C_MUTE" "$right" "$UI_C_RESET"
    else
        printf '%s%s%s\n\n' "$UI_C_ACC" "$1" "$UI_C_RESET"
    fi
}

# ui_rule [WIDTH]: a rule across the box (44 cells, or the terminal when it is narrower)
ui_rule() {
    local w=${1:-44} line
    [ "$w" -le "$(ui_cols)" ] || w=$(ui_cols)
    printf -v line '%*s' "$w" ''
    printf '%s%s%s\n' "$UI_C_RULE" "${line// /$UI_G_RULE}" "$UI_C_RESET"
}

# ui_head NAME SUB RIGHT [good|warn|bad [WIDTH]]: the top of a box that shows a state, such as
# "quarkos  status" with "needs attention" at the right edge of the box, between two rules
ui_head() {
    local c=$UI_C_MUTE n pad w=${5:-44}
    case "${4:-}" in good) c=$UI_C_GOOD ;; warn) c=$UI_C_WARN ;; bad) c=$UI_C_BAD ;; esac
    [ "$w" -le "$(ui_cols)" ] || w=$(ui_cols)
    n=$((w - ${#1} - ${#2} - ${#3} - 4))
    [ "$n" -gt 1 ] || n=2
    pad=$(printf '%*s' "$n" '')
    ui_rule "$w"
    printf ' %s%s%s  %s%s%s%s%s%s%s \n' "$UI_C_ACC" "$1" "$UI_C_RESET" "$UI_C_MUTE" "$2" "$UI_C_RESET" "$pad" "$c" "$3" "$UI_C_RESET"
    ui_rule "$w"
}

# ui_line COLOUR GLYPH LABEL DETAIL
ui_line() {
    if [ -n "${4:-}" ]; then
        printf '%s%s%s %-*s %s%s%s\n' "$1" "$2" "$UI_C_RESET" "$UI_LABEL_W" "$3" "$UI_C_MUTE" "$4" "$UI_C_RESET"
    else
        printf '%s%s%s %s\n' "$1" "$2" "$UI_C_RESET" "$3"
    fi
}
ui_ok() { ui_line "$UI_C_GOOD" "$UI_G_OK" "$@"; }
ui_warn() { ui_line "$UI_C_WARN" "$UI_G_WARN" "$@"; }
ui_fail() { ui_line "$UI_C_BAD" "$UI_G_BAD" "$@"; }
ui_note() { ui_line "$UI_C_MUTE" "$UI_G_NOTE" "$@"; }

# ui_muted TEXT [INDENT]: a muted line of its own, for the continuation of a long detail or a remark
ui_muted() { printf '%*s%s%s%s\n' "${2:-0}" '' "$UI_C_MUTE" "$1" "$UI_C_RESET"; }

# ui_record KIND NAME NOTE [FIELD...]: one record of a list. KIND is ok, warn, bad or note. The name
# and the fields are padded by the caller so that they line up. The note is muted: after the fields
# when the record fits the terminal, else on a line of its own under the name. UI_RECORD_WIDE=1 or
# 0 decides for a whole list (so that it does not mix rows and two-line records), empty decides per
# record.
ui_record() {
    local kind=$1 name=$2 note=$3 col g body shade='' gw
    shift 3
    case $kind in
        ok) col=$UI_C_GOOD g=$UI_G_OK ;;
        warn) col=$UI_C_WARN g=$UI_G_WARN ;;
        bad) col=$UI_C_BAD g=$UI_G_BAD ;;
        *) col=$UI_C_MUTE g=$UI_G_NOTE shade=$UI_C_MUTE ;;
    esac
    gw=${#UI_G_OK}
    g=$(printf '%-*s' "$gw" "$g")
    body=$(printf '%s  ' "$@")
    body=${body%"${body##*[! ]}"}
    printf ' %s%s%s %s%s%s  %s%s%s' "$col" "$g" "$UI_C_RESET" "$UI_C_BOLD" "$name" "$UI_C_RESET" "$shade" "$body" "$UI_C_RESET"
    if [ -z "$note" ]; then
        printf '\n'
    elif [ "${UI_RECORD_WIDE:-$([ $((${#g} + ${#name} + ${#body} + ${#note} + 6)) -le "$(ui_cols)" ] && echo 1)}" = 1 ]; then
        printf '  %s%s%s\n' "$UI_C_MUTE" "$note" "$UI_C_RESET"
    else
        printf '\n%*s%s%s%s\n' $((gw + 2)) '' "$UI_C_MUTE" "$note" "$UI_C_RESET"
    fi
}

ui_kv() {
    printf ' %s%-*s%s %s\n' "$UI_C_MUTE" "$UI_LABEL_W" "$1" "$UI_C_RESET" "$2"
}

ui_next() {
    if [ -z "$UI_NEXT_OPEN" ]; then
        printf '\n%snext%s\n' "$UI_C_ACC" "$UI_C_RESET"
        UI_NEXT_OPEN=1
    fi
    if [ -n "${2:-}" ]; then
        printf '  %s%s%s    %s%s%s\n' "$UI_C_BOLD" "$1" "$UI_C_RESET" "$UI_C_MUTE" "$2" "$UI_C_RESET"
    else
        printf '  %s%s%s\n' "$UI_C_BOLD" "$1" "$UI_C_RESET"
    fi
}

# ui_error colours stderr by its own terminal test, not stdout's
ui_error() {
    local bad='' mute='' bold='' reset=''
    if [ "${QUARKOS_UI_COLOR:-}" = 1 ] || { [ -t 2 ] && [ -z "${NO_COLOR:-}" ] && [ "${TERM:-dumb}" != dumb ]; }; then
        bad=$'\033[31m' mute=$'\033[90m' bold=$'\033[1m' reset=$'\033[0m'
    fi
    printf '%s%s%s %s\n' "$bad" "$UI_G_BAD" "$reset" "$1" >&2
    [ -z "${2:-}" ] || printf '  %sfix%s   %s%s%s\n' "$mute" "$reset" "$bold" "$2" "$reset" >&2
}

# the answer is read from the terminal; without one the default is taken
ui_ask() {
    local def=${2:-n} hint='[y/N]' a=
    [ "$def" = y ] && hint='[Y/n]'
    if [ -t 0 ]; then
        printf '%s?%s %s %s ' "$UI_C_ACC" "$UI_C_RESET" "$1" "$hint"
        read -r a || a=
    fi
    case "${a:-$def}" in y | Y | yes | YES) return 0 ;; *) return 1 ;; esac
}

# ui_unit NAME: the name of the unit run0 starts for NAME: quarkos-run-NAME-1a2b3c4d. The name says
# what it is (the polkit text shows it) and the number is new each time: two elevations of the same
# program at once (a key that toggles the theme while a password prompt of the theme is still open)
# would otherwise be refused with "unit already exists", and a key has no terminal to say so in.
ui_unit() { printf 'quarkos-run-%s-%04x%04x' "$1" "$RANDOM" "$RANDOM"; }

# ui_need_root NAME ARGS...: when this is not root, say so in one line and start the same command
# again as root through run0, in a unit of ui_unit.
# Call it with "$0" "$@" in place: ui_need_root theme "$@"
ui_need_root() {
    local name=$1
    shift
    [ "$(id -u)" -eq 0 ] && return 0
    ui_root_note
    exec run0 --unit="$(ui_unit "$name")" --background= "$(readlink -f "$0")" "$@"
}

ui_root_note() {
    printf '%sthis changes the system: it asks for the administrator password%s\n' "$UI_C_MUTE" "$UI_C_RESET"
}

# ui_run_root NAME CMD ARGS...: run one command as root, for a program that needs root for a step
# and not for the whole run (a theme change recolours your own session as you). As root already, it
# only runs the command. The exit status is the command's; a refused password is a failure.
ui_run_root() {
    local name=$1
    shift
    if [ "$(id -u)" -eq 0 ]; then
        "$@"
    else
        ui_root_note
        run0 --unit="$(ui_unit "$name")" --background= "$@"
    fi
}

ui_usage() { printf '%susage%s  %s\n\n' "$UI_C_MUTE" "$UI_C_RESET" "$1"; }
ui_section() { printf '%s%s%s\n' "$UI_C_ACC" "$1" "$UI_C_RESET"; }
ui_row() { printf '  %s%-*s%s %s%s%s\n' "$UI_C_BOLD" "${UI_ROW_W:-22}" "$1" "$UI_C_RESET" "$UI_C_MUTE" "$2" "$UI_C_RESET"; }
ui_example() { printf '  %s%s%s\n' "$UI_C_BOLD" "$1" "$UI_C_RESET"; }
