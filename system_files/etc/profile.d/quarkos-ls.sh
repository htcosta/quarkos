# shellcheck shell=sh
# quarkos: eza is the ls of interactive bash too (zsh gets it from /etc/quarkos/zsh-aliases.zsh),
# with the colours of the theme in use. No icons.
case "$-" in
*i*)
    if command -v eza >/dev/null 2>&1; then
        alias ls='eza --group-directories-first -l'
        alias ll='ls'
        # the colours of the theme in use (~/.config/quarkos/theme, see quarkos theme), the
        # iris dark ones before the first login has made the link
        if [ -z "${EZA_COLORS-}" ]; then
            for _quarkos_f in "$HOME/.config/quarkos/theme/eza.colors" /usr/share/quarkos/themes/iris/dark/eza.colors; do
                if [ -r "$_quarkos_f" ]; then
                    EZA_COLORS="$(command cat "$_quarkos_f")"
                    export EZA_COLORS
                    break
                fi
            done
            unset _quarkos_f
        fi
    fi
    ;;
esac
