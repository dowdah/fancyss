#!/bin/sh
# services-start may run before crond. Do not block the firmware startup.
set -eu
umask 077
export PATH=/usr/sbin:/usr/bin:/bin:/sbin:/koolshare/bin
here=/jffs/scripts/gcloud-shunt
state=/tmp/fss-gcloud-quality
name=fss_gcloud_quality
job="1,11,21,31,41,51 * * * * /bin/sh $here/monitor.sh auto >/dev/null 2>&1"
mkdir -p "$state"

# Require the complete command and exactly one tag. Never replace other jobs.
check(){
    list=$(cru l) || return 1
    printf '%s\n' "$list" | awk -v tag="#$name#" -v expected="$job" '
        $NF==tag {count++; if ($0==expected " " tag) good++}
        END {exit !(count==1 && good==1)}'
}
ensure(){
    [ ! -e "$here/disabled" ] || return 0
    pidof crond >/dev/null && [ -d /var/spool/cron/crontabs ] || return 1
    exec 8>"$state/register.lock"
    flock -n 8 || return 1
    check && return 0
    list=$(cru l) || return 1
    if printf '%s\n' "$list" | grep -q " #$name#\$"; then
        cru d "$name" >/dev/null || return 1
    fi
    cru a "$name" "$job" >/dev/null || return 1
    check || return 1
    logger -t gcloud-shunt "verified $name registration" || :
}
case "${1:-start}" in
    ensure) ensure ;;
    start)
        nohup /bin/sh "$here/boot.sh" watch </dev/null >/dev/null 2>&1 &
        ;;
    watch)
        exec 9>"$state/watch.lock"
        flock -n 9 || exit 0
        echo "$$" >"$state/watch.pid"
        delay=5
        while [ -f "$here/boot.sh" ] && [ -f "$here/monitor.sh" ]; do
            if (ensure); then
                [ ! -x "$here/anytls_guard.sh" ] || /bin/sh "$here/anytls_guard.sh" check >/dev/null 2>&1 || :
                delay=5
                # Recheck during late startup, then guard against cron rebuilds.
                up=$(cut -d. -f1 /proc/uptime)
                if [ "$up" -lt 300 ]; then sleep 20; else sleep 120; fi
            else
                if [ "$delay" = 5 ]; then logger -t gcloud-shunt "cron not ready, retrying" || :; fi
                sleep "$delay"
                if [ "$delay" -lt 60 ]; then delay=$((delay+5)); fi
            fi
        done
        ;;
    *) exit 2 ;;
esac
