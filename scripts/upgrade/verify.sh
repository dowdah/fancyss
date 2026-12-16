#!/bin/sh
# Check after reseed, restart and final commit. No config or endpoint names on stdout.
set -eu
set -o pipefail
export PATH=/bin:/usr/bin:/usr/sbin:/sbin:/koolshare/bin
R=/jffs/f368
T=/tmp/f368
[ "$(dbus get ss_basic_version_local):$(dbus get softcenter_module_shadowsocks_version)" = 3.6.8:3.6.8 ]
for bin in timeout-zig dns_cache_mgr; do [ -x "/koolshare/bin/$bin" ] || exit 1; done
[ "$(dbus get ss_basic_status)" = 1 ]
[ "$(dbus get ss_basic_shunt_hot_reload)" = "$1" ]
/bin/sh "$R/acl.sh" session
[ "$(/bin/sh "$R/identity.sh")" = "$(cat "$R/identity")" ]
cd "$T"
sha256sum -c before.rules
cru l | grep -E '#(ssupdate|ssnodeupdate|sslatencyjob|airport_node_dns)#' | sort | cmp -s - before.cron
[ "$(cat /proc/sys/kernel/random/boot_id)" = "$(cat "$R/boot")" ]
for svc in xray smartdns anytls-zig airdns;do [ "$(pidof "$svc" | wc -w)" = 1 ];done
. /koolshare/scripts/ss_listeners.sh
fss_named_listener tcp 23456 xray local4 >/dev/null
fss_named_listener udp 7913 smartdns >/dev/null
fss_named_listener udp 6053 airdns local4 >/dev/null
for port in $(jq -er '.endpoints[].listen|split(":")[-1]' /tmp/anytls_shunt.json);do
    fss_named_listener tcp "$port" anytls-zig local4 >/dev/null
done
for part in /jffs /data;do [ "$(df -k "$part"|awk 'END{print $4}')" -ge 2048 ];done
config=/koolshare/ss/xray.json
xapi-tool routing-list-rule --server 127.0.0.1:10085 |jq -e --slurpfile c "$config" '
.rules==($c[0].routing.rules|map({rule_tag:(.ruleTag//""),tag:.outboundTag}))' >/dev/null
jq -e '
    def firstmatch($d):
        first(.routing.rules[]|select(any(.domain[]?; .==("domain:"+$d) or .==("full:"+$d)))|.outboundTag);
    [.routing.rules[]|select(.ruleTag=="fss_cm_recording_body_domain" and .outboundTag=="direct")|.domain[]|split(":")[1]] as $domains |
    ($domains|length)==5 and all($domains[]; . as $name | $name!="graph.microsoft.com") and
    ([$domains[] as $name|firstmatch($name)]==["direct","direct","direct","direct","direct"]) and
    firstmatch("graph.microsoft.com")=="proxy11" and firstmatch("login.microsoftonline.com")=="proxy11" and
    firstmatch("google.com")=="proxy5" and firstmatch("registry-1.docker.io")=="proxy3" and
    (.routing.rules[-1].outboundTag=="proxy11") and
    ([.outbounds[] | select(.protocol=="socks") | .tag]|sort)==["proxy11","proxy3","proxy5"]
' "$config" >/dev/null
[ ! -e /var/run/fancyss-shunt-hot/pending ]
if [ "$1" = 1 ];then
    [ -s /var/run/fancyss-shunt-hot/applied ]
    [ -s /var/run/fancyss-shunt-hot/stamps ]
fi
echo core_routes_acl_verified
