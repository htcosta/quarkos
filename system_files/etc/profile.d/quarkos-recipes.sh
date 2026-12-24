# shellcheck shell=sh
# Commands installed with quarkos recipes (not part of the image: the VPN clients, the password
# manager CLIs) are put here.
d=/var/lib/quarkos/recipes/bin
case ":${PATH}:" in *:"${d}":*) ;; *) PATH="${PATH}:${d}" ;; esac
export PATH
