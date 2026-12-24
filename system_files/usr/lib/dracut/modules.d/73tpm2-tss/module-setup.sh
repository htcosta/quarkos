#!/usr/bin/bash
# tpm2-tss (dracut module): what the initramfs needs to unlock the disk with the TPM
# (systemd-cryptsetup with the systemd-tpm2 token plugin of libcryptsetup).
# This file replaces the one of the dracut package (the image build copies it over it): that one
# refuses to run without the `tpm2` command of tpm2-tools, and the image does not ship tpm2-tools
# (systemd-cryptenroll and the token plugin talk to the TPM through the tpm2-tss libraries
# directly). The base image's 49-bootc-tpm2-tss.conf and the systemd-cryptsetup module both ask for
# the module by this name, so it has to keep it. Same files as the original installs, minus the
# tools.

# dracut sets udevrulesdir, systemdutildir, systemdsystemunitdir and initdir when it runs this
# file
# shellcheck disable=SC2154
check() {
    return 255 # only when another module (systemd-cryptsetup) or the base config asks for it
}

depends() {
    echo systemd-udevd
    return 0
}

installkernel() {
    hostonly=$(optional_hostonly) instmods '=drivers/char/tpm'
}

install() {
    inst_multiple -o \
        "$udevrulesdir"/60-tpm-udev.rules \
        "$udevrulesdir"/90-tpm.rules \
        "$systemdutildir"/system-generators/systemd-tpm2-generator \
        "$systemdsystemunitdir/tpm2.target"

    # the udev rules give /dev/tpm* to the group tss
    inst_sysusers tpm2-tss.conf
    inst_sysusers system-user-tss.conf
    grep -s '^tss:' "${dracutsysrootdir-}"/etc/passwd >> "$initdir/etc/passwd"
    grep -s '^tss:' "${dracutsysrootdir-}"/etc/group >> "$initdir/etc/group"

    inst_libdir_file \
        {"tls/$DRACUT_ARCH/",tls/,"$DRACUT_ARCH/",}"libtss2-esys.so.*" \
        {"tls/$DRACUT_ARCH/",tls/,"$DRACUT_ARCH/",}"libtss2-mu.so.*" \
        {"tls/$DRACUT_ARCH/",tls/,"$DRACUT_ARCH/",}"libtss2-rc.so.*" \
        {"tls/$DRACUT_ARCH/",tls/,"$DRACUT_ARCH/",}"libtss2-sys.so.*" \
        {"tls/$DRACUT_ARCH/",tls/,"$DRACUT_ARCH/",}"libtss2-tcti-device.so.*" \
        {"tls/$DRACUT_ARCH/",tls/,"$DRACUT_ARCH/",}"libtss2-tctildr.so.*" \
        {"tls/$DRACUT_ARCH/",tls/,"$DRACUT_ARCH/",}"libcryptsetup.so.*" \
        {"tls/$DRACUT_ARCH/",tls/,"$DRACUT_ARCH/",}"cryptsetup/libcryptsetup-token-systemd-tpm2.so" \
        {"tls/$DRACUT_ARCH/",tls/,"$DRACUT_ARCH/",}"libjson-c.so.*"
}
