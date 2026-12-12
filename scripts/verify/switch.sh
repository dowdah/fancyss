#!/bin/sh
# Isolated Xray instance, two already-loaded SOCKS endpoints, no production API calls.
set -eu
umask 077
export PATH=/koolshare/bin:/bin:/sbin:/usr/bin:/usr/sbin
test "$(awk '/MemAvailable:/{print $2}' /proc/meminfo)" -gt 82000
if netstat -nlpt | grep -qE ':39(085|056) '; then exit 2; fi
T=/tmp/f364/switch.$$
mkdir -m 700 "$T"
cd "$T"
trap 'if [ -n "${p:-}" ]; then kill "$p" 2>/dev/null || :; wait "$p" || :; fi; cd /; rm -rf "$T"' EXIT
cp /koolshare/bin/xray ./check-core
jq -e '
  .inbounds=[.inbounds[] | select(.tag=="socks-in" or .tag=="api-in") |
      .listen="127.0.0.1" | .port=(if .tag=="socks-in" then 39056 else 39085 end)] |
  .outbounds=[.outbounds[]|select(.protocol=="socks" or .tag=="api")] |
  .routing.rules=[.routing.rules[]|select(.inboundTag!=null)] |
  select((.inbounds|length)==2 and (.outbounds|length)>=3 and (.routing.rules|length)==2)
' /koolshare/ss/xray.json >old.json
jq -e '(.routing.rules[]|select(.ruleTag=="fss_socks_in").outboundTag) as $current |
  ([.outbounds[]|select(.protocol=="socks" and .tag!=$current)][0].tag) as $next |
  select($next!=null) | (.routing.rules[]|select(.ruleTag=="fss_socks_in").outboundTag)=$next' old.json >next.json
./check-core run -c old.json >core.log 2>&1 &
p=$!
sleep 3
netstat -nlpt |awk -v p="$p/" '$4=="127.0.0.1:39085" && index($NF,p)==1{ok=1}END{exit !ok}'
XRAY_API_SERVER=127.0.0.1:39085
XAPI_TOOL_BIN=/koolshare/bin/xapi-tool
XRAY_BIN=$T/check-core
HOT_WORK=$T
HOT_STATE_DIR=$T
run(){ "$@"; }
sed -n '/^hot_check_live_rules() {/,/^}/p; /^hot_replace_rules() {/,/^}/p; /^hot_rollback() {/,/^}/p' /koolshare/scripts/ss_shunt_hot_reload.sh >ops
. ./ops
# API replace succeeds; simulate a subsequent publication failure before touching dbus.
hot_core_id() { awk '{print $1 ":" $22}' "/proc/$p/stat"; }
hot_remove_added() { [ ! -s added ]; }
hot_stop_helpers() { [ ! -s helpers ]; }
hot_restore_fields() { :; }
apply_progress() { :; }
hot_core_id >core
hot_check_live_rules old.json
echo original_checked
sleep 10
hot_replace_rules next.json
echo switch_checked
sleep 10
touch routing
hot_rollback
hot_check_live_rules old.json
echo failed_publish_rollback_checked
sleep 10
