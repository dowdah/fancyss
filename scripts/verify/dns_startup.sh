#!/bin/sh
# Compare a cold dependent DNS client with a client started after SOCKS readiness.
# Use only loopback listeners, private caches and no system ipset writes.
set -eu
export PATH=/koolshare/bin:/usr/bin:/bin:/usr/sbin:/sbin
umask 077
if netstat -nlpt |grep -qE ':3906[123] '; then exit 2;fi
test "$(awk '/MemAvailable:/{print $2}' /proc/meminfo)" -gt 97000
t=/tmp/f364/sequence.$$
mkdir "$t"
cd "$t"
children=''
trap 'for p in $children; do kill "$p" 2>/dev/null || :; done; wait || :; cd /; rm -rf "$t"' EXIT
cp /koolshare/bin/xray ./seq-core
cp /koolshare/bin/smartdns ./seq-resolver
jq -e '
.inbounds=[.inbounds[]|select(.tag=="socks-in")|.listen="127.0.0.1"|.port=39063] |
.outbounds=[.outbounds[]|select(.protocol=="socks")] |
.routing.rules=[.routing.rules[]|select(.ruleTag=="fss_socks_in")] |
del(.api,.stats,.policy) | select((.inbounds|length)==1 and (.routing.rules|length)==1)' /koolshare/ss/xray.json >core.json
launch(){
    port="$1"
    {
        echo "bind-tcp 127.0.0.1:$port"
        echo "log-file $t/$port.log"
        echo "log-level warn"
        echo "cache-persist no"
        echo "proxy-server socks5://127.0.0.1:39063 -name fancy_proxy"
        echo 'speed-check-mode none'
        echo 'domain-rules /baidu.com/ -c none -n chn'
        echo 'domain-rules /google.com/ -c none -n gfw'
        awk '/^server(-tcp)? / && /-group (chn|gfw)( |$)/' /tmp/smartdns_fancyss.conf
    } > "$port.conf"
    grep -q 'server-tcp ' "$port.conf"
    ./seq-resolver -f -p "$t/$port.pid" -c "$t/$port.conf" >"$port.out" 2>&1 &
    children="$children $!"
}
launch 39061
sleep 2
netstat -nlpt |grep -q '127.0.0.1:39061 '
echo "early_dns=$(date +%s)"
sleep 7
./seq-core run -c core.json >core.log 2>&1 &
children="$children $!"
sleep 3
netstat -nlpt |grep -q '127.0.0.1:39063 '
echo "socks_ready=$(date +%s)"
launch 39062
sleep 2
netstat -nlpt |grep -q '127.0.0.1:39062 '
echo "late_dns=$(date +%s)"
sleep 40
