#!/bin/sh
# shunt-guard entrypoint. Runs every 5 minutes on a staggered mixed cadence.
# Usage: monitor.sh <auto|observe|plan|status|probe [id] [profile]>
set -u
set -o pipefail
umask 077
case "$0" in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/lib.sh"

action=${1:-observe}
case "$action" in
    auto|observe|plan|status|probe) ;;
    *) exit 2 ;;
esac

if [ "$action" = probe ]; then
    shift
    exec /bin/sh "$here/probe_runner.sh" "$@"
fi

disabled=${SG_DISABLED:-$here/disabled}

if [ "$action" = status ]; then
    echo "policy=$SG_POLICY"
    echo "state=$SG_STATE"
    echo "enabled=$(dbus get ss_basic_enable 2>/dev/null || true) mode=$(dbus get ss_basic_mode 2>/dev/null || true) hot_reload=$(dbus get ss_basic_shunt_hot_reload 2>/dev/null || true)"
    echo "schedule_minutes=$(sg_policy '.schedule.cron_minutes // ""') tick=$(sg_tick_class)"
    echo "night_window=$(sg_policy '.night_migrate.start // ""')-$(sg_policy '.night_migrate.end // ""') enabled=$(sg_policy 'if .night_migrate.enabled == true then 1 else 0 end')"
    for t in $(jq -r '.targets | keys[]' "$SG_POLICY" 2>/dev/null); do
        mode=$(jq -r --arg t "$t" '.targets[$t].mode // .global.default_mode // "off"' "$SG_POLICY")
        d="$SG_STATE/targets/$(sg_safe_key "$t")"
        echo "target=$t mode=$mode active=$(sg_get "$d/active_id" '-') identity=$(sg_get "$d/active_identity" '-') fail_streak=$(sg_get "$d/fail_streak" 0) slow_streak=$(sg_get "$d/slow_streak" 0) healthy_ticks=$(sg_get "$d/healthy_ticks" 0) emergency_auto=$(sg_get "$d/emergency_auto" 0) last_switch=$(sg_get "$d/last_switch" 0) pending=$( [ -s "$d/pending" ] && echo 1 || echo 0 )"
    done
    if [ -s "$SG_STATE/catalog.json" ]; then
        jq -r '.nodes[] | "node=\(.id) identity=\(.identity) region=\(.region) tier=\(.tier) rate=\(.rate) probeable=\(if .probeable then 1 else 0 end) loaded_port=\(.loaded_port // "-") excluded=\(if .excluded then 1 else 0 end)"' "$SG_STATE/catalog.json"
    fi
    if [ -f "$SG_STATE/last_tick" ]; then
        echo "last_tick=$(cat "$SG_STATE/last_tick")"
    fi
    exit 0
fi

[ ! -e "$disabled" ] || exit 0

mkdir -p "$SG_STATE" || exit 1
exec 7>"$SG_STATE/lock"
flock -n 7 || exit 0

[ ! -x "$here/anytls_guard.sh" ] || /bin/sh "$here/anytls_guard.sh" check 7>&- >/dev/null 2>&1 || :

if [ "$(dbus get ss_basic_enable 2>/dev/null || true)" != 1 ]; then
    sg_log "unavailable disabled"
    exit 0
fi
if [ "$(dbus get ss_basic_mode 2>/dev/null || true)" != 7 ]; then
    sg_log "unavailable not_mode7"
    exit 0
fi
if [ "$(dbus get ss_failover_enable 2>/dev/null || true)" = 1 ]; then
    sg_log "native_failover_conflict"
    exit 0
fi
if [ "$action" = auto ] &&
    jq -e '[.targets[] | (.mode // .global.default_mode // "off")] | any(. == "auto")' "$SG_POLICY" >/dev/null 2>&1; then
    if command -v cru >/dev/null 2>&1 && cru l 2>/dev/null | grep -q '#fss_gcloud_quality#'; then
        sg_log "legacy_gcloud_conflict"
        exit 0
    fi
fi

# ---- hold: lightweight read-only checks, no bulk probes, no switches ----
if [ -e "$SG_STATE/hold" ] || [ -e "$SG_LEGACY_STATE/hold" ]; then
    /bin/sh "$here/catalog.sh" "$SG_STATE/catalog.json" 7>&- >/dev/null 2>&1 || { sg_log "catalog_failed hold"; exit 1; }
    rj="$SG_STATE/round.hold.rules.json"
    mkdir -p "$SG_STATE/round"
    if dbus get ss_basic_shunt_rules 2>/dev/null | base64 -d > "$rj" 2>/dev/null && jq -e 'type == "array"' "$rj" >/dev/null 2>&1; then :; else echo '[]' > "$rj"; fi
    for t in $(jq -r '.targets | keys[]' "$SG_POLICY"); do
        kind=$(jq -r --arg t "$t" '.targets[$t].kind // "rule"' "$SG_POLICY")
        if [ "$kind" = rule ]; then
            rid=$(jq -r --arg t "$t" '.targets[$t].rule_id // $t' "$SG_POLICY")
            id=$(jq -r --arg id "$rid" '.[] | select(.id == $id) | .target_node_id // empty' "$rj" | head -n 1)
        else
            id=$(dbus get ss_basic_shunt_default_node 2>/dev/null || true)
        fi
        case "$id" in ''|*[!0-9]*) sg_log "held $t $id no_node"; continue ;; esac
        port=$(jq -r --arg id "$id" '.nodes[] | select(.id == $id) | .loaded_port // empty' "$SG_STATE/catalog.json" | head -n 1)
        if [ -z "$port" ]; then
            sg_log "held $t $id not_loaded"
            continue
        fi
        info=$(/bin/sh "$here/probes.sh" "$port" held 7>&- 2>/dev/null | head -n 1)
        sg_log "held $t $id ${info:-unreachable}"
    done
    rm -f "$rj"
    exit 0
fi

# ---- normal tick: catalog -> policy_eval -> optional commit ----
/bin/sh "$here/catalog.sh" "$SG_STATE/catalog.json" 7>&- >/dev/null 2>&1 || {
    sg_log "catalog_failed monitor"
    exit 1
}

tick=${SG_TICK:-$(sg_tick_class)}
plan="$SG_STATE/plan.tsv"
: > "$plan"
erc=0
/bin/sh "$here/policy_eval.sh" "$action" "$tick" "$plan" 7>&- || erc=$?
if [ "$erc" != 0 ]; then
    sg_log "failed_eval rc=$erc"
    exit 1
fi

if [ "$action" = auto ] && [ -s "$plan" ]; then
    crc=0
    /bin/sh "$here/commit.sh" "$plan" 7>&- || crc=$?
    case "$crc" in
        0) ;;
        3) : ;;
        *) sg_log "failed_commit rc=$crc" ;;
    esac
fi

sg_put "$SG_STATE/last_tick" "$(sg_clock) $tick $action"
exit 0
