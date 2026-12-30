# shellcheck shell=sh
# quarkos: cat is bat in an interactive bash or zsh (zsh reads this from zsh-aliases.zsh): the
# highlighting only, no frame, line numbers, pager or hard wrapping. Piped and redirected output is
# what cat writes, and \cat is the plain one.
case "$-" in
*i*)
    if command -v bat >/dev/null 2>&1; then
        # The quarkos theme is in a cache the image built. A cache of your own wins, and
        # `bat cache` itself must write there. BAT_THEME would override the theme of your bat
        # config, so it is only set when neither names one.
        bat() {
            if [ "${1-}" = cache ] || [ -n "${BAT_CACHE_PATH-}" ] ||
                [ -e "${XDG_CACHE_HOME:-$HOME/.cache}/bat/themes.bin" ]; then
                command bat "$@"
            elif [ -n "${BAT_THEME-}" ] || command grep -qs '^[[:space:]]*--theme' \
                "${BAT_CONFIG_PATH:-${XDG_CONFIG_HOME:-$HOME/.config}/bat/config}"; then
                BAT_CACHE_PATH=/usr/share/quarkos/bat command bat "$@"
            else
                BAT_CACHE_PATH=/usr/share/quarkos/bat BAT_THEME=quarkos command bat "$@"
            fi
        }
        alias cat='bat --paging=never --style=plain --wrap=never --color=auto'
    fi
    ;;
esac
