#!/bin/sh
# Shared helpers for shunt-guard. POSIX sh + jq + awk only.
# Every path is overridable so tests never touch router paths.

: "${here:=.}"
SG_STATE=${SG_STATE:-/tmp/fss-shunt-guard}
SG_LEGACY_STATE=${SG_LEGACY_STATE:-/tmp/fss-gcloud-quality}
SG_POLICY=${SG_POLICY:-$here/policy.json}
SG_XRAY=${SG_XRAY:-/koolshare/ss/xray.json}
SG_SIDECAR=${SG_SIDECAR:-/tmp/anytls_shunt.json}
SG_XAPI_SERVER=${SG_XAPI_SERVER:-127.0.0.1:10085}
SG_UPTIME=${SG_UPTIME:-/proc/uptime}
SG_MEMINFO=${SG_MEMINFO:-/proc/meminfo}
SG_LOCK=${SG_LOCK:-/var/lock/fancyss.lock}
SG_HOT_STATE=${SG_HOT_STATE:-/var/run/fancyss-shunt-hot}
SG_WEBTEST_LOCK=${SG_WEBTEST_LOCK:-/tmp/webtest.lock}
SG_PENDING_FILE=${SG_PENDING_FILE:-$SG_HOT_STATE/pending}
SG_SS_CONFIG=${SG_SS_CONFIG:-/koolshare/scripts/ss_config.sh}
SG_NODE_TOOL=${SG_NODE_TOOL:-node-tool}
SG_PROBE_PORT=${SG_PROBE_PORT:-39672}
SG_ANYTLS_BIN=${SG_ANYTLS_BIN:-/koolshare/bin/anytls-zig}
SG_PROBE_RUNNER=${SG_PROBE_RUNNER:-$here/probe_runner.sh}
SG_PERSIST_LOG=${SG_PERSIST_LOG:-/jffs/scripts/shunt-guard/events.log}
SG_PATH=${SG_PATH:-/koolshare/bin:/bin:/usr/bin:/usr/sbin:/sbin}

PATH=$SG_PATH
export PATH
umask 077

sg_clock() {
    cut -d. -f1 "$SG_UPTIME" 2>/dev/null || echo 0
}

sg_mem_avail() {
    awk '/MemAvailable:/{print $2; found=1} END{if (!found) print 0}' "$SG_MEMINFO" 2>/dev/null || echo 0
}

sg_hour() {
    if [ -n "${SG_HOUR:-}" ]; then echo "$SG_HOUR"; else date +%H; fi
}

sg_minute() {
    if [ -n "${SG_MINUTE:-}" ]; then echo "$SG_MINUTE"; else date +%M; fi
}

sg_wall() {
    if [ -n "${SG_WALL:-}" ]; then echo "$SG_WALL"; else date +%s; fi
}

sg_safe_key() {
    printf '%s' "$1" | tr -c 'A-Za-z0-9._-' '_'
}

sg_policy() {
    jq -r "$1" "$SG_POLICY"
}

sg_uint() {
    case "${1:-}" in ''|*[!0-9]*) return 1 ;; esac
    return 0
}

sg_get() {
    if [ -s "$1" ]; then cat "$1"; else echo "${2-0}"; fi
}

sg_put() {
    local file=$1 dir
    dir=${file%/*}
    [ -d "$dir" ] || mkdir -p "$dir"
    printf '%s\n' "$2" > "$file.new.$$"
    mv "$file.new.$$" "$file"
}

sg_list_has() {
    case " $2 " in *" $1 "*) return 0 ;; *) return 1 ;; esac
}

# RAM-only bounded history. Never appended to the persistent events.log.
sg_hist() {
    local now msg line
    now=$(sg_clock)
    msg=$*
    mkdir -p "$SG_STATE"
    line="$now $msg"
    printf '%s\n' "$line" >> "$SG_STATE/history"
    tail -100 "$SG_STATE/history" > "$SG_STATE/history.new.$$" &&
        mv "$SG_STATE/history.new.$$" "$SG_STATE/history"
}

sg_log() {
    local now mem msg pdir line
    msg=$*
    # Repeating night-migration and repatriate no-candidate / slow-admit lines
    # stay in RAM history so they cannot evict real events from events.log.
    case "$msg" in
        "no_healthy_alternate "*" night_migrate"|"no_healthy_alternate "*" repatriate")
            sg_hist "$msg"
            return 0
            ;;
        "failed_admit "*" rc=3 night_migrate"|"failed_admit "*" rc=3 repatriate")
            sg_hist "$msg"
            return 0
            ;;
    esac
    now=$(sg_clock)
    mem=$(sg_mem_avail)
    mkdir -p "$SG_STATE"
    line="$now $msg"
    printf '%s\n' "$line" >> "$SG_STATE/history"
    tail -100 "$SG_STATE/history" > "$SG_STATE/history.new.$$" &&
        mv "$SG_STATE/history.new.$$" "$SG_STATE/history"
    case "$msg" in
        switched*|switch_failed*|rolled_back*|rollback_check_required*|recommend\ *|night_migrate*|repatriate*|degraded_switch*|reconcile*|manual_switch*|manual_baseline*|no_healthy_alternate*|unavailable*|failed*|catalog_failed*|commit_*|drift_*|hot_reload_deferred_rc2*|native_failover_conflict*|anytls_*|held*|committed*)
            pdir=${SG_PERSIST_LOG%/*}
            if [ -d "$pdir" ] && [ -w "$pdir" ]; then
                printf '%s up=%s mem=%skB %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$now" "$mem" "$msg" >> "$SG_PERSIST_LOG"
                tail -200 "$SG_PERSIST_LOG" > "$SG_PERSIST_LOG.new.$$" &&
                    mv "$SG_PERSIST_LOG.new.$$" "$SG_PERSIST_LOG"
            fi
            ;;
    esac
}

# full (odd tick: heavy probes) or light (even tick: iap_head only), derived from
# policy.schedule.cron_minutes. SG_TICK overrides for manual runs and tests.
sg_tick_class() {
    if [ -n "${SG_TICK:-}" ]; then
        case "$SG_TICK" in full|light) echo "$SG_TICK" ;; *) echo full ;; esac
        return 0
    fi
    local mins m first
    mins=$(jq -r '.schedule.cron_minutes // "1,6,11,16,21,26,31,36,41,46,51,56"' "$SG_POLICY" 2>/dev/null || echo "1,6,11,16,21,26,31,36,41,46,51,56")
    first=$(jq -r 'if (.schedule | has("full_first")) and .schedule.full_first != null then .schedule.full_first else true end' "$SG_POLICY" 2>/dev/null || echo true)
    m=$(sg_minute | sed 's/^0*//')
    [ -n "$m" ] || m=0
    echo "$mins" | awk -F, -v m="$m" -v first="$first" '{
        for (i = 1; i <= NF; i++) {
            gsub(/ /, "", $i);
            if ($i == m) {
                idx = i - 1;
                if (first == "false") idx = idx + 1;
                print (idx % 2 == 0) ? "full" : "light";
                found = 1;
                exit;
            }
        }
        print "full";
    }'
}

# True when local time is inside night_migrate window [start, end).
sg_in_night_window() {
    local start end hh mm
    start=$(sg_policy '.night_migrate.start // "02:00"')
    end=$(sg_policy '.night_migrate.end // "05:00"')
    hh=$(sg_hour)
    mm=$(sg_minute)
    awk -v s="$start" -v e="$end" -v h="$hh" -v m="$mm" 'BEGIN {
        n = split(s, a, ":"); st = a[1] * 60 + a[2];
        n = split(e, b, ":"); en = b[1] * 60 + b[2];
        cur = h * 60 + m;
        if (st == en) exit 0;
        if (st < en) exit !(cur >= st && cur < en);
        exit !(cur >= st || cur < en);
    }'
}

# Format a timestamp in milliseconds. BusyBox date lacks %N on some builds.
sg_now_ms() {
    if [ -n "${SG_NOW_MS:-}" ]; then echo "$SG_NOW_MS"; return; fi
    printf '%s000\n' "$(date +%s)"
}

# Version gate: empty is tolerated (capability probe via hot-reload flag), older is rejected.
sg_version_ok() {
    local v
    v=$(dbus get ss_basic_version_local 2>/dev/null || true)
    [ -n "$v" ] || return 0
    awk -v v="$v" 'BEGIN {
        split(v, p, ".");
        if (p[1] + 0 > 3) exit 0;
        if (p[1] + 0 < 3) exit 1;
        if (p[2] + 0 > 6) exit 0;
        if (p[2] + 0 < 6) exit 1;
        exit !((p[3] + 0) >= 8);
    }'
}

sg_restore_key() {
    if [ -n "$2" ]; then
        dbus set "$1=$2"
    else
        dbus remove "$1" >/dev/null 2>&1 || dbus set "$1="
    fi
}
