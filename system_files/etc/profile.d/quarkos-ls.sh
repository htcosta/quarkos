# quarkos: eza is the ls of interactive bash too (zsh gets it from /etc/quarkos/zsh-aliases.zsh),
# with the theme colours of dark or light. No icons.
case "$-" in
*i*)
    if command -v eza >/dev/null 2>&1; then
        alias ls='eza --group-directories-first -l'
        alias ll='ls'
        if [ -z "${EZA_COLORS-}" ] && [ -r /usr/share/quarkos/eza/quarkos-dark.colors ]; then
            EZA_COLORS="$(cat /usr/share/quarkos/eza/quarkos-dark.colors)"
            export EZA_COLORS
        fi
    fi
    ;;
esac
