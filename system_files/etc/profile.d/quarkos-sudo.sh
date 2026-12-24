# shellcheck shell=sh
# sudo is not installed on quarkos (docs/src/content/docs/security/hardening.md D2): run0 is
# the replacement. The alias is only a convenience for the common case (`sudo cmd`) in interactive
# bash; run0 has its own options (`run0 --user=name cmd`, not `sudo -u name cmd`). zsh gets the same
# alias from /etc/quarkos/zsh-aliases.zsh.
# run0 also sets the terminal title to an emoji (a red circle) that the font cannot draw, so it
# shows as a box in the title of the window
export SYSTEMD_ADJUST_TERMINAL_TITLE=0
case "$-" in *i*) alias sudo=run0; alias run0="run0 --background=" ;; esac
