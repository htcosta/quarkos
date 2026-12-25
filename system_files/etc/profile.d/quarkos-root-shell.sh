# shellcheck shell=sh
# quarkos: `run0 -i` (and `sudo -i`) opens root's login shell, which Fedora makes bash. Hand that
# over to zsh, so root gets the same shell, prompt (starship) and editor setup as the account. Only
# for an interactive login that run0 started (it sets SUDO_USER): the emergency shell, a console
# login and scripts stay bash, so a broken zsh setup cannot lock anyone out of recovery. Also drops
# run0's prompt prefix (an emoji the font cannot draw); the red "root" of the prompt replaces it.
if [ -n "${BASH_VERSION-}" ] && [ "$(id -u)" = 0 ] && [ -n "${SUDO_USER-}" ] && [ -x /usr/bin/zsh ]; then
    case "$-" in
    *i*)
        unset SHELL_PROMPT_PREFIX SHELL_PROMPT_SUFFIX
        # Drop the sudo/run0 caller id: git trusts SUDO_UID to decide a repository is "owned" by
        # that user and so skips its safe.directory check when it runs as root. Without it, git in
        # a root shell treats a repository owned by the account as dubious and does not run its
        # config (filters, hooks) as root. SUDO_USER is kept, the prompt and the check above use it.
        unset SUDO_UID SUDO_GID
        SHELL=/usr/bin/zsh
        export SHELL
        exec /usr/bin/zsh -l
        ;;
    esac
fi
