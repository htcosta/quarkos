#!/bin/bash
# The shell scripts and programs in system_files, against fake programs, quarkos addons,
# fetch-tools, the vendor repository files, the check of the accepted Go findings and the library of
# the virtual machine test.
# tools: github:jqlang/jq
# apk: python-3.14 gpg gpg-agent coreutils findutils grep sed gawk diffutils util-linux openssl
# shellcheck source=../lib.sh
. "$(dirname "$0")/../lib.sh"
# the tests that need gpg fail when it is missing in the pipeline, they do not skip
export QUARKOS_REQUIRE_GPG=1
gate scripts bash tests/test_scripts.sh
gate programs bash tests/test_programs.sh
gate key bash tests/test_key.sh
gate portal-filechooser bash -c 'python3 tests/test_portal_filechooser.py > /dev/null'
gate ui bash -c 'python3 tests/test_ui.py > /dev/null'
gate tools bash -c 'python3 tests/test_tools.py > /dev/null'
gate tool-pins bash -c 'python3 tests/test_tool_pins.py > /dev/null'
gate release-age bash -c 'python3 tests/test_release_age.py > /dev/null'
gate tool-provenance bash -c 'python3 tests/test_tool_provenance.py > /dev/null'
gate base-image bash -c 'python3 tests/test_base_image.py > /dev/null'
gate greeter bash -c 'python3 tests/test_greeter.py > /dev/null'
gate auth bash -c 'python3 tests/test_auth.py > /dev/null'
gate login-theme bash -c 'python3 tests/test_login_theme.py > /dev/null'
gate lock bash -c 'python3 tests/test_lock.py > /dev/null'
gate addons bash -c 'python3 tests/test_addons.py > /dev/null'
gate addons-package bash -c 'python3 tests/test_addons_package.py > /dev/null'
gate twingate-firewall bash -c 'python3 tests/test_twingate_firewall.py > /dev/null'
gate twingate-dns bash -c 'python3 tests/test_twingate_dns.py > /dev/null'
gate fetch-tools bash -c 'python3 tests/test_fetch_tools.py > /dev/null'
gate vendor-repos bash -c 'python3 tests/test_vendor_repos.py > /dev/null'
gate grype-evidence bash -c 'python3 tests/test_grype_evidence.py > /dev/null'
gate vm-lib bash -c 'python3 tests/test_vm_lib.py > /dev/null'
gate addons-publish bash -c 'python3 tests/test_addons_publish.py > /dev/null'
gate vm-addons bash -c 'python3 tests/test_vm_addons.py > /dev/null'
gate vm-session bash -c 'python3 tests/test_vm_session.py > /dev/null'
gate vm-update bash -c 'python3 tests/test_vm_update.py > /dev/null'
gate changes bash -c 'python3 tests/test_changes.py > /dev/null'
gate gate bash -c 'python3 tests/test_gate.py > /dev/null'
gate osv-gate bash -c 'python3 tests/test_osv_gate.py > /dev/null'
gate release bash -c 'python3 tests/test_release.py > /dev/null'
gate permissive-deny bash -c 'python3 tests/test_permissive_deny.py > /dev/null'
gate addons-summary bash -c 'python3 tests/test_addons_summary.py > /dev/null'
gate release-report bash -c 'python3 tests/test_release_report.py > /dev/null'
gate promote bash -c 'python3 tests/test_promote.py > /dev/null'
gate promote-notes bash -c 'python3 tests/test_promote_notes.py > /dev/null'
gate channel bash -c 'python3 tests/test_channel.py > /dev/null'
gate image-watch bash -c 'python3 tests/test_image_watch.py > /dev/null'
gate advisories bash -c 'python3 tests/test_advisories.py > /dev/null'
gate rollback bash -c 'python3 tests/test_rollback.py > /dev/null'
gate cleanup bash -c 'python3 tests/test_cleanup.py > /dev/null'
gate release-engineer bash -c 'python3 tests/test_release_engineer.py > /dev/null'
gate vm-soak bash -c 'python3 tests/test_vm_soak.py > /dev/null'
finish
