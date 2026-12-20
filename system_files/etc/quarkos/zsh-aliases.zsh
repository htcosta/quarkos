# quarkos zsh aliases: the generic ones from the dotfiles. Personal ones (incus, work shortcuts)
# stay in the user's own ~/.config/zsh/aliases.zsh, which is sourced after this file.

# Migrated from an old fish config -- fish's `alias name value` and
# zsh/POSIX `alias name="value"` are different syntax, but the
# semantics carry over directly, so this is a straight port, not a
# redesign.

# sudo is not installed on quarkos (docs/src/content/docs/security/hardening.md D2): run0 is
# the replacement. The alias is only a convenience for the common case (`sudo cmd`); run0 has its
# own options (`run0 --user=name cmd`, not `sudo -u name cmd`).
# run0 also sets the terminal title to an emoji (a red circle) that the font cannot draw, so it
# shows as a box in the title of the window
export SYSTEMD_ADJUST_TERMINAL_TITLE=0
alias sudo="run0"
# run0 paints the terminal background red and puts an emoji in front of the prompt while a root
# shell is open. The font has no glyph for that emoji, and the red rows are hard to read:
# --background= (empty) leaves the colours alone. The prompt of a root shell says it with a red
# "root" instead (starship).
alias run0="run0 --background="

# Ansible
alias as="ansible"
alias asp="ansible-playbook"
alias asv="ansible-vault"
alias asg="ansible-galaxy"

# OpenTofu (was Terraform in the old config -- `tofu` is OpenTofu's
# own real binary name, confirmed against mise's own registry
# (opentofu resolves via aqua:opentofu/opentofu) and this box's own
# resulting shim, not assumed to just be "terraform" under a new
# name). mise.toml's own [tools] already has opentofu, not terraform.
alias tf="tofu"
alias tfp="tofu plan"
alias tfa="tofu apply"
alias tfaa="tofu apply --auto-approve"
alias tfd="tofu destroy"

# Git
alias gta="git add --all"
alias gtc="git commit -m"
alias gto="git push origin"
alias gtl="git log --oneline"
alias gtd="git diff"

# k8s
alias k="kubectl"
alias kns="kubectl config set-context --current --namespace"

alias cl="clear"
alias c="cd"
alias mv="mv -iv"
# rm moves to the trash (~/.trash, and /root/.trash for root) instead of deleting: see `trash-it
# --help`. \rm is the real one (a full disk, a secret to destroy).
# Only zsh has this: the bash of the emergency shell keeps the real rm, so a full disk can always be
# cleaned.
alias rm="trash-it"
alias mkdir="mkdir -p"
alias ln="ln -ivs"
alias df="df -H"
alias du="du -h -x -s -- * | sort -r -h | head -20"
alias ls="eza --group-directories-first -l"
alias lsa="eza --group-directories-first -la"
alias ll="ls"
alias grep="grep --color=auto"
# y: the file manager (Yazi), which leaves you in the folder you were in when you quit it
y() {
    local tmp cwd
    tmp="$(mktemp -t yazi-cwd.XXXXXX)"
    command yazi "$@" --cwd-file="$tmp"
    cwd="$(< "$tmp")"
    [ -n "$cwd" ] && [ "$cwd" != "$PWD" ] && builtin cd -- "$cwd"
    rm -f -- "$tmp"
}
alias p="pwd"
alias ip="ip -c"
alias hg="history | grep"
