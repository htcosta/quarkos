# Commands installed with quarkos-recipes (not part of the image: the VPN clients, the password
# manager CLIs) are put here: /var/lib/quarkos/recipes/bin (/var/lib/quarkos/vpn/bin is where the
# VPN clients were before the tool had this name; it is still on the PATH until they are moved).
for d in /var/lib/quarkos/recipes/bin /var/lib/quarkos/vpn/bin; do
    case ":${PATH}:" in *:"${d}":*) ;; *) PATH="${PATH}:${d}" ;; esac
done
export PATH
