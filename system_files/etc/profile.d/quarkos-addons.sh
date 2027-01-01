# shellcheck shell=sh
# Commands installed with quarkos addons (not part of the image: the VPN clients, the password
# manager CLIs) are put here.
d=/var/lib/quarkos/addons/bin
case ":${PATH}:" in *:"${d}":*) ;; *) PATH="${PATH}:${d}" ;; esac
export PATH
