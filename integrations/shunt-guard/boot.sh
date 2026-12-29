#!/bin/sh
# services-start may run before crond. Do not block the firmware startup.
set -eu
umask 077
export PATH=${SG_PATH:-/usr/sbin:/usr/bin:/bin:/sbin:/koolshare/bin}
home=${SG_HOME:-/jffs/scripts/shunt-guard}
state=${SG_STATE:-/tmp/fss-shunt-guard}
cron_dir=${SG_CRONTAB_DIR:-/var/spool/cron/crontabs}
name=fss_shunt_guard
schedule_conf=${SG_BOOT_POLICY:-$home/policy.json}
mins=${SG_CRON_MINUTES:-}
if [ -z "$mins" ] && command -v jq >/dev/null 2>&1 && [ -r "$schedule_conf" ]; then
    mins=$(jq -r '.schedule.cron_minutes // empty' "$schedule_conf" 2>/dev/null || true)
fi
[ -n "$mins" ] || mins=1,6,11,16,21,26,31,36,41,46,51,56
case "$mins" in *[!0-9,]*|'') mins=1,6,11,16,21,26,31,36,41,46,51,56 ;; esac
job="$mins * * * * /bin/sh $home/monitor.sh auto >/dev/null 2>&1"
mkdir -p "$state"

# Require the complete command and exactly one tag. Never replace other jobs.
check() {
    list=$(cru l) || return 1
    printf '%s\n' "$list" | awk -v tag="#$name#" -v expected="$job" '
        $NF == tag { count++; if ($0 == expected " " tag) good++ }
        END { exit !(count == 1 && good == 1) }'
}
ensure() {
    [ ! -e "${SG_DISABLED:-$home/disabled}" ] || return 0
    pidof crond >/dev/null && [ -d "$cron_dir" ] || return 1
    exec 8>"$state/register.lock"
    flock -n 8 || return 1
    check && return 0
    list=$(cru l) || return 1
    if printf '%s\n' "$list" | grep -q " #$name#\$"; then
        cru d "$name" >/dev/null || return 1
    fi
    cru a "$name" "$job" >/dev/null || return 1
    check || return 1
    logger -t shunt-guard "verified $name registration" || :
}
case "${1:-start}" in
    ensure) ensure ;;
    start)
        nohup /bin/sh "$home/boot.sh" watch </dev/null >/dev/null 2>&1 &
        ;;
    watch)
        exec 9>"$state/watch.lock"
        flock -n 9 || exit 0
        echo "$$" > "$state/watch.pid"
        delay=5
        while [ -f "$home/boot.sh" ] && [ -f "$home/monitor.sh" ]; do
            if (ensure); then
                [ ! -x "$home/anytls_guard.sh" ] || /bin/sh "$home/anytls_guard.sh" check 8>&- 9>&- >/dev/null 2>&1 || :
                delay=5
                # Recheck during late startup, then guard against cron rebuilds.
                up=$(cut -d. -f1 /proc/uptime 2>/dev/null || echo 600)
                if [ "$up" -lt 300 ]; then sleep 20; else sleep 120; fi
            else
                if [ "$delay" = 5 ]; then logger -t shunt-guard "cron not ready, retrying" || :; fi
                sleep "$delay"
                if [ "$delay" -lt 60 ]; then delay=$((delay + 5)); fi
            fi
        done
        ;;
    *) exit 2 ;;
esac
