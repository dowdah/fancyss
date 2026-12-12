#!/bin/sh
# Router-side, before arming. The verified official archive has been extracted in
# /tmp/shadowsocks, and the hash files + overlay are private under /tmp/f364.
set -eu
set -o pipefail
umask 077
export PATH=/koolshare/bin:/usr/sbin:/usr/bin:/bin:/sbin
T=/tmp/f364
cd /tmp/shadowsocks
test "$(cat .valid)" = hnd
test "$(cat ss/version)" = 3.6.4
test "$(dbus get ss_basic_version_local)" = 3.5.30
test "$(dbus get ss_basic_pkg_type)" = full
test "$(dbus get ss_basic_pkg_arch)" = hnd
test "$(dbus get ss_basic_mode)" = 7
test "$(dbus get ss_basic_shunt_hot_reload)" = 0
test ! -e /data/rw_test
test -s /jffs/f364/tested
sha256sum -c "$T/before.sha256"
cp -R "$T/overlay/"* .
sha256sum -c "$T/after.sha256"
for f in migrate.sh ss/ssconfig.sh scripts/ss_node_shunt.sh scripts/f364-vowifi scripts/ss_runtime_nodes.sh scripts/ss_partial_apply.sh; do
    /bin/sh -n "$f"
done
scripts/f364-vowifi emit >/dev/null
sed -n '/^fss_shunt_custom_domain_to_tokens() {/,/^}/p' scripts/ss_node_shunt.sh > "$T/tokens.sh"
. "$T/tokens.sh"
for group in google_ai docker_hub_pull cm_recording_body; do
    sort -u "/tmp/fancyss_shunt/rules/$group.domains" | sha256sum | cut -d' ' -f1 > "$T/$group.domains.old"
    dbus get ss_basic_shunt_custom_presets | base64 -d |
        jq -er --arg name "custom_$group" '.[]|select(.id==$name)|.domain_b64' |
        base64 -d | fss_shunt_custom_domain_to_tokens | sort -u | sha256sum | cut -d' ' -f1 > "$T/$group.domains.next"
    cmp -s "$T/$group.domains.old" "$T/$group.domains.next"
done
F364_PREFLIGHT=1 /bin/sh /tmp/shadowsocks/migrate.sh >"$T/precheck.log" 2>&1
grep '^space_kib' "$T/precheck.log"
