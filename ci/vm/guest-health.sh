#!/bin/bash
# One sample of the health of the machine and the user's session, as key=value lines, for the soak
# (ci/vm/soak.py). Run by the root shell on the serial console every minute: it has to be quick.
#   bash guest-health.sh USER
u="${1:-tester}"
alive() { pgrep -u "$u" -x "$1" > /dev/null && echo 1 || echo 0; }
rss() { ps -u "$u" -o rss=,comm= 2> /dev/null | awk -v n="$1" '$2 ~ n {s += $1} END {print s + 0}'; }
read -r load1 _ < /proc/loadavg
echo "uptime_s=$(cut -d. -f1 /proc/uptime)"
echo "load1=$load1"
awk '/^MemTotal/ {t=$2} /^MemAvailable/ {a=$2} /^SwapTotal/ {st=$2} /^SwapFree/ {sf=$2} END {print "mem_total_kb=" t; print "mem_avail_kb=" a; print "swap_used_kb=" st - sf}' /proc/meminfo
echo "procs=$(find /proc -maxdepth 1 -name '[0-9]*' | wc -l)"
echo "zombies=$(ps -e -o stat= 2> /dev/null | awk '$1 ~ /^Z/ {c++} END {print c + 0}')"
for p in sway waybar mako greetd; do
  if [ "$p" = greetd ]; then echo "alive_$p=$(pgrep -x greetd > /dev/null && echo 1 || echo 0)"; else echo "alive_$p=$(alive "$p")"; fi
done
sway_pid=$(pgrep -u "$u" -x sway | head -1)
echo "fds_sway=$([ -n "$sway_pid" ] && find "/proc/$sway_pid/fd" -maxdepth 1 2> /dev/null | wc -l || echo 0)"
echo "rss_sway_kb=$(rss '^sway$')"
echo "rss_waybar_kb=$(rss '^waybar$')"
echo "rss_brave_kb=$(rss 'brave|chrome')"
echo "rss_terminals_kb=$(rss 'kitty|alacritty|foot')"
echo "failed_units=$(systemctl list-units --state=failed --no-legend --plain 2> /dev/null | wc -l)"
echo "kernel_bad=$(dmesg 2> /dev/null | grep -c -E 'BUG:|Oops|kernel panic|Out of memory|oom-kill|hung task|soft lockup|general protection')"
echo "kernel_warn=$(dmesg 2> /dev/null | grep -c -E 'WARNING:')"
echo "journal_errors=$(journalctl -b -p err --no-pager --quiet 2> /dev/null | wc -l)"
echo "coredumps=$(coredumpctl list --no-legend --no-pager 2> /dev/null | awk '{print $(NF-1)}' | sed 's|.*/||' | sort | uniq -c | awk '{printf "%s:%s,", $2, $1}')"
echo "var_used_pct=$(df --output=pcent /var 2> /dev/null | tail -1 | tr -dc 0-9)"
