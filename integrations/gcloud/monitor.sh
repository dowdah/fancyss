#!/bin/sh
# Run once per 10 minutes. All sample state stays in RAM.
set -eu
set -o pipefail
umask 077
export PATH=/koolshare/bin:/bin:/usr/bin:/usr/sbin:/sbin
here=${0%/*}
r=$here/router.sh
[ ! -e "$here/disabled" ] || exit 0
PREFER_IDS=""
EXCLUDE_IDS=""
SLOW_STREAK_NEED=3
UPGRADE_MIN_GAIN_PCT=35
UPGRADE_COOLDOWN=1800
SLO_MAX_BULK=4
SLO_MAX_GOOGLE=2
SLO_MAX_SCORE=20000
if [ -r "$here/policy.conf" ]; then
    # shellcheck disable=SC1090
    . "$here/policy.conf"
fi
d=${GC_STATE:-/tmp/fss-gcloud-quality}
mkdir -p "$d"
exec 7>"$d/lock"
flock -n 7 || exit 0
[ ! -x "$here/anytls_guard.sh" ] || /bin/sh "$here/anytls_guard.sh" check >/dev/null 2>&1 || :
clock(){ cut -d. -f1 /proc/uptime; }
now=$(clock)
action=${1:-observe}
case "$action" in auto|observe) ;; *) exit 2;; esac
persist=${GC_PERSIST_LOG:-/jffs/scripts/gcloud-shunt/events.log}
say(){
    echo "$now $*" >> "$d/history"
    tail -100 "$d/history" > "$d/last"
    mv "$d/last" "$d/history"
    case "$*" in
        switched*|switch_failed*|degraded_switch*|no_healthy_alternate*|unavailable*|failed*|anytls_*)
            pdir=${persist%/*}
            if [ -d "$pdir" ] && [ -w "$pdir" ]; then
                pmem=$(awk '/MemAvailable:/{print $2}' /proc/meminfo 2>/dev/null || echo 0)
                echo "$(date '+%Y-%m-%d %H:%M:%S') up=$now mem=${pmem}kB $*" >> "$persist"
                tail -100 "$persist" > "$persist.new" && mv "$persist.new" "$persist"
            fi
            ;;
    esac
}
save(){ printf '%s\n' "$2" >"$d/$1.new"; mv "$d/$1.new" "$d/$1"; }
get(){ if [ -s "$d/$1" ];then cat "$d/$1";else echo 0;fi; }
in_list(){
    case " $2 " in *" $1 "*) return 0;; *) return 1;; esac
}
score_value(){
    set -- $(get "score.$1")
    echo "${2:-0}"
}
sample(){
    local n="$1" rc=0 out="" score=0 status=ok streak=0
    /bin/sh "$here/candidate.sh" "$n" >"$d/check" 2>/dev/null || rc=$?
    mv "$d/check" "$d/test.$n"
    if [ "$rc" -eq 0 ] || [ "$rc" -eq 3 ]; then
        out=$(awk -v rc="$rc" -v max_b="$SLO_MAX_BULK" -v max_g="$SLO_MAX_GOOGLE" -v max_s="$SLO_MAX_SCORE" '
          $1=="iap1" && $2~/^[0-9]+$/ {i1=$3}
          $1=="iap2" && $2~/^[0-9]+$/ {i2=$3}
          $1=="mtls" && $2~/^[0-9]+$/ {m=$3}
          $1=="compute" && $2~/^[0-9]+$/ {c=$3}
          $1=="gdown" && $2~/^[0-9]+$/ {gd=$3}
          $1=="up" && $2~/^[0-9]+$/ {u=$3}
          END{
            if (i1<=0 || i2<=0 || m<=0 || c<=0 || gd<=0) { print "invalid 0"; exit }
            im = (i1>i2 ? i1 : i2)
            if (rc==3) {
              gs = int(1000*(3*gd + 2*im + m + c)) + 30000
              print "degraded_up", gs
            } else if (u<=0) {
              print "invalid 0"
            } else {
              s = int(1000*(3*gd + 3*u + 2*im + m + c))
              if (gd<=max_b && u<=max_b && im<=max_g && m<=max_g && c<=max_g && s<=max_s)
                print "pass", s
              else
                print "degraded", s
            }
          }' "$d/test.$n")
        set -- $out
        status=${1:-invalid}; score=${2:-0}
        if [ "$status" = invalid ] || [ "$score" -le 0 ]; then
            say "failed $n 2"
            return 2
        fi
        save "score.$n" "$now $score"
        save "fail_streak.$n" 0
        save "backoff.$n" 0
        if [ "$status" = pass ]; then
            say "pass $n $score"
            return 0
        fi
        if [ "$status" = degraded_up ]; then
            say "degraded $n $score up_failed"
        else
            say "degraded $n $score"
        fi
        return 3
    fi
    if [ "$rc" -eq 1 ]; then
        streak=$(($(get "fail_streak.$n") + 1))
        save "fail_streak.$n" "$streak"
        if [ "$streak" -ge 3 ]; then
            save "backoff.$n" "$((now + 21600))"
        elif [ "$streak" -eq 2 ]; then
            save "backoff.$n" "$((now + 7200))"
        fi
        save "score.$n" "0 0"
        say "failed $n 1"
        return 1
    fi
    # Resource or config skip: keep previous scores, failure streaks, and backoffs intact.
    say "failed $n 2"
    return 2
}
current=$(/bin/sh "$r" status) || { say unavailable; exit 1; }
case "$current" in ''|0*|*[!0-9]*) exit 2;; esac
# A RAM-only hold keeps the current boot on lightweight, read-only checks.
if [ -e "$d/hold" ]; then
    save active "$current"
    save last_check "$now"
    save failures 0
    save slow_streak 0
    port=$(jq -er --arg t "proxy$current" '.outbounds[] |
        select(.tag==$t and .protocol=="socks" and .settings.servers[0].address=="127.0.0.1") |
        .settings.servers[0].port | select(type=="number" and .>=1024 and .<=65535)' /koolshare/ss/xray.json) ||
        { say "held $current route-only"; exit 0; }
    info=$(curl-fancyss -q -4 -sI --max-time 5 --socks5-hostname "127.0.0.1:$port" \
        -w '%{http_code} %{time_total}' -o /dev/null https://tunnel.cloudproxy.app/) ||
        { say "held $current iap-unreachable"; exit 0; }
    say "held $current iap $info"
    exit 0
fi
ids=$(dbus get fss_node_order|tr , '\n'|awk '/^[1-9][0-9]*$/&&!seen[$0]++')
[ -n "$ids" ] || exit 1
last=$(get last_check)
if [ "$current" != "$(get active)" ] || [ $((now-last)) -gt 1500 ]; then
    save failures 0
    save slow_streak 0
fi
save active "$current"
save last_check "$now"

pool(){
    local mode=$1 n time value eff loaded
    loaded=$(jq -r '.outbounds[]|.tag|select(test("^proxy[0-9]+$"))|.[5:]' /koolshare/ss/xray.json)
    for n in $ids; do
        [ "$n" != "$current" ] || continue
        in_list "$n" "$EXCLUDE_IDS" && continue
        [ "$(get "until.$n")" -le "$now" ] || continue
        if [ "$mode" = upgrade ] && [ "$(get "backoff.$n")" -gt "$now" ]; then continue; fi
        set -- $(get "score.$n")
        time=$1; value=${2:-0}
        if [ "$value" -gt 0 ] && [ $((now-time)) -le 43200 ]; then
            eff=$value
        else
            eff=999999
        fi
        if echo "$loaded"|grep -Fxq "$n"; then eff=$((eff - 1500)); fi
        if in_list "$n" "$PREFER_IDS"; then eff=$((eff - 2000)); fi
        [ "$eff" -ge 1 ] || eff=1
        echo "$eff $n"
    done
}
rotate(){
    local index count n tried=0
    count=$(echo "$ids" | wc -l)
    index=$(get cursor)
    while [ "$tried" -lt "$count" ]; do
        index=$((index%count+1))
        n=$(echo "$ids"|sed -n "${index}p")
        tried=$((tried+1))
        [ "$n" != "$current" ] || continue
        in_list "$n" "$EXCLUDE_IDS" && continue
        [ "$(get "until.$n")" -le "$now" ] || continue
        [ "$(get "backoff.$n")" -le "$now" ] || continue
        save cursor "$index"
        sample "$n" || :
        return 0
    done
    save cursor "$index"
}
maybe_rotate(){
    local lscan
    lscan=$(get scanned)
    if [ "$lscan" = 0 ] || [ $((now-lscan)) -ge 1700 ]; then
        rotate
        save scanned "$now"
    fi
}

rc=0
sample "$current" || rc=$?
mode=""
if [ "$rc" -eq 0 ]; then
    save failures 0
    save slow_streak 0
    maybe_rotate
    exit 0
elif [ "$rc" -eq 2 ]; then
    # Preserve existing failure and slow streaks across temporary resource skips.
    exit 0
elif [ "$rc" -eq 3 ]; then
    save failures 0
    slow=$(($(get slow_streak)+1))
    save slow_streak "$slow"
    if [ "$slow" -lt "$SLOW_STREAK_NEED" ]; then
        maybe_rotate
        exit 0
    fi
    last=$(get switched)
    if [ "$last" -gt 0 ] && [ $((now-last)) -lt "$UPGRADE_COOLDOWN" ]; then
        maybe_rotate
        exit 0
    fi
    mode=upgrade
else
    failures=$(($(get failures)+1))
    save failures "$failures"
    [ "$failures" -ge 2 ] || exit 0
    last=$(get switched)
    [ "$last" = 0 ] || [ $((now-last)) -ge 600 ] || exit 0
    mode=failover
fi

cur_score=$(score_value "$current")
# Candidates must pass twice right now within strict SLO. A quarantined node must pass five times.
pool "$mode" | sort -k1,1n -k2,2n >"$d/ranked"
for n in $(awk '{print $2}' "$d/ranked"); do
    [ $(($(clock)-now)) -lt 300 ] || break
    token=$(/bin/sh "$r" stamp "$current" "$n") || continue
    need=2
    if [ "$(get "until.$n")" -gt 0 ]; then need=5; fi
    passed=1
    while [ "$need" -gt 0 ]; do
        crc=0
        sample "$n" || crc=$?
        if [ "$crc" -ne 0 ]; then
            passed=0
            break
        fi
        need=$((need-1))
    done
    if [ "$passed" -eq 0 ]; then
        save "until.$n" "$((now+1800))"
        say "skip $n"
        continue
    fi
    cand_score=$(score_value "$n")
    if [ "$mode" = upgrade ]; then
        if [ "$cur_score" -le 0 ] || [ "$cand_score" -le 0 ] || \
           [ $((cand_score * 100)) -gt $((cur_score * (100 - UPGRADE_MIN_GAIN_PCT))) ]; then
            say "skip_marginal $n $cand_score $cur_score"
            continue
        fi
    fi
    # Avoid a switch if the old path recovered while testing.
    rc=0; sample "$current" || rc=$?
    if [ "$mode" = failover ]; then
        if [ "$rc" -eq 0 ]; then save failures 0; save slow_streak 0; exit 0; fi
        if [ "$rc" -eq 2 ]; then exit 0; fi
    else
        if [ "$rc" -eq 0 ]; then save slow_streak 0; exit 0; fi
        if [ "$rc" -eq 2 ]; then exit 0; fi
        if [ "$rc" -eq 3 ]; then
            new_cur_score=$(score_value "$current")
            if [ "$new_cur_score" -le 0 ] || \
               [ $((cand_score * 100)) -gt $((new_cur_score * (100 - UPGRADE_MIN_GAIN_PCT))) ]; then
                say "skip_marginal $n $cand_score $new_cur_score"
                exit 0
            fi
        fi
    fi
    if [ "$action" != auto ]; then
        say "recommend $mode $current $n"
        exit 0
    fi
    if /bin/sh "$r" switch "$current" "$n" "$token" 7>&- >"$d/result" 2>&1; then
        save switched "$(clock)"
        if [ "$mode" = failover ]; then
            save "until.$current" "$(($(clock)+1800))"
        else
            save "until.$current" "$(($(clock)+600))"
        fi
        save "until.$n" 0
        save active "$n"
        save failures 0
        save slow_streak 0
        if [ "$mode" = upgrade ]; then
            say "degraded_switch $current $n"
        else
            say "switched $current $n $mode"
        fi
    else
        say "switch_failed $current $n $mode"
        exit 1
    fi
    exit 0
done
say "no_healthy_alternate $current $mode"
