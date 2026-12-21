# shellcheck shell=sh
# Shared by the scripts that need to know which quarkos theme is in use. Source it, then call
# theme_name, theme_dir, theme_login_mode and theme_wallpaper.
#
# The theme is one setting of the machine, in /etc/quarkos/theme.conf:
#   theme=iris         the name of the theme: a folder of /usr/share/quarkos/themes (the ones of the
#                      image) or of /etc/quarkos/themes (the ones added with quarkos theme add)
#   login=dark         the look of the login screen and the boot menu: dark or light
#   wallpaper=haze     the wallpaper, one of the names quarkos theme wallpaper lists
# The variables below are for trying the scripts in a scratch folder (the tests).
QUARKOS_ETC=${QUARKOS_ETC:-/etc/quarkos}
QUARKOS_SHARE=${QUARKOS_SHARE:-/usr/share/quarkos}

# conf_get KEY DEFAULT: the value of KEY in theme.conf
conf_get() {
    v=$(sed -n "s/^$1[[:space:]]*=[[:space:]]*//p" "$QUARKOS_ETC/theme.conf" 2> /dev/null | head -n1 | tr -d ' \t\r') || v=
    printf '%s\n' "${v:-$2}"
}

# a name is letters, digits, - and _ (it ends up in paths)
valid_name() {
    case "$1" in
        "" | *[!A-Za-z0-9_-]*) return 1 ;;
    esac
}

theme_name() {
    n=$(conf_get theme iris)
    valid_name "$n" || n=iris
    printf '%s\n' "$n"
}

# the folder of a theme: the machine's own (added with quarkos theme add) before the image's
theme_dir() {
    valid_name "$1" || return 1
    for d in "$QUARKOS_ETC/themes/$1" "$QUARKOS_SHARE/themes/$1"; do
        if [ -f "$d/tokens.json" ]; then
            printf '%s\n' "$d"
            return 0
        fi
    done
    return 1
}

# the folder of the theme in use; iris if the setting names a theme that is gone
theme_dir_in_use() {
    theme_dir "$(theme_name)" || theme_dir iris
}

theme_login_mode() {
    m=$(conf_get login dark)
    case "$m" in dark | light) printf '%s\n' "$m" ;; *) printf 'dark\n' ;; esac
}

theme_wallpaper() {
    w=$(conf_get wallpaper "")
    valid_name "$w" || w=
    printf '%s\n' "$w"
}

# conf_set KEY VALUE: writes the key into theme.conf (as root), keeping the other lines
conf_set() {
    f="$QUARKOS_ETC/theme.conf"
    mkdir -p "$QUARKOS_ETC"
    touch "$f"
    tmp="$f.new"
    grep -v "^$1[[:space:]]*=" "$f" > "$tmp" || true
    printf '%s=%s\n' "$1" "$2" >> "$tmp"
    chmod 0644 "$tmp"
    mv -f "$tmp" "$f"
}

# link_wallpaper: points /etc/quarkos/background/dark.png and light.png at the wallpaper of the
# theme in use (as root). The wallpaper is the one in theme.conf if the theme has it, else the
# theme's own default (the wallpaper line of its theme.toml), else haze, else the first one.
link_wallpaper() {
    dir=$(theme_dir_in_use) || return 1
    w=$(theme_wallpaper)
    if [ -z "$w" ] || [ ! -e "$dir/wallpapers/$w-dark.png" ]; then
        w=$(sed -n 's/^wallpaper[[:space:]]*=[[:space:]]*"\(.*\)"/\1/p' "$dir/theme.toml" 2> /dev/null | head -n1)
        # then haze, the quietest, then the first one there is
        [ -e "$dir/wallpapers/${w:-x}-dark.png" ] || w=haze
        [ -e "$dir/wallpapers/$w-dark.png" ] || w=$(ls "$dir"/wallpapers/*-dark.png 2> /dev/null | head -n1 | sed 's|.*/||; s|-dark\.png$||')
    fi
    [ -n "$w" ] || return 1
    mkdir -p "$QUARKOS_ETC/background"
    ln -sfn "$dir/wallpapers/$w-dark.png" "$QUARKOS_ETC/background/dark.png"
    ln -sfn "$dir/wallpapers/$w-light.png" "$QUARKOS_ETC/background/light.png"
    printf '%s\n' "$w"
}

# wallpaper_current: the name of the wallpaper the links in /etc/quarkos/background name
wallpaper_current() {
    t=$(readlink "$QUARKOS_ETC/background/dark.png" 2> /dev/null) || return 1
    t=${t##*/}
    printf '%s\n' "${t%-dark.png}"
}
