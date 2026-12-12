#!/bin/sh
export PATH=/koolshare/bin:/usr/sbin:/usr/bin:/bin:/sbin
date -u
echo "version=$(dbus get ss_basic_version_local) state=$(dbus get ss_basic_status) enabled=$(dbus get ss_basic_enable) mode=$(dbus get ss_basic_mode)"
grep MemAvailable /proc/meminfo
df -k /jffs /data | tail -2
for name in xray smartdns anytls-zig fss-anytls-client airdns; do
    for p in $(pidof "$name"); do
        echo "$name pid=$p start=$(awk '{print $22}' /proc/$p/stat) rss_kib=$(awk '/VmRSS/{print $2}' /proc/$p/status) fd=$(ls /proc/$p/fd | wc -l)"
    done
done
netstat -nlptu | awk '$4~/:(6053|7913|23456|3333)$/ {print $1, $4, $NF}'
if [ -f /koolshare/ss/xray.json ]; then
    jq -c '[.routing.rules[] | [(.ruleTag//"-"|split("_")|.[0:2]|join("_")),.outboundTag,(.domain|length)]]' /koolshare/ss/xray.json
    jq -c '[.routing.rules[]|select(.domain)|select(any(.domain[]; .=="domain:graph.microsoft.com" or .=="full:graph.microsoft.com" or .=="domain:microsoft.com" or .=="domain:livefilestore.com"))|[.ruleTag,.outboundTag]]' /koolshare/ss/xray.json
fi
if [ -x /koolshare/scripts/f364-vowifi ]; then /koolshare/scripts/f364-vowifi status; fi
if [ "$(/bin/sh /jffs/f364/identity.sh)" = "$(cat /jffs/f364/identity)" ]; then echo identity_ok; else echo identity_mismatch; fi
cru l |awk '/#(ssupdate|ssnodeupdate|airport_node_dns|sslatencyjob)#/{print $1,$2,$3,$4,$5,$NF}'
for p in /tmp/fancyss_shunt/rules/*.domains; do wc -l "$p"; done
awk '/^domain:[[:alnum:]-]+$/{n++}END{print "tld="n+0}' /tmp/fancyss_shunt/rules/*.domains
/bin/sh /jffs/f364/guard.sh status
