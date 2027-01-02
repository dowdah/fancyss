#!/bin/sh
# Keep the shared anytls-zig shunt sidecar alive and recycle it before OOM pressure.
set -eu
set -o pipefail
umask 077
export PATH=${SG_PATH:-/koolshare/bin:/bin:/usr/bin:/usr/sbin:/sbin}
case "$0" in */*) here=${0%/*} ;; *) here=. ;; esac
state=${SG_STATE:-/tmp/fss-shunt-guard}
legacy_state=${SG_LEGACY_STATE:-/tmp/fss-gcloud-quality}
persist=${SG_PERSIST_LOG:-$here/events.log}
lock_file=${SG_LOCK:-/var/lock/fancyss.lock}
conf=${SG_ANYTLS_CONF:-/tmp/anytls_shunt.json}
pid_file=${SG_ANYTLS_PID:-/var/run/anytls_shunt.pid}
md5_file=${SG_ANYTLS_MD5:-/tmp/anytls_shunt.md5}
pending=${SG_PENDING_FILE:-/var/run/fancyss-shunt-hot/pending}
webtest_lock=${SG_WEBTEST_LOCK:-/tmp/webtest.lock}
webtest_pid_file=${SG_WEBTEST_PID:-/tmp/webtest.pid}
proc_root=${SG_PROC_ROOT:-/proc}
soft_rss_kb=${SG_SOFT_RSS_KB:-40960}
soft_mem_kb=${SG_SOFT_MEM_KB:-61440}
soft_min_rss_kb=${SG_SOFT_MIN_RSS_KB:-32768}
hard_rss_kb=${SG_HARD_RSS_KB:-73728}
hard_mem_kb=${SG_HARD_MEM_KB:-45056}
hard_min_rss_kb=${SG_HARD_MIN_RSS_KB:-40960}
quiet_hours=${SG_QUIET_HOURS:-${SG_QUIET_HOUR:-03,04}}
cooldown=${SG_RECYCLE_COOLDOWN:-1800}

in_quiet_hour(){
    case ",$quiet_hours," in
        *",$1,"*) return 0 ;;
        *) return 1 ;;
    esac
}
webtest_active(){
    local wpid=""
    [ -e "$webtest_lock" ] || return 1
    if [ -s "$webtest_pid_file" ]; then
        wpid=$(cat "$webtest_pid_file" 2>/dev/null || true)
        case "$wpid" in
            ''|*[!0-9]*) return 0 ;;
            *)
                if ! kill -0 "$wpid" 2>/dev/null; then
                    return 1
                fi
                ;;
        esac
    fi
    return 0
}

clock(){ cut -d. -f1 "$proc_root/uptime"; }
mem_avail(){ awk '/MemAvailable:/{print $2}' "$proc_root/meminfo" 2>/dev/null || echo 0; }
read_stat(){
    awk -v k="$2:" '$1==k{print $2; found=1} END{if(!found) print 0}' "$proc_root/$1/status" 2>/dev/null || echo 0
}
cmdline_matches(){
    local p=$1 cmd
    [ -r "$proc_root/$p/cmdline" ] || return 1
    cmd=$(tr '\0' ' ' < "$proc_root/$p/cmdline" 2>/dev/null) || return 1
    case "$cmd" in
        *anytls-zig*"$conf"*) return 0 ;;
        *) return 1 ;;
    esac
}
find_pid(){
    local p=""
    if [ -s "$pid_file" ]; then
        p=$(cat "$pid_file" 2>/dev/null || true)
        case "$p" in
            ''|*[!0-9]*) p="" ;;
            *)
                if kill -0 "$p" 2>/dev/null && cmdline_matches "$p"; then
                    echo "$p"
                    return 0
                fi
                ;;
        esac
    fi
    for p in $(pidof anytls-zig 2>/dev/null || true); do
        if kill -0 "$p" 2>/dev/null && cmdline_matches "$p"; then
            echo "$p"
            return 0
        fi
    done
    return 0
}
ports_ready(){
    local list listen ok i
    list=$(jq -r '.endpoints[]?.listen // empty' "$conf" 2>/dev/null || true)
    [ -n "$list" ] || return 0
    i=0
    while [ "$i" -lt 20 ]; do
        ok=1
        for listen in $list; do
            if ! netstat -ntlp 2>/dev/null | awk -v a="$listen" '$4==a{found=1} END{exit !found}'; then
                ok=0
                break
            fi
        done
        [ "$ok" -eq 1 ] && return 0
        usleep 100000 2>/dev/null || sleep 1
        i=$((i+1))
    done
    return 1
}
stop_old(){
    local p=$1 i=0
    kill -TERM "$p" 2>/dev/null || true
    while kill -0 "$p" 2>/dev/null && [ "$i" -lt 20 ]; do
        usleep 100000 2>/dev/null || sleep 1
        i=$((i+1))
    done
    if kill -0 "$p" 2>/dev/null; then
        kill -KILL "$p" 2>/dev/null || true
        usleep 200000 2>/dev/null || sleep 1
    fi
    rm -f "$pid_file" "$md5_file"
}
start_sidecar(){
    if [ -n "${SG_SIDECAR_CMD:-}" ]; then
        eval "$SG_SIDECAR_CMD"
    else
        ( set +eu; . /koolshare/scripts/ss_node_shunt.sh >/dev/null 2>&1 && fss_shunt_start_anytls_sidecar >/dev/null 2>&1 ) 5>&- 6>&-
    fi
}
log_event(){
    local now mem pdir
    now=$(clock)
    mem=$(mem_avail)
    mkdir -p "$state"
    echo "$now $*" >> "$state/history"
    tail -100 "$state/history" > "$state/history.new.$$" && mv "$state/history.new.$$" "$state/history"
    pdir=${persist%/*}
    if [ -d "$pdir" ] && [ -w "$pdir" ]; then
        echo "$(date '+%Y-%m-%d %H:%M:%S') up=$now mem=${mem}kB $*" >> "$persist"
        tail -200 "$persist" > "$persist.new.$$" && mv "$persist.new.$$" "$persist"
    fi
    logger -t shunt-guard "$*" >/dev/null 2>&1 || :
}
save(){
    printf '%s\n' "$2" > "$state/$1.new"
    mv "$state/$1.new" "$state/$1"
}
get(){
    if [ -s "$state/$1" ]; then cat "$state/$1"; else echo 0; fi
}

action=${1:-check}
case "$action" in
    status)
        pid=$(find_pid)
        mem=$(mem_avail)
        if [ -n "$pid" ]; then
            rss=$(read_stat "$pid" VmRSS)
            thr=$(read_stat "$pid" Threads)
            echo "state=alive pid=$pid rss_kb=$rss mem_kb=$mem threads=$thr"
        else
            echo "state=dead pid=0 rss_kb=0 mem_kb=$mem threads=0"
        fi
        exit 0
        ;;
    check) ;;
    *) exit 2 ;;
esac

[ ! -e "$here/disabled" ] || exit 0
[ "$(dbus get ss_basic_enable):$(dbus get ss_basic_mode)" = "1:7" ] || exit 0
[ ! -e "$pending" ] && [ -s "$conf" ] || exit 0

mkdir -p "$state"
exec 6>"$state/anytls-guard.lock"
flock -n 6 || exit 0

pid=$(find_pid)
now=$(clock)

if [ -z "$pid" ]; then
    # A dead sidecar takes down all AnyTLS outbounds; respawn even during hold.
    exec 5>"$lock_file"
    flock -n 5 || exit 0
    [ "$(dbus get ss_basic_enable):$(dbus get ss_basic_mode)" = "1:7" ] || exit 0
    [ ! -e "$pending" ] && [ -s "$conf" ] || exit 0
    pid=$(find_pid)
    [ -z "$pid" ] || exit 0
    rm -f "$pid_file" "$md5_file"
    start_sidecar || { log_event "anytls_respawn_failed"; exit 1; }
    new_pid=$(find_pid)
    if [ -n "$new_pid" ] && ports_ready; then
        log_event "anytls_respawned pid=$new_pid"
        exit 0
    fi
    log_event "anytls_respawn_unready pid=${new_pid:-0}"
    exit 1
fi

# Never proactively recycle while a transfer hold or webtest is active.
[ ! -e "$state/hold" ] && [ ! -e "$legacy_state/hold" ] && ! webtest_active || exit 0
last=$(get anytls_recycled)
if [ "$last" -gt 0 ] && [ $((now - last)) -lt "$cooldown" ]; then
    exit 0
fi

rss_kb=$(read_stat "$pid" VmRSS)
mem_kb=$(mem_avail)
hh=$(date +%H)
reason=""
if [ "$rss_kb" -ge "$hard_rss_kb" ]; then
    reason=hard_rss
elif [ "$mem_kb" -lt "$hard_mem_kb" ] && [ "$rss_kb" -ge "$hard_min_rss_kb" ]; then
    reason=hard_mem
elif in_quiet_hour "$hh" && [ "$rss_kb" -ge "$soft_rss_kb" ]; then
    reason=quiet_rss
elif in_quiet_hour "$hh" && [ "$mem_kb" -lt "$soft_mem_kb" ] && [ "$rss_kb" -ge "$soft_min_rss_kb" ]; then
    reason=quiet_mem
else
    exit 0
fi

exec 5>"$lock_file"
flock -n 5 || exit 0
[ ! -e "$pending" ] && [ ! -e "$state/hold" ] && [ ! -e "$legacy_state/hold" ] && ! webtest_active || exit 0
xray_before=$(pidof xray 2>/dev/null || true)
stop_old "$pid"
start_sidecar || { log_event "anytls_recycle_failed reason=$reason old_rss=${rss_kb}kB"; exit 1; }
new_pid=$(find_pid)
ready=0
if [ -n "$new_pid" ] && ports_ready; then ready=1; fi
new_rss=0
if [ -n "$new_pid" ]; then new_rss=$(read_stat "$new_pid" VmRSS); fi
xray_after=$(pidof xray 2>/dev/null || true)
xray_same=0
if [ "$xray_before" = "$xray_after" ]; then xray_same=1; fi
save anytls_recycled "$now"
if [ "$ready" -eq 1 ]; then
    log_event "anytls_recycled reason=$reason old_rss=${rss_kb}kB new_rss=${new_rss}kB mem=${mem_kb}kB xray_same=$xray_same"
    exit 0
fi
log_event "anytls_recycle_unready reason=$reason old_rss=${rss_kb}kB new_pid=${new_pid:-0} xray_same=$xray_same"
exit 1
