#!/bin/bash
# Tests of the security key: quarkos system key (its list of keys, the USBGuard rule, the lock
# setting), the program udev runs when a device goes away, and the PAM file and udev rule that ship.
# Fake udevadm, usbguard, pamu2fcfg, ykman, getent, id, run0 and loginctl in a scratch folder: no
# key and no root are needed. What a real key does is in the physical tests of issue 87.
set -u
cd "$(dirname "$0")/.." || exit 1
SF="$PWD/system_files"
export QUARKOS_SHARE="${SF}/usr/share/quarkos"
KEY="${SF}/usr/libexec/quarkos/cmd/key"
REMOVED="${SF}/usr/libexec/quarkos/key-removed"
T="$(mktemp -d)"
trap 'rm -rf "${T}"' EXIT
fails=0 passes=0
check() { # check NAME CONDITION-COMMAND...
    local name="$1"
    shift
    if "$@" > /dev/null 2>&1; then passes=$((passes + 1)); else fails=$((fails + 1)); echo "FAIL  ${name}"; fi
}
has() { case "$1" in *"$2"*) return 0 ;; esac; return 1; }
hasnt() { ! has "$1" "$2"; }

B="${T}/bin"
mkdir -p "${B}"
export QUARKOS_U2F_MAP="${T}/u2f_mappings" QUARKOS_KEY_CONF="${T}/etc/key.conf" QUARKOS_USBGUARD_DIR="${T}/rules.d"
export QUARKOS_TEST_LOG="${T}/log" QUARKOS_UI_COLOR=0 NO_COLOR=1 LC_ALL=C
mkdir -p "${T}/etc" "${QUARKOS_USBGUARD_DIR}"

# one security key (a hidraw device with ID_SECURITY_TOKEN, on the USB device 1-2) and a stick
cat > "${T}/one-key.db" << 'X'
P: /devices/pci0000:00/0000:00:14.0/usb1/1-2
M: 1-2
E: DEVPATH=/devices/pci0000:00/0000:00:14.0/usb1/1-2
E: DEVTYPE=usb_device
E: SUBSYSTEM=usb
E: PRODUCT=1050/407/526
E: ID_VENDOR_ID=1050
E: ID_MODEL_ID=0407
E: ID_SERIAL_SHORT=12345678
E: ID_MODEL_FROM_DATABASE=YubiKey 4/5 OTP+U2F+CCID

P: /devices/pci0000:00/0000:00:14.0/usb1/1-2/1-2:1.1/0003:1050:0407.0005/hidraw/hidraw1
N: hidraw1
E: SUBSYSTEM=hidraw
E: ID_SECURITY_TOKEN=1

P: /devices/pci0000:00/0000:00:14.0/usb1/1-3
E: DEVTYPE=usb_device
E: SUBSYSTEM=usb
E: ID_VENDOR_ID=0781
E: ID_MODEL_ID=5567
E: ID_MODEL_FROM_DATABASE=Flash Disk

P: /devices/pci0000:00/0000:00:14.0/usb1/1-3/1-3:1.0/host2/target2:0:0/2:0:0:0/block/sda
E: SUBSYSTEM=block
X
# the same key seen only by the kernel's PRODUCT (the database has no ids), no serial
cat > "${T}/product-key.db" << 'X'
P: /devices/pci0000:00/0000:00:14.0/usb1/1-2
E: DEVTYPE=usb_device
E: SUBSYSTEM=usb
E: PRODUCT=1050/407/526

P: /devices/pci0000:00/0000:00:14.0/usb1/1-2/1-2:1.1/0003:1050:0407.0005/hidraw/hidraw1
E: SUBSYSTEM=hidraw
E: ID_SECURITY_TOKEN=1
X
# a second key, on 1-4
{
    cat "${T}/one-key.db"
    cat << 'X'

P: /devices/pci0000:00/0000:00:14.0/usb1/1-4
E: DEVTYPE=usb_device
E: SUBSYSTEM=usb
E: ID_VENDOR_ID=1050
E: ID_MODEL_ID=0407
E: ID_SERIAL_SHORT=87654321
E: ID_MODEL_FROM_DATABASE=YubiKey 4/5 OTP+U2F+CCID

P: /devices/pci0000:00/0000:00:14.0/usb1/1-4/1-4:1.1/0003:1050:0407.0006/hidraw/hidraw2
E: SUBSYSTEM=hidraw
E: ID_SECURITY_TOKEN=1
X
} > "${T}/two-keys.db"
: > "${T}/no-key.db"

cat > "${B}/udevadm" << 'X'
#!/bin/sh
cat "${QUARKOS_TEST_UDEV}"
X
cat > "${B}/id" << 'X'
#!/bin/sh
case "$1" in -un) echo ana ;; -u) echo "${QUARKOS_TEST_UID:-1000}" ;; *) echo "${QUARKOS_TEST_UID:-1000}" ;; esac
X
cat > "${B}/getent" << 'X'
#!/bin/sh
case "$2" in ana | root | bob) exit 0 ;; esac
exit 2
X
# run0 logs the call and runs the command as root (QUARKOS_TEST_UID=0 is what the fake id says then)
cat > "${B}/run0" << 'X'
#!/bin/sh
echo "run0 $*" | sed -E 's/(--unit=quarkos-run-[a-z0-9]+)-[0-9a-f]{8} /\1 /' >> "${QUARKOS_TEST_LOG}"
while [ "${1#--}" != "$1" ]; do shift; done
QUARKOS_TEST_UID=0 exec "$@"
X
cat > "${B}/pamu2fcfg" << 'X'
#!/bin/sh
echo "pamu2fcfg $*" >> "${QUARKOS_TEST_LOG}"
[ -z "${QUARKOS_TEST_PAMFAIL:-}" ] || exit 1
echo "touch" >&2
printf '%s\n' ":${QUARKOS_TEST_CRED:-aGFuZGxl1,cHVia2V5MQ==,es256,+presence+pin}"
X
cat > "${B}/ykman" << 'X'
#!/bin/sh
echo "${QUARKOS_TEST_YKMAN:-PIN is set, with 8 attempt(s) remaining.}"
X
cat > "${B}/loginctl" << 'X'
#!/bin/sh
echo "loginctl $*" >> "${QUARKOS_TEST_LOG}"
X
cat > "${B}/usbguard" << 'X'
#!/bin/sh
echo "usbguard $*" >> "${QUARKOS_TEST_LOG}"
case "$1" in
    list-devices) cat "${QUARKOS_TEST_UGDEV}" ;;
    list-rules) cat "${QUARKOS_TEST_UGRULES}" ;;
esac
exit 0
X
chmod +x "${B}/"*
cat > "${T}/ug-devices" << 'X'
1: allow id 1d6b:0002 serial "0000:00:14.0" name "xHCI Host Controller" hash "aaa" parent-hash "bbb" via-port "usb1" with-interface 09:00:00 with-connect-type ""
5: allow id 8087:0a2b name "" hash "ccc" parent-hash "ddd" via-port "1-9" with-interface { e0:01:01 e0:01:01 } with-connect-type "hardwired"
6: allow id 046d:c52b name "USB Receiver" hash "eee" parent-hash "fff" via-port "1-1" with-interface { 03:01:01 03:01:02 03:00:00 } with-connect-type "hotplug"
7: block id 1050:0407 serial "12345678" name "YubiKey OTP+FIDO+CCID" hash "Zm9vYmFy" parent-hash "bbb" via-port "1-2" with-interface { 03:01:01 03:00:00 0b:00:00 } with-connect-type "hotplug"
X
sed -i '/^6:/d' "${T}/ug-devices"
cat > "${T}/ug-rules" << 'X'
1: allow with-connect-type "hardwired"
2: allow id 1d6b:0002 serial "0000:00:14.0" name "xHCI Host Controller" hash "aaa" parent-hash "bbb" via-port "usb1" with-interface 09:00:00 with-connect-type ""
3: block with-interface one-of { 01:*:* 02:*:* 03:*:* }
4: allow with-interface one-of { 08:*:* }
X
export QUARKOS_TEST_UGDEV="${T}/ug-devices" QUARKOS_TEST_UGRULES="${T}/ug-rules"

k() { # k ARGS...: the program as an ordinary user, with the fakes in front
    PATH="${B}:${PATH}" "${KEY}" "$@" 2>&1
}
kr() { # as root
    QUARKOS_TEST_UID=0 k "$@"
}
log() { cat "${T}/log" 2> /dev/null; }
: > "${T}/log"

# status
export QUARKOS_TEST_UDEV="${T}/no-key.db"
out="$(k status)"
check "key: status with no key says so" has "${out}" "none plugged in"
check "key: status says the login is not set up" has "${out}" "not set up for ana"
check "key: status suggests enroll" has "${out}" "quarkos system key enroll"
check "key: no argument is status" [ "$(k)" = "${out}" ]
export QUARKOS_TEST_UDEV="${T}/one-key.db"
out="$(k status)"
check "key: status names the key with its id and serial" has "${out}" "YubiKey 4/5 OTP+U2F+CCID (1050:0407, serial 12345678)"
check "key: the stick is not a key" hasnt "${out}" "Flash Disk"
check "key: only the key's USB device is listed, once" [ "$(grep -c 'serial 12345678' <<< "${out}")" = 1 ]
export QUARKOS_TEST_UDEV="${T}/product-key.db"
check "key: a key the database has no ids for is read from PRODUCT, with the zeros" has "$(k status)" "(1050:0407, no serial)"
check "key: status takes nothing more" [ "$(k status extra > /dev/null; echo $?)" = 2 ]

# enroll
export QUARKOS_TEST_UDEV="${T}/one-key.db"
out="$(k enroll)"
check "key: enroll runs pamu2fcfg with the fixed origin, the PIN option and the bare credential" has "$(log)" "pamu2fcfg -o pam://quarkos -i pam://quarkos -N -n"
check "key: the write is the only step run as root" bash -c '[ "$(grep -c "^run0" "$1")" = 1 ] && grep -q "^run0 --unit=quarkos-run-key --background= .*/cmd/key _write ana aGFuZGxl1,cHVia2V5MQ==,es256,+presence+pin$" "$1"' _ "${T}/log"
check "key: the list has the user and the credential, the colon of pamu2fcfg -n taken off" [ "$(cat "${QUARKOS_U2F_MAP}")" = "ana:aGFuZGxl1,cHVia2V5MQ==,es256,+presence+pin" ]
check "key: the list is readable by the login (0644)" [ "$(stat -c %a "${QUARKOS_U2F_MAP}")" = 644 ]
check "key: enroll says before the prompt to type the PIN and then touch the key" has "${out}" "type the PIN and press Enter, then touch the key"
check "key: enroll says what changed" has "${out}" "enrolled"
check "key: enroll says the password still works" has "${out}" "password"
QUARKOS_TEST_CRED="c2Vjb25k,c2Vjb25kcHVi,es256,+presence+pin" k enroll > /dev/null
check "key: a second key is added to the same line" [ "$(cat "${QUARKOS_U2F_MAP}")" = "ana:aGFuZGxl1,cHVia2V5MQ==,es256,+presence+pin:c2Vjb25k,c2Vjb25kcHVi,es256,+presence+pin" ]
k enroll > /dev/null
check "key: the same key twice is not added twice" [ "$(wc -l < "${QUARKOS_U2F_MAP}")" = 1 ] && [ "$(tr -cd ':' < "${QUARKOS_U2F_MAP}" | wc -c)" = 2 ]
printf 'bob:Ym9i,Ym9ia2V5,es256,+presence+pin\n' >> "${QUARKOS_U2F_MAP}"
check "key: status counts the keys of the user" has "$(k status)" "2 key(s) for ana"
before="$(cat "${QUARKOS_U2F_MAP}")"
: > "${T}/log"
check "key: enroll as root is refused" has "$(kr enroll)" "not for root"
check "key: ... and writes nothing" [ ! -s "${T}/log" ]
export QUARKOS_TEST_UDEV="${T}/no-key.db"
check "key: enroll without a key says to plug it in" has "$(k enroll)" "no security key found"
export QUARKOS_TEST_UDEV="${T}/two-keys.db"
check "key: enroll with two keys plugged in asks to unplug one" has "$(k enroll)" "2 security keys are plugged in"
export QUARKOS_TEST_UDEV="${T}/one-key.db"
out="$(QUARKOS_TEST_YKMAN="PIN: Not set" k enroll)"
check "key: a key with no PIN is told how to set one, before pamu2fcfg runs" has "${out}" "ykman fido access change-pin"
check "key: ... and nothing was asked of the key" hasnt "$(log)" "pamu2fcfg"
out="$(QUARKOS_TEST_PAMFAIL=1 k enroll)"
check "key: a pamu2fcfg that fails writes nothing" has "${out}" "the key was not read"
check "key: ... the list is as it was" [ "$(cat "${QUARKOS_U2F_MAP}")" = "${before}" ]
out="$(QUARKOS_TEST_CRED='bad cred' k enroll)"
check "key: something that is not a credential is refused" has "${out}" "not a credential"
check "key: ... the list is as it was" [ "$(cat "${QUARKOS_U2F_MAP}")" = "${before}" ]

# _write and _drop: the root halves
check "key: _write by an ordinary user is refused" has "$(k _write ana 'a,b,c,d')" "for the verbs of this program"
check "key: _write refuses a user that does not exist" has "$(kr _write nobody1 'a,b,c,d')" "no such user"
check "key: _write refuses a user name that is a path or a line of the list" has "$(kr _write 'ana:x' 'a,b,c,d')" "no such user"
check "key: _write refuses a credential with a colon (it would add a key to the line)" has "$(kr _write ana 'a,b,c,d:e,f,g,h')" "not a credential"
check "key: ... the list is as it was" [ "$(cat "${QUARKOS_U2F_MAP}")" = "${before}" ]

# remove
: > "${T}/log"
out="$(k remove)"
check "key: remove drops the line of the user" [ "$(cat "${QUARKOS_U2F_MAP}")" = "bob:Ym9i,Ym9ia2V5,es256,+presence+pin" ]
check "key: remove says the password only again" has "${out}" "ask for the password only"
out="$(k remove)"
check "key: remove with nothing set up says so and asks for no password" has "${out}" "nothing to remove"
check "key: ... no run0" [ "$(grep -c '^run0' "${T}/log")" = 1 ]

# usbguard
: > "${T}/log"
check "key: usbguard allow asks for root first" bash -c 'grep -q "^run0 --unit=quarkos-run-key --background= .*/cmd/key usbguard allow$" "$1"' _ <(k usbguard allow > /dev/null; cat "${T}/log")
: > "${T}/log"
out="$(kr usbguard allow)"
check "key: usbguard allow finds the key by its FIDO interface and says its name" has "${out}" "YubiKey OTP+FIDO+CCID (1050:0407)"
rule="$(grep '^allow' "${QUARKOS_USBGUARD_DIR}/25-quarkos-key.conf")"
check "key: the rule has the id, serial, name, hash and interfaces" [ "${rule}" = 'allow id 1050:0407 serial "12345678" name "YubiKey OTP+FIDO+CCID" hash "Zm9vYmFy" with-interface { 03:01:01 03:00:00 0b:00:00 }' ]
check "key: the rule has no port, no parent and no connect type (any port, the key is the same)" bash -c '! grep -E "via-port|parent-hash|with-connect-type" "$1"' _ "${QUARKOS_USBGUARD_DIR}/25-quarkos-key.conf"
check "key: the rule file is for root only" [ "$(stat -c %a "${QUARKOS_USBGUARD_DIR}/25-quarkos-key.conf")" = 600 ]
check "key: the file sorts before the rule that blocks by interface" [ "$(printf '25-quarkos-key.conf\n30-quarkos-storage.conf\n' | sort | head -n1)" = 25-quarkos-key.conf ]
check "key: the rule goes in the running set after the rule before the blocking one" has "$(log)" "usbguard append-rule -t -a 2 allow id 1050:0407"
check "key: the key plugged in now is allowed" has "$(log)" "usbguard allow-device 7"
check "key: the device that is built in is not a candidate" hasnt "$(log)" "allow-device 5"
sed -i '/^7:/a 8: block id 1050:0407 serial "99999999" name "YubiKey OTP+FIDO+CCID" hash "b3RoZXI=" parent-hash "bbb" via-port "1-5" with-interface { 03:01:01 03:00:00 } with-connect-type "hotplug"' "${T}/ug-devices"
out="$(kr usbguard allow)"
check "key: two keys in USBGuard: it asks which, and lists them" bash -c '[[ "$1" == *"2 devices look like a security key"* && "$1" == *"99999999"* ]]' _ "${out}"
: > "${T}/log"
kr usbguard allow --device 8 > /dev/null
check "key: --device picks one" bash -c 'grep -q "hash \"b3RoZXI=\"" "$1/25-quarkos-key.conf" && grep -q "allow-device 8" "$2"' _ "${QUARKOS_USBGUARD_DIR}" "${T}/log"
check "key: --device with a device that is no key is refused" has "$(kr usbguard allow --device 1)" "is not a security key"
check "key: --device wants a number" [ "$(k usbguard allow --device x > /dev/null; echo $?)" = 2 ]
cat >> "${T}/ug-rules" << 'X'
5: allow id 1050:0407 serial "99999999" name "YubiKey OTP+FIDO+CCID" hash "b3RoZXI=" with-interface { 03:01:01 03:00:00 }
X
: > "${T}/log"
out="$(kr usbguard forget)"
check "key: forget takes the rule file away" [ ! -e "${QUARKOS_USBGUARD_DIR}/25-quarkos-key.conf" ]
check "key: ... and the running rule with that hash" has "$(log)" "usbguard remove-rule 5"
check "key: ... and no other rule" [ "$(grep -c 'remove-rule' "${T}/log")" = 1 ]
check "key: forget with no rule says so" has "$(kr usbguard forget)" "nothing to take away"
check "key: usbguard status without a rule says the key is blocked" has "$(kr usbguard)" "is blocked"
check "key: usbguard with a word it does not know exits 2" [ "$(k usbguard sideways > /dev/null; echo $?)" = 2 ]
sed -i '/^8:/d' "${T}/ug-devices"
sed -i '/^7:/d' "${T}/ug-devices"
check "key: usbguard allow with no key in USBGuard says to plug it in" has "$(kr usbguard allow)" "sees no security key"

# lock
export QUARKOS_TEST_UDEV="${T}/one-key.db"
printf 'other=1\n' > "${QUARKOS_KEY_CONF}"
kr lock on > /dev/null
check "key: lock on writes the id and serial of the key and keeps the other lines" [ "$(cat "${QUARKOS_KEY_CONF}")" = $'other=1\nlock_key=1050:0407/12345678' ]
check "key: status shows it" has "$(k status)" "on for 1050:0407/12345678"
export QUARKOS_TEST_UDEV="${T}/product-key.db"
kr lock on > /dev/null
check "key: lock on again replaces the line, and a key with no serial is the id alone" [ "$(cat "${QUARKOS_KEY_CONF}")" = $'other=1\nlock_key=1050:0407' ]
kr lock off > /dev/null
check "key: lock off takes the line away" [ "$(cat "${QUARKOS_KEY_CONF}")" = "other=1" ]
export QUARKOS_TEST_UDEV="${T}/no-key.db"
check "key: lock on with no key plugged in is refused" has "$(kr lock on)" "no security key found"
check "key: ... and writes nothing" [ "$(cat "${QUARKOS_KEY_CONF}")" = "other=1" ]
check "key: lock asks for root" bash -c 'grep -q "key lock on$" "$1"' _ <(: > "${T}/log"; k lock on > /dev/null; cat "${T}/log")
check "key: a word lock does not know exits 2" [ "$(k lock sideways > /dev/null; echo $?)" = 2 ]

# the program udev runs when a device goes away
rm -f "${QUARKOS_KEY_CONF}"
removed() { # removed ENV=VALUE...: what the program does for that event; prints "lock" or "nothing"
    : > "${T}/log"
    env -i PATH="${PATH}" QUARKOS_KEY_CONF="${QUARKOS_KEY_CONF}" QUARKOS_LOGINCTL="${B}/loginctl" QUARKOS_TEST_LOG="${T}/log" "$@" bash "${REMOVED}"
    if grep -q 'loginctl lock-sessions' "${T}/log"; then echo lock; else echo nothing; fi
}
check "key-removed: with no setting nothing happens, whatever goes away" [ "$(removed ID_VENDOR_ID=1050 ID_MODEL_ID=0407)" = nothing ]
printf 'lock_key=1050:0407/12345678\n' > "${QUARKOS_KEY_CONF}"
check "key-removed: the key of the setting locks" [ "$(removed ID_VENDOR_ID=1050 ID_MODEL_ID=0407 ID_SERIAL_SHORT=12345678)" = lock ]
check "key-removed: a stick does not" [ "$(removed ID_VENDOR_ID=0781 ID_MODEL_ID=5567 ID_SERIAL_SHORT=1)" = nothing ]
check "key-removed: another key of the same make does not (the serial is different)" [ "$(removed ID_VENDOR_ID=1050 ID_MODEL_ID=0407 ID_SERIAL_SHORT=87654321)" = nothing ]
check "key-removed: an event with no serial for the same make locks" [ "$(removed ID_VENDOR_ID=1050 ID_MODEL_ID=0407)" = lock ]
check "key-removed: a device with no ids at all does nothing" [ "$(removed ACTION=remove)" = nothing ]
check "key-removed: the kernel's PRODUCT is read when the database has no ids (no leading zeros)" [ "$(removed PRODUCT=1050/407/526 ID_SERIAL_SHORT=12345678)" = lock ]
check "key-removed: ... and another product is not the key" [ "$(removed PRODUCT=1050/408/526)" = nothing ]
check "key-removed: upper case ids match" [ "$(removed ID_VENDOR_ID=1050 ID_MODEL_ID=0407 ID_SERIAL_SHORT=12345678 X=1)" = lock ]
printf 'lock_key=1050:0407\n' > "${QUARKOS_KEY_CONF}"
check "key-removed: a setting with no serial locks for any key of the make" [ "$(removed ID_VENDOR_ID=1050 ID_MODEL_ID=0407 ID_SERIAL_SHORT=87654321)" = lock ]
printf 'lock_key=\n' > "${QUARKOS_KEY_CONF}"
check "key-removed: an empty setting does nothing" [ "$(removed ID_VENDOR_ID=1050 ID_MODEL_ID=0407)" = nothing ]

# report: the facts of the machine, changes nothing
export QUARKOS_TEST_UDEV="${T}/one-key.db"
: > "${T}/log"
out="$(k report)"
check "key: report has the sections and the key" bash -c '[[ "$1" == *udev* && "$1" == *"1050:0407|12345678"* && "$1" == *usbguard* && "$1" == *"pam"* && "$1" == *selinux* ]]' _ "${out}"
check "key: report asks for no password" bash -c '! grep -q "^run0" "$1"' _ "${T}/log"
check "key: report takes nothing more" [ "$(k report x > /dev/null; echo $?)" = 2 ]

# what ships
PAMF="${SF}/usr/lib/pam.d/quarkos-key"
pam="$(grep -v '^#' "${PAMF}")"
check "pam: one auth line, sufficient, with pam_u2f" bash -c '[ "$(grep -c "^auth" <<< "$1")" = 1 ] && grep -qE "^auth +sufficient +pam_u2f.so " <<< "$1"' _ "${pam}"
check "pam: no touch-notice file (it is denied in polkit's helper and nothing reads it)" bash -c '[[ "$1 " == *" authpending_file= "* ]]' _ "${pam}"
check "pam: the PIN is required (pinverification=1) and the touch too" bash -c '[[ "$1" == *pinverification=1* && "$1" == *userpresence=1* ]]' _ "${pam}"
check "pam: no nouserok: it would make a user without a key succeed" hasnt "${pam}" "nouserok"
check "pam: no alwaysok" hasnt "${pam}" "alwaysok"
check "pam: the list is /etc/u2f_mappings and the origin is not the host name" bash -c '[[ "$1" == *authfile=/etc/u2f_mappings* && "$1" == *origin=pam://quarkos* && "$1" == *appid=pam://quarkos* ]]' _ "${pam}"
check "pam: the origin is the one enroll uses" bash -c 'grep -q "^ORIGIN=pam://quarkos$" "$1"' _ "${KEY}"
check "udev: the rule runs key-removed for a USB device that goes away" bash -c 'grep -q "ACTION==\"remove\".*usb_device.*RUN+=\"/usr/libexec/quarkos/key-removed\"" "$1"' _ "${SF}/usr/lib/udev/rules.d/80-quarkos-key.rules"
check "quarkos: the front door knows system key" bash -c 'grep -q "key) run key" "$1"' _ "${SF}/usr/bin/quarkos"
check "key: --help is short and has usage, verbs and examples" bash -c 'out=$("$1" --help 2>&1); [[ "$out" == *usage* && "$out" == *verbs* && "$out" == *examples* ]]' _ "${KEY}"
check "key: a verb it does not know exits 2" [ "$(k sideways > /dev/null; echo $?)" = 2 ]

echo "${passes} passed, ${fails} failed"
[ "${fails}" = 0 ]
