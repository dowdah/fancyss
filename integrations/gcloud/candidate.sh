#!/bin/sh
# Test a single effective node. No shell fragments from node metadata are executed.
# Exit codes: 0 = pass, 1 = Google leg failed, 2 = resource/config skip, 3 = soft degraded (aux up failed).
set -eu
set -o pipefail
umask 077
export PATH=/koolshare/bin:/bin:/usr/bin:/usr/sbin:/sbin
here=${0%/*}
id=$1
case "$id" in ''|0*|*[!0-9]*) exit 2;; esac
mem(){ awk '/MemAvailable:/{print $2}' /proc/meminfo; }
[ "$(mem)" -ge 24576 ] || exit 2
[ ! -e /tmp/webtest.lock ] && [ ! -e /var/run/fancyss-shunt-hot/pending ] || exit 2
d=/tmp/gc-probe.$$
mkdir "$d" || exit 2
pid=''
clean(){
    if [ -n "$pid" ]; then
        kill "$pid" 2>/dev/null || :
        wait "$pid" 2>/dev/null || :
    fi
    rm -rf "$d"
}
trap clean EXIT
trap 'exit 2' INT TERM HUP
node-tool runtime-artifact --profile shunt --effective --ids "$id" --output-dir "$d/a" >"$d/build" 2>&1 || exit 2
base=$d/a/nodes/${id}
tag=proxy$id
out=${base}_outbounds.json
cfg=/koolshare/ss/xray.json
sidecar=/tmp/anytls_shunt.json
port=39671
kind=$(jq -er --arg t "$tag" 'select(.tag==$t and .proxySettings==null) | .protocol' "$out") || exit 2
if [ -s "${base}_anytls_endpoint.json" ] && [ "$kind" = socks ]; then
    ep=${base}_anytls_endpoint.json
    live=$(jq -r --arg t "$tag" '.outbounds[]|select(.tag==$t and .protocol=="socks" and .settings.servers[0].address=="127.0.0.1")|.settings.servers[0].port' "$cfg")
    if [ -n "$live" ]; then
        jq -e --arg l "127.0.0.1:$live" --slurpfile fresh "$ep" \
            'any(.endpoints[]; .listen==$l and (del(.listen)==($fresh[0]|del(.listen))))' "$sidecar" >/dev/null || exit 2
        port=$live
    else
        # Spawning a temporary anytls-zig helper requires a stricter memory cushion.
        [ "$(mem)" -ge 49152 ] || exit 2
        jq -e --arg l "127.0.0.1:$port" '{endpoints:[.listen=$l]}' "$ep" >"$d/run.json" || exit 2
        cp -L /koolshare/bin/anytls-zig "$d/gc-anytls" || exit 2
        "$d/gc-anytls" -c "$d/run.json" </dev/null >/dev/null 2>&1 &
        pid=$!
    fi
else
    # Only AnyTLS endpoints are probed on this 512 MB router; never spawn a second Xray core.
    exit 2
fi
if [ -n "$pid" ]; then
    i=0
    until netstat -ntlp 2>/dev/null | awk -v p="$pid/" -v a="127.0.0.1:$port" '$4==a && index($7,p)==1{ok=1} END{exit !ok}'; do
        kill -0 "$pid" 2>/dev/null || exit 2
        i=$((i+1)); [ "$i" -lt 12 ] || exit 2
        usleep 200000
    done
    awk '/VmRSS:/{print "rss_kib",$2}' "/proc/$pid/status"
    echo "available_kib $(mem)"
    [ "$(mem)" -ge 40960 ] || exit 2
else
    echo "available_kib $(mem)"
    [ "$(mem)" -ge 24576 ] || exit 2
fi
qrc=0
/bin/sh "$here/quality.sh" "$port" || qrc=$?
if [ -n "$pid" ]; then
    awk '/VmRSS:/{print "rss_kib",$2}' "/proc/$pid/status"
fi
exit "$qrc"
