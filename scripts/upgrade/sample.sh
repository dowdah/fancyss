#!/bin/sh
umask 077
cd /tmp/f366 || exit 1
end=$(($(cut -d. -f1 /proc/uptime)+10800))
while [ "$(cut -d. -f1 /proc/uptime)" -lt "$end" ] && [ ! -e end ]; do
    printf '%s %s %s' "$(date +%s)" "$(awk '/MemAvailable:/{print $2}' /proc/meminfo)" "$(cut -d' ' -f1 /proc/loadavg)"
    for n in xray smartdns anytls-zig airdns; do
        for p in $(pidof "$n"); do
            printf ' %s:%s:%s:%s:%s:%s' "$n" "$p" "$(awk '{print $22}' /proc/$p/stat)" "$(awk '/VmRSS:|VmHWM:|Threads:/{printf "%s:",$2}' /proc/$p/status | sed 's/:$//')" "$(ls /proc/$p/fd | wc -l)" "$(netstat -natp 2>/dev/null|awk -v p="$p/" 'index($NF,p)==1&&$6=="ESTABLISHED"{s++}END{print s+0}')"
        done
    done
    echo
    sleep 10
done
