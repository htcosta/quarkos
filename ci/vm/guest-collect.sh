#!/bin/bash
# Run in the guest by ci/vm/run_boot.py, as root, on the serial console: what the machine looks like
# once it has booted. Every part starts with a "### name" line, which ci/vm/vmlib.py parse_sections
# splits on. A command that is not there or fails does not stop the others.
set +e
export LC_ALL=C SYSTEMD_COLORS=0 SYSTEMD_PAGER=cat
section() { printf '\n### %s\n' "$1"; }

section kernel
uname -r
cat /proc/cmdline
section os-release
grep -E '^(NAME|VERSION_ID|IMAGE_ID|IMAGE_VERSION|BUILD_ID)=' /usr/lib/os-release
section secureboot
od -An -t u1 /sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c 2> /dev/null | tr -s ' '
cat /sys/kernel/security/lockdown 2> /dev/null
section selinux
getenforce
journalctl -b --no-pager -g 'avc:  denied' 2> /dev/null | grep -c 'avc:  denied'
section storage
lsblk -o NAME,SIZE,FSTYPE,MOUNTPOINTS 2>&1 | head -20
for d in $(blkid -t TYPE=crypto_LUKS -o device 2> /dev/null); do
  echo "-- $d"
  cryptsetup luksDump "$d" 2>&1 | grep -E '^(Version|Cipher|PBKDF|Keyslots|Tokens|\s+[0-9]+: )' | head -30
done
section bootloader
findmnt --noheadings /boot/efi /efi 2>&1 | head -3
echo "-- bootupctl status"
bootupctl status 2>&1 | head -12
echo "-- the ESP device unit"
systemctl status 'dev-disk-by\x2ddesignator-esp.device' --no-pager 2>&1 | head -8
section selinux-denials
journalctl -b --no-pager -g 'avc:  denied' 2> /dev/null | sed -E 's/^.*(avc:  denied)/\1/' | cut -c1-300 | head -30
section units-not-clean
systemctl list-units --all --no-pager --plain --no-legend --state=failed,activating,auto-restart,deactivating,reloading 2> /dev/null | cut -c1-160 | head -30
section units-not-clean-journal
for u in $(systemctl list-units --all --no-pager --plain --no-legend --state=failed,activating,auto-restart 2> /dev/null | awk '{print $1}' | head -5); do
  echo "-- $u"
  echo "wanted by:"; systemctl list-dependencies --reverse --plain --no-pager "$u" 2> /dev/null | sed 1d | head -8
  journalctl -b -u "$u" --no-pager --quiet 2> /dev/null | cut -c1-200 | head -12
done
section dns
quarkos system dns 2>&1 | head -20
resolvectl status --no-pager 2>&1 | head -40
resolvectl query --no-pager example.com 2>&1 | head -6
echo "-- which servers have been used, and how"
resolvectl show-server-state --no-pager 2>&1 | head -50
echo "-- what NetworkManager gave the connection"
nmcli -t -f NAME connection show --active 2> /dev/null | while read -r name; do
  echo "connection: $name"
  nmcli -t -f connection.dns-over-tls,ipv4.ignore-auto-dns,ipv4.dns-priority connection show "$name" 2>&1 | head -6
done
section journal-warnings
journalctl -b -p warning..warning --no-pager --quiet | cut -c1-220 | tail -40
section greeter
systemctl show greetd.service -p ActiveState -p SubState -p ActiveEnterTimestampMonotonic
pgrep -a -f quarkos-greeter | head -3
section analyze-time
systemd-analyze time --no-pager
section analyze-blame
systemd-analyze blame --no-pager | head -25
section analyze-chain
systemd-analyze critical-chain --no-pager | head -30
section analyze-security
systemd-analyze security --no-pager 2>&1 | head -120
section units
systemctl --failed --no-pager --plain --no-legend
echo "enabled-unit-files: $(systemctl list-unit-files --state=enabled --no-pager --plain --no-legend | wc -l)"
echo "running-services: $(systemctl list-units --type=service --state=running --no-pager --plain --no-legend | wc -l)"
section packages
echo "rpm-count: $(rpm -qa | wc -l)"
section package-list
rpm -qa --qf '%{NAME} %{VERSION}-%{RELEASE}\n' | sort
section memory
free -m
grep -E '^(MemTotal|MemAvailable|Slab|SUnreclaim|Cached|Shmem):' /proc/meminfo
section top-rss
ps -eo rss,pid,comm --sort=-rss | head -12
section cpu
cat /proc/loadavg
echo "processes: $(ps -e --no-headers | wc -l)"
echo "open-files: $(cat /proc/sys/fs/file-nr)"
section disk
df -h / /boot /var 2> /dev/null
echo "usr-size-kb: $(du -sxk /usr 2> /dev/null | cut -f1)"
section ports
ss -H -tulpn
section suid
find / -xdev -perm -4000 -type f 2> /dev/null
section modules
echo "loaded-modules: $(lsmod | tail -n +2 | wc -l)"
section journal-errors
echo "errors-this-boot: $(journalctl -b -p err --no-pager --quiet | wc -l)"
echo "warnings-this-boot: $(journalctl -b -p warning --no-pager --quiet | wc -l)"
journalctl -b -p err --no-pager --quiet | tail -60
section kernel-messages
dmesg --level=err,warn 2> /dev/null | tail -40
section bootc
bootc status 2> /dev/null | head -30
section audit
quarkos check audit --plain 2>&1
echo "collect-done"
