#!/bin/sh
# Router-side candidate. All listeners, transport configs and API calls are private.
set -eu
umask 077
export PATH=/bin:/usr/bin:/usr/sbin:/sbin:/koolshare/bin
B=/tmp/f366/shadowsocks
T=/tmp/f366/isolated
[ "$(awk '/MemAvailable:/{print $2}' /proc/meminfo)" -gt 82000 ]
! netstat -nlpt |grep -Eq ':39(085|056|061|103|105|111) '
mkdir "$T"
cd "$T"
pids=''
trap 'for pid in $pids;do kill "$pid" 2>/dev/null || :; done; wait || :; rm -f *.json; echo cleaned' EXIT
cp "$B/bin/anytls-zig" ./iso-zig
cp "$B/bin/xray" ./iso-core
cp "$B/bin/smartdns" ./iso-dns
jq -s '{endpoints:[to_entries[]|.value.listen=("127.0.0.1:"+([39103,39105,39111][.key]|tostring))|.value]}' ../artifact/nodes/3_anytls_endpoint.json ../artifact/nodes/5_anytls_endpoint.json ../artifact/nodes/11_anytls_endpoint.json >zig.json
jq -e '
.inbounds=[.inbounds[]|select(.tag=="socks-in" or .tag=="api-in")|.listen="127.0.0.1"|.port=(if .tag=="socks-in" then 39056 else 39085 end)] |
.outbounds=[.outbounds[]|select(.protocol=="socks" or .tag=="api")|if .protocol=="socks" then .settings.servers[0].port=(39100+(.tag[5:]|tonumber)) else . end] |
.routing.rules=[.routing.rules[]|select(.inboundTag!=null)] |
select((.inbounds|length)==2 and (.routing.rules|length)==2)' /koolshare/ss/xray.json >old.json
jq '(.routing.rules[]|select(.ruleTag=="fss_socks_in").outboundTag)="proxy5"' old.json >next.json
jq '{outbounds:[.outbounds[]|select(.tag=="proxy3")|.tag="isolated_extra"]}' old.json >extra.json
./iso-zig -c zig.json >zig.log 2>&1 &
pids=$!
./iso-core run -c old.json >core.log 2>&1 &
p=$!
pids="$pids $p"
sleep 3
for port in 39056 39085 39103 39105 39111; do netstat -nlpt | grep "127.0.0.1:$port " |grep -q 'iso-' || exit 8; done
XRAY_API_SERVER=127.0.0.1:39085
XAPI_TOOL_BIN=$B/bin/xapi-tool
XRAY_BIN=$T/iso-core
HOT_WORK=$T
HOT_STATE_DIR=$T
run(){ "$@"; }
sed -n '/^hot_check_live_rules() {/,/^}/p; /^hot_replace_rules() {/,/^}/p; /^hot_rollback() {/,/^}/p; /^hot_list_outbounds() {/,/^}/p; /^hot_remove_added() {/,/^}/p' "$B/scripts/ss_shunt_hot_reload.sh" >ops
. ./ops
hot_core_id(){ awk '{print $1 ":" $22}' "/proc/$p/stat"; }
hot_restore_fields(){ :; }
hot_stop_helpers(){ :; }
apply_progress(){ :; }
hot_core_id >core
hot_check_live_rules old.json
./iso-core api ado --server="$XRAY_API_SERVER" extra.json >added.log 2>&1
echo isolated_extra >added
hot_list_outbounds current
grep -qx isolated_extra current
hot_replace_rules next.json
hot_replace_rules next.json
echo replaced_twice
touch routing
hot_rollback
hot_check_live_rules old.json
echo added_removed_rollback_ok
if XRAY_API_SERVER=127.0.0.1:39089 hot_check_live_rules old.json 2>/dev/null;then exit 1; fi
echo unreachable_api_rejected
{
    echo 'bind-tcp 127.0.0.1:39061'
    echo "log-file $T/private.log"
    echo 'cache-persist no'
    echo 'cache-size 128'
    echo 'proxy-server socks5://127.0.0.1:39056 -name fancy_proxy'
    echo 'speed-check-mode none'
    echo 'domain-rules /baidu.com/ -n chn'
    echo 'domain-rules /google.com/ -n gfw'
    awk '/^server(-tcp)? / && /-group (chn|gfw)( |$)/' /tmp/smartdns_fancyss.conf
} >resolver.conf
./iso-dns -f -p "$T/resolver.pid" -c "$T/resolver.conf" >resolver.log 2>&1 &
pids="$pids $!"
sleep 2
netstat -nlpt|grep '127.0.0.1:39061 '|grep -q iso-dns
echo ready
i=0
while [ "$i" -lt 180 ] && [ ! -e finish ]; do sleep 1; i=$((i+1)); done
