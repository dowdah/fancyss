#!/bin/sh
# Execute only from a detached, guarded router session after a successful preflight.
set -eu
umask 077
export PATH=/koolshare/bin:/usr/sbin:/usr/bin:/bin:/sbin
R=/jffs/f364
T=/tmp/f364
mark() { printf '%s %s\n' "$(date -u +%s)" "$1" >> "$T/phase"; }
test -f "$R/pending"
kill -0 "$(cat "$R/ready")"
test "$(dbus get ss_basic_version_local)" = 3.5.30
test "$(dbus get ss_basic_enable)" = 1
test "$(dbus get ss_basic_pkg_arch):$(dbus get ss_basic_pkg_type)" = hnd:full
test "$(/bin/sh "$R/identity.sh")" = "$(cat "$R/identity")"
test ! -e /data/rw_test
test ! -e /tmp/ss_backup
test ! -e /tmp/test_size.tar.gz
test ! -e /tmp/webtest.lock
test -z "$(pidof anytls-zig || :)"
grep -q '^space_kib' "$T/precheck.log"
(cd /tmp/shadowsocks; sha256sum -c "$T/after.sha256")
for group in google_ai cm_recording_body docker_hub_pull; do
    cmp -s "$T/$group.domains.old" "$T/$group.domains.next"
done
test "$(awk '/MemAvailable:/{print $2}' /proc/meminfo)" -gt 40000
test "$(df -k /jffs | awk 'END {print $4}')" -gt 5000
test "$(df -k /data | awk 'END {print $4}')" -gt 4000
# Confirm the router can still obtain the complete ciphertext before interrupting service.
set -o pipefail
test "$(curl -q -fsS --noproxy '*' --max-time 30 "$(cat "$R/url")" | sha256sum | cut -d' ' -f1)" = "$(cat "$R/digest")"
mark preflight_ok
trap 'mark failed; touch "$R/failed"' EXIT
for job in ssupdate ssnodeupdate sslatencyjob; do cru d "$job" || :; done
mark stopping
/bin/sh /koolshare/ss/ssconfig.sh stop > "$T/stop.log" 2>&1
test -z "$(pidof fss-anytls-client fss-anytls-webtest-client xray || :)"
for svc in /koolshare/perp/fss-anytls-*; do [ ! -f "$svc/rc.main" ] || exit 5; done
mark stopped
# See snapshot manifest. Never clean unrelated firmware records or mounted storage.
rm -f /koolshare/bin/fss-anytls-client /koolshare/bin/fss-anytls-webtest-client
rm -f "$T/isolated.json" "$T/iso.log" "$T/test.log"
rm -rf "$T/test"
mark installing
(umask 022; /bin/sh /tmp/shadowsocks/migrate.sh) > "$T/install.log" 2>&1
test "$(dbus get ss_basic_version_local)" = 3.6.4
(cd /koolshare; sha256sum -c "$T/live.sha256")
test "$(/bin/sh "$R/identity.sh")" = "$(cat "$R/identity")"
test "$(dbus get ss_basic_enable)" = 1
mark starting
(umask 022; /bin/sh /koolshare/ss/ssconfig.sh restart) > "$T/start.log" 2>&1
sleep 4
for s in xray smartdns anytls-zig airdns; do pidof "$s" >/dev/null; done
test "$(dbus get ss_basic_status)" = 1
mark started
trap - EXIT
