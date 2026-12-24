# shellcheck shell=bash
# quarkos: activates mise (its tools and per-project versions) in interactive bash. zsh, the shell
# of every account, gets it from /etc/quarkos/zshrc.
# It lives here and not in ~/.bashrc.d because a new account gets no bash dot files at all (build.sh
# removes them from /etc/skel).
case "$-" in
*i*)
    if [ -n "${BASH_VERSION-}" ] && [ -z "${QUARKOS_MISE_BASH-}" ] && command -v mise > /dev/null 2>&1; then
        QUARKOS_MISE_BASH=1
        MISE_LOG_LEVEL=error eval "$(mise activate bash)"
        # mise prints one warning per tool, each time it resolves the tool list, when the lock file
        # lacks a tool: keep only its errors (the status box says what to do).
        if declare -F _mise_hook > /dev/null 2>&1; then
            _mise_hook() { eval "$(MISE_LOG_LEVEL=error /usr/bin/mise hook-env -s bash)"; }
        fi
    fi
    ;;
esac
