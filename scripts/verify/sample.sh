#!/bin/sh
umask 077
end=$(($(cut -d. -f1 /proc/uptime)+3600))
while [ "$(cut -d. -f1 /proc/uptime)" -lt "$end" ] && [ ! -e /tmp/f364/end ]; do
    printf '%s %s' "$(date +%s)" "$(awk '/MemAvailable:/{print $2}' /proc/meminfo)"
    for n in xray smartdns anytls-zig airdns; do
        for p in $(pidof "$n"); do
            printf ' %s:%s:%s:%s' "$n" "$p" "$(awk '/VmRSS/{print $2}' /proc/$p/status)" "$(ls /proc/$p/fd|wc -l)"
        done
    done
    echo
    sleep 10
done
