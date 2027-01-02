#!/bin/sh
# Evaluate all managed targets, run debounced state machine and emit plan.tsv.
# Usage: policy_eval.sh <auto|observe> [full|light] [plan_file]
# auto respects each target's policy mode; observe forces recommendations only.
set -u
set -o pipefail
umask 077
case "$0" in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/lib.sh"

action=${1:-auto}
tick=${2:-}
plan_file=${3:-$SG_STATE/plan.tsv}
case "$action" in auto|observe|plan) ;; *) exit 2 ;; esac
[ -n "$tick" ] || tick=$(sg_tick_class)
case "$tick" in full|light) ;; *) tick=full ;; esac

mkdir -p "$SG_STATE" "$SG_STATE/targets" "$SG_STATE/nodes"
rm -rf "$SG_STATE/round"
mkdir -p "$SG_STATE/round"
plan_all="$SG_STATE/round/plan.all"
: > "$plan_all"
: > "$plan_file"

catalog=${SG_CATALOG:-$SG_STATE/catalog.json}
if [ ! -s "$catalog" ]; then
    sg_log "catalog_failed missing"
    exit 1
fi
tsv="$SG_STATE/round/catalog.tsv"
jq -r '.nodes[] | [.id,.identity,.name,.protocol,.region,.tier,(.rate|tostring),
    (if .probeable then 1 else 0 end),(if .excluded then 1 else 0 end),
    (if .loaded then 1 else 0 end),(.loaded_port // "")] | @tsv' "$catalog" > "$tsv" || exit 1

rules_json="$SG_STATE/round/rules.json"
if dbus get ss_basic_shunt_rules 2>/dev/null | base64 -d > "$rules_json" 2>/dev/null &&
    jq -e 'type == "array"' "$rules_json" >/dev/null 2>&1; then
    :
else
    echo '[]' > "$rules_json"
fi

now=$(sg_clock)
eval_start=$(sg_clock)
TAB=$(printf '\t')
SEP=$(printf '\037')

# ---- policy globals ----
rf_base=$(sg_policy '.global.rate_factor.base // 0.75')
rf_slope=$(sg_policy '.global.rate_factor.slope // 0.35')
rf_min=$(sg_policy '.global.rate_factor.min // 0.75')
rf_max=$(sg_policy '.global.rate_factor.max // 2.50')
loaded_bonus=$(sg_policy '.global.loaded_bonus_pct // 10')
esc_slope=$(sg_policy '.global.upgrade_rate_surcharge_slope // 0.20')
esc_loaded_bonus=$(sg_policy '.global.upgrade_loaded_bonus_pct // 5')
mem_unloaded_commit=$(sg_policy '.global.mem_unloaded_commit_min_kib // 65536')
max_unloaded_per_batch=$(sg_policy '.global.max_unloaded_per_batch // 1')
score_ttl=$(sg_policy '.global.score_ttl_sec // 10800')
quarantine_sec=$(sg_policy '.global.quarantine_sec // 1800')
degrade_cooldown=$(sg_policy '.global.degrade_cooldown_sec // 1800')
admit_passes=$(sg_policy '.global.admit_passes // 2')
quarantine_admit_passes=$(sg_policy '.global.quarantine_admit_passes // 3')
quarantine_probation=$(sg_policy '.global.quarantine_probation_sec // 7200')
repatriate_retry_cd=$(sg_policy '.global.repatriate_retry_cooldown_sec // 1800')
repatriate_max_score_pct=$(sg_policy '.global.repatriate_max_score_pct // 80')
repatriate_bounce_window=$(sg_policy '.global.repatriate_bounce_window_sec // 7200')
repatriate_max_after=$(sg_policy '.global.repatriate_max_after_sec // 10800')
repatriate_bounce_reset=$(sg_policy '.global.repatriate_bounce_reset_sec // 21600')
scan_max_rank=$(sg_policy '.global.candidate_scan_max_rank // 2')
light_promote_on_slow=$(sg_policy 'if (.global | has("light_promote_on_slow")) and .global.light_promote_on_slow == false then 0 else 1 end')
max_tick=$(sg_policy '.global.max_tick_seconds // 180')
max_candidates=$(sg_policy '.global.candidate_max_per_tick // 3')
max_targets=$(sg_policy '.global.max_active_targets // 8')
anytls_cd=$(sg_policy '.global.anytls_restart_upgrade_cooldown_sec // 1800')
backoff2=$(sg_policy '.global.backoff_sec[0] // 7200')
backoff3=$(sg_policy '.global.backoff_sec[1] // 21600')
backoff4=$(sg_policy '.global.backoff_sec[2] // 43200')
night_on=$(sg_policy 'if .night_migrate.enabled == true then 1 else 0 end')
night_gain=$(sg_policy '.night_migrate.min_effective_gain_pct // 15')
night_rate_drop=$(sg_policy '.night_migrate.min_rate_drop_pct // 0')
night_healthy=$(sg_policy '.night_migrate.healthy_ticks // 2')
night_dwell=$(sg_policy '.night_migrate.min_dwell_sec // 3600')
night_cd=$(sg_policy '.night_migrate.cooldown_sec // 21600')
night_targets=$(jq -r '.night_migrate.targets // [] | join(" ")' "$SG_POLICY")
targets=$(jq -r '.targets | keys[]' "$SG_POLICY")

# ---- catalog helpers ----
cat_field() {
    awk -F "$TAB" -v id="$1" -v c="$2" '$1 == id { print $c; exit }' "$tsv"
}
cat_exists() {
    awk -F "$TAB" -v id="$1" '$1 == id { found = 1; exit } END { exit !found }' "$tsv"
}
cat_ident() { cat_field "$1" 2; }
cat_ident_by_id() {
    awk -F "$TAB" -v idn="$1" '$2 == idn { print $1; exit }' "$tsv"
}
node_key() { sg_safe_key "$1"; }
node_dir() { printf '%s/nodes/%s' "$SG_STATE" "$(node_key "$1")"; }
n_get() { sg_get "$(node_dir "$1")/$2" "${3-0}"; }
n_put() { sg_put "$(node_dir "$1")/$2" "$3"; }

tstate_dir() { printf '%s/targets/%s' "$SG_STATE" "$(sg_safe_key "$1")"; }
tget() { sg_get "$(tstate_dir "$1")/$2" "${3-0}"; }
tput() { sg_put "$(tstate_dir "$t")/$1" "$2"; }

cfg_get() { # target key default
    jq -r --arg t "$1" --arg k "$2" --arg d "$3" \
        '(.targets[$t][$k] // $d) | if type == "array" then join(",") else . end' "$SG_POLICY"
}

# ---- pools per target (shared mode reuses other targets' region pools) ----
for t in $targets; do
    jq -r --arg t "$t" '
        .targets[$t] as $c |
        if (($c.region_pool_mode // "primary_first") == "shared") then
            ( [ ($c.primary_regions // [])[],
                ( ($c.reuse_regions_from // [])[] as $r
                  | (.targets[$r] // {}) as $o
                  | (($o.primary_regions // [])[]), (($o.fallback_regions // [])[]) ) ] )
            | unique | .[]
        else ($c.primary_regions // [])[] end' "$SG_POLICY" \
        | awk 'NF && !seen[$0]++' > "$SG_STATE/round/pool.$t.primary" 2>/dev/null || : > "$SG_STATE/round/pool.$t.primary"
    jq -r --arg t "$t" '.targets[$t].fallback_regions // [] | .[]' "$SG_POLICY" \
        | awk 'NF && !seen[$0]++' > "$SG_STATE/round/pool.$t.fallback" 2>/dev/null || : > "$SG_STATE/round/pool.$t.fallback"
done

pool_primary() { tr '\n' ' ' < "$SG_STATE/round/pool.$1.primary" | sed 's/ *$//'; }
pool_fallback() { tr '\n' ' ' < "$SG_STATE/round/pool.$1.fallback" | sed 's/ *$//'; }

classify_tier() { # target id -> 0..4
    local t=$1 id=$2 region tier rate primary fallback deny maxn maxf allowtest
    region=$(cat_field "$id" 5)
    [ -n "$region" ] || { echo 0; return; }
    tier=$(cat_field "$id" 6)
    rate=$(cat_field "$id" 7)
    primary=$(pool_primary "$t")
    fallback=$(pool_fallback "$t")
    deny=$(cfg_get "$t" deny_regions "" | tr ',' ' ')
    maxn=$(cfg_get "$t" max_normal_rate 1.5)
    maxf=$(cfg_get "$t" max_failover_rate 2.0)
    allowtest=$(cfg_get "$t" allow_test_tier failover_only)
    awk -v region="$region" -v tier="$tier" -v rate="$rate" \
        -v primary="$primary" -v fallback="$fallback" -v deny="$deny" \
        -v maxn="$maxn" -v maxf="$maxf" -v allowtest="$allowtest" 'BEGIN {
        r = rate + 0;
        if (region == "" || index(" " deny " ", " " region " ") > 0) { print 0; exit }
        inp = index(" " primary " ", " " region " ") > 0;
        infb = index(" " fallback " ", " " region " ") > 0;
        testok = (tier == "test" && allowtest != "never");
        if (inp && tier == "prod" && r <= maxn) { print 1; exit }
        if (infb && tier == "prod" && r <= maxn) { print 2; exit }
        if (inp && (tier == "prod" || testok) && r <= maxf) { print 3; exit }
        if (infb && (tier == "prod" || testok) && r <= maxf) { print 4; exit }
        print 0;
    }'
}

calc_E() { # score rate loaded(1/0)
    awk -v q="$1" -v r="$2" -v loaded="$3" -v b="$rf_base" -v s="$rf_slope" \
        -v mn="$rf_min" -v mx="$rf_max" -v lb="$loaded_bonus" 'BEGIN {
        if (q + 0 <= 0) { print 999999999; exit }
        m = b + s * (r + 0); if (m < mn) m = mn; if (m > mx) m = mx;
        f = (loaded == 1) ? (100 - lb) / 100 : 1.0;
        print int(q * m * f);
    }'
}

calc_E_esc() { # score rate loaded(1/0)
    awk -v q="$1" -v r="$2" -v loaded="$3" -v slope="$esc_slope" -v lb="$esc_loaded_bonus" 'BEGIN {
        if (q + 0 <= 0) { print 999999999; exit }
        extra = (r + 0 > 1.0) ? ((r + 0) - 1.0) : 0.0;
        m = 1.0 + slope * extra;
        f = (loaded == 1) ? (100 - lb) / 100.0 : 1.0;
        print int(q * m * f);
    }'
}

LAST_ECAND=0
LAST_ECUR=0
LAST_GAIN=0
upgrade_gain_ok() { # ctier cscore crate cloaded ccur cur_rate cur_loaded g_t1 g_t2 g_std
    local ct=$1 cs=$2 cr=$3 cl=$4 cc=$5 ur=$6 ul=$7 gt1=$8 gt2=$9 gstd
    shift 9
    gstd=$1
    local g e_esc e_cand_std e_cur_std
    if [ "$ct" = 1 ]; then g=$gt1; else g=$gt2; fi
    e_esc=$(calc_E_esc "$cs" "$cr" "$cl")
    LAST_ECAND=$e_esc
    LAST_ECUR=$cc
    LAST_GAIN=$g
    if awk -v c="$e_esc" -v u="$cc" -v g="$g" 'BEGIN { exit !(c * 100 <= u * (100 - g)) }'; then
        return 0
    fi
    if awk -v a="$cr" -v b="$ur" 'BEGIN { exit !((a + 0) < (b + 0)) }'; then
        e_cand_std=$(calc_E "$cs" "$cr" "$cl")
        e_cur_std=$(calc_E "$cc" "$ur" "$ul")
        if awk -v c="$e_cand_std" -v u="$e_cur_std" -v g="$gstd" 'BEGIN { exit !(c * 100 <= u * (100 - g)) }'; then
            return 0
        fi
    fi
    return 1
}

rate_dropped() { # cur cand min_pct
    awk -v c="$1" -v n="$2" -v p="$3" 'BEGIN { exit !((c + 0) > (n + 0) && (c - n) * 100 >= (c + 0) * (p + 0)) }'
}

node_score() { # identity profile -> fresh score or 0
    local ident=$1 profile=$2 dir epoch score ttl
    dir=$(node_dir "$ident")
    set -- $(sg_get "$dir/score.$profile" "0 0")
    epoch=${1:-0}; score=${2:-0}
    case "$score" in ''|*[!0-9]*) echo 0; return ;; esac
    case "$epoch" in ''|*[!0-9]*) echo 0; return ;; esac
    if [ "$score" -gt 0 ] && [ "$epoch" -gt 0 ] && [ $((now - epoch)) -le "$score_ttl" ]; then
        echo "$score"
    else
        echo 0
    fi
}

# ---- probe cache & node state ----
PROBE_RC=0
PROBE_OUT=""
PROBE_SCORE=0
PROBE_SEQ=0

probe_parse() {
    PROBE_SCORE=$(awk '$1 == "result" { s = $3 } END { print (s == "" ? 0 : s) }' "$1" 2>/dev/null || echo 0)
    case "$PROBE_SCORE" in ''|*[!0-9]*) PROBE_SCORE=0 ;; esac
}

record_node_probe() { # id profile rc score [is_light]
    local id=$1 profile=$2 rc=$3 score=$4 is_light=${5:-0} ident dir t hs bo
    ident=$(cat_ident "$id")
    [ -n "$ident" ] || return 0
    dir=$(node_dir "$ident")
    mkdir -p "$dir"
    t=$(sg_clock)
    printf '%s\n' "$t" > "$dir/last_epoch"
    printf '%s\n' "$rc" > "$dir/last_rc"
    printf '%s\n' "$profile" > "$dir/last_profile"
    if [ "$profile" != iap_head ]; then
        if [ "$rc" = 0 ] || [ "$rc" = 3 ]; then
            if [ "$score" -gt 0 ]; then
                printf '%s %s\n' "$t" "$score" > "$dir/score.$profile"
            fi
        elif [ "$rc" = 1 ]; then
            printf '%s 0\n' "$t" > "$dir/score.$profile"
        fi
    fi
    case "$rc" in
        0|3)
            if [ "$is_light" = 0 ] && [ "$profile" != iap_head ]; then
                printf '0\n' > "$dir/hard_streak"
                printf '0\n' > "$dir/backoff_until"
            fi
            ;;
        1)
            hs=$(sg_get "$dir/hard_streak" 0)
            hs=$((hs + 1))
            printf '%s\n' "$hs" > "$dir/hard_streak"
            if [ "$hs" -ge 4 ]; then bo=$backoff4
            elif [ "$hs" = 3 ]; then bo=$backoff3
            elif [ "$hs" = 2 ]; then bo=$backoff2
            else bo=0
            fi
            if [ "$bo" -gt 0 ]; then
                printf '%s\n' "$((t + bo))" > "$dir/backoff_until"
            fi
            ;;
        *) ;; # rc=2 resource skip never changes scores or streaks
    esac
}

probe_cached() { # id profile [is_light]; result in globals PROBE_RC/PROBE_OUT/PROBE_SCORE
    local id=$1 profile=$2 is_light=${3:-0} ident key base rc=0
    ident=$(cat_ident "$id")
    PROBE_SCORE=0
    if [ -z "$ident" ]; then
        PROBE_RC=2
        PROBE_OUT=/dev/null
        return 0
    fi
    key=$(node_key "$ident")
    base="$SG_STATE/round/p.$key.$profile"
    if [ -f "$base.rc" ]; then
        PROBE_RC=$(cat "$base.rc")
        PROBE_OUT="$base.out"
    else
        PROBE_OUT="$base.out"
        "$SG_PROBE_RUNNER" "$id" "$profile" > "$PROBE_OUT" 2>/dev/null || rc=$?
        PROBE_RC=$rc
        printf '%s\n' "$rc" > "$base.rc"
        probe_parse "$PROBE_OUT"
        printf '%s\n' "$PROBE_SCORE" > "$base.score"
        record_node_probe "$id" "$profile" "$rc" "$PROBE_SCORE" "$is_light"
    fi
    probe_parse "$PROBE_OUT"
    return 0
}

probe_fresh() { # id profile; always a new single probe (rechecks / background scan)
    local id=$1 profile=$2 ident key rc=0 out
    ident=$(cat_ident "$id")
    PROBE_SCORE=0
    if [ -z "$ident" ]; then
        PROBE_RC=2
        PROBE_OUT=/dev/null
        return 0
    fi
    key=$(node_key "$ident")
    PROBE_SEQ=$((PROBE_SEQ + 1))
    out="$SG_STATE/round/f.$key.$profile.$PROBE_SEQ.out"
    PROBE_OUT="$out"
    "$SG_PROBE_RUNNER" "$id" "$profile" > "$out" 2>/dev/null || rc=$?
    PROBE_RC=$rc
    probe_parse "$out"
    record_node_probe "$id" "$profile" "$rc" "$PROBE_SCORE" 0
    return 0
}

probe_admit() { # id profile passes; single probe_runner invocation for consecutive admission rounds
    local id=$1 profile=$2 passes=${3:-1} ident key rc=0 out deadline
    ident=$(cat_ident "$id")
    PROBE_SCORE=0
    if [ -z "$ident" ]; then
        PROBE_RC=2
        PROBE_OUT=/dev/null
        return 0
    fi
    key=$(node_key "$ident")
    PROBE_SEQ=$((PROBE_SEQ + 1))
    out="$SG_STATE/round/f.$key.$profile.$PROBE_SEQ.out"
    PROBE_OUT="$out"
    deadline=$((eval_start + max_tick))
    SG_PROBE_DEADLINE="$deadline" "$SG_PROBE_RUNNER" "$id" "$profile" "$passes" > "$out" 2>/dev/null || rc=$?
    PROBE_RC=$rc
    probe_parse "$out"
    record_node_probe "$id" "$profile" "$rc" "$PROBE_SCORE" 0
    return 0
}

write_state_tsv() { # profile
    local st="$SG_STATE/round/node_state.tsv" profile=$1
    : > "$st"
    awk -F "$TAB" 'NF { print $2 }' "$tsv" | while IFS= read -r ident; do
        dir=$(node_dir "$ident")
        set -- $(sg_get "$dir/score.$profile" "0 0")
        printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$ident" "${1:-0}" "${2:-0}" \
            "$(sg_get "$dir/backoff_until" 0)" "$(sg_get "$dir/quarantine_until" 0)" \
            "$(sg_get "$dir/cooldown_until" 0)" >> "$st"
    done
}

note_emergency_bounce() { # target epoch
    local bt=$1 bepoch=$2 last_rep base_after cur_eff next_eff
    last_rep=$(tget "$bt" last_repatriate_epoch 0)
    if [ "$last_rep" -gt 0 ] && [ $((bepoch - last_rep)) -le "$repatriate_bounce_window" ]; then
        base_after=$(cfg_get "$bt" repatriate_after_sec 3600)
        cur_eff=$(tget "$bt" repatriate_eff_after 0)
        [ "$cur_eff" -ge "$base_after" ] || cur_eff=$base_after
        next_eff=$((cur_eff * 2))
        [ "$next_eff" -le "$repatriate_max_after" ] || next_eff=$repatriate_max_after
        sg_put "$(tstate_dir "$bt")/repatriate_eff_after" "$next_eff"
    fi
}

finalize_pending() { # target live_id live_ident
    local t=$1 live_id=$2 live_ident=$3 dir pf act from_id from_ident to_id to_ident to_loaded epoch to_tier from_key cd_until
    dir=$(tstate_dir "$t")
    pf="$dir/pending"
    [ -s "$pf" ] || return 0
    act=$(cut -f1 "$pf"); from_id=$(cut -f2 "$pf"); from_ident=$(cut -f3 "$pf")
    to_id=$(cut -f4 "$pf"); to_ident=$(cut -f5 "$pf"); to_loaded=$(cut -f6 "$pf")
    epoch=$(cut -f7 "$pf")
    [ "$from_ident" = "-" ] && from_ident=""
    rm -f "$pf"
    if [ "$live_id" = "$to_id" ] && { [ -z "$to_ident" ] || [ "$live_ident" = "$to_ident" ]; }; then
        tput active_id "$live_id"
        tput active_identity "$live_ident"
        if [ "$act" = reconcile ]; then
            sg_log "committed reconcile $t -> $to_id"
            return 0
        fi
        tput last_switch "$epoch"
        tput switched_from "$from_id"
        tput fail_streak 0
        tput slow_streak 0
        tput healthy_ticks 0
        if [ -n "$to_ident" ]; then
            n_put "$to_ident" quarantine_until 0
            n_put "$to_ident" cooldown_until 0
        fi
        case "$act" in
            failover)
                if [ -n "$from_ident" ]; then
                    n_put "$from_ident" quarantine_until "$((epoch + quarantine_sec))"
                fi
                to_tier=$(classify_tier "$t" "$to_id")
                if [ "$to_tier" = 1 ]; then
                    tput emergency_auto 0
                    tput emergency_since 0
                else
                    tput emergency_auto 1
                    tput emergency_since "$epoch"
                    note_emergency_bounce "$t" "$epoch"
                fi
                ;;
            upgrade)
                if [ -n "$from_ident" ]; then
                    cd_until=$(n_get "$from_ident" cooldown_until 0)
                    [ "$cd_until" -ge $((epoch + degrade_cooldown)) ] || cd_until=$((epoch + degrade_cooldown))
                    n_put "$from_ident" cooldown_until "$cd_until"
                fi
                to_tier=$(classify_tier "$t" "$to_id")
                if [ "$to_tier" = 1 ]; then
                    tput emergency_auto 0
                    tput emergency_since 0
                else
                    tput emergency_auto 1
                    tput emergency_since "$epoch"
                    note_emergency_bounce "$t" "$epoch"
                fi
                ;;
            night_migrate)
                if [ -n "$from_ident" ]; then
                    cd_until=$(n_get "$from_ident" cooldown_until 0)
                    [ "$cd_until" -ge $((epoch + degrade_cooldown)) ] || cd_until=$((epoch + degrade_cooldown))
                    n_put "$from_ident" cooldown_until "$cd_until"
                fi
                tput night_last_switch "$epoch"
                tput repatriate_eff_after 0
                tput last_repatriate_epoch 0
                ;;
            repatriate)
                tput emergency_auto 0
                tput emergency_since 0
                tput last_repatriate_epoch "$epoch"
                tput repatriate_last_attempt 0
                ;;
        esac
        if [ "$to_loaded" = 0 ]; then
            sg_put "$SG_STATE/last_anytls_restart_switch" "$epoch"
        fi
        sg_log "committed $act $t $from_id->$to_id"
    else
        sg_log "commit_skipped $act $t pending_stale"
    fi
    return 0
}

budget_left() {
    [ $(( $(sg_clock) - eval_start )) -lt "$max_tick" ]
}

attempt_action() { # target action live_id live_ident actionable [force_removed]
    local t=$1 act=$2 live_id=$3 live_ident=$4 actionable=$5 force_removed=${6:-0}
    local primary fallback deny maxn maxf allowtest full_profile cid cident region tier rate
    local maxcand tried=0 abort=0 line ctier ce cloaded crate cid2 cident2 cq
    local admit_need need ok quntil cscore ecand ccur ecur need_gain cur_rate cur_loaded
    local allow_fb_upgrade g_t1 g_t2 g_std prof_max_score prev_ccur recheck_suffix
    local rq now_epoch elapsed recheck lr_act lr_ts rcd
    if [ "$actionable" = 0 ]; then
        lr_act=$(tget "$t" last_recommend_action "")
        lr_ts=$(tget "$t" last_recommend_ts 0)
        case "$act" in
            failover) rcd=$(cfg_get "$t" failover_cooldown_sec 600) ;;
            upgrade) rcd=$(cfg_get "$t" upgrade_cooldown_sec 1800) ;;
            night_migrate) rcd=$night_cd ;;
            *) rcd=$(cfg_get "$t" repatriate_after_sec 3600) ;;
        esac
        if [ "$lr_act" = "$act" ] && [ "$lr_ts" -gt 0 ] && [ $((now - lr_ts)) -lt "$rcd" ]; then
            sg_log "recommend_cooldown $t $act"
            return 0
        fi
        tput last_recommend_action "$act"
        tput last_recommend_ts "$now"
    fi
    primary=$(pool_primary "$t"); fallback=$(pool_fallback "$t")
    deny=$(cfg_get "$t" deny_regions "" | tr ',' ' ')
    maxn=$(cfg_get "$t" max_normal_rate 1.5)
    maxf=$(cfg_get "$t" max_failover_rate 2.0)
    allowtest=$(cfg_get "$t" allow_test_tier failover_only)
    allow_fb_upgrade=$(jq -r --arg t "$t" 'if .targets[$t].upgrade_allow_fallback_normal == true then 1 else 0 end' "$SG_POLICY")
    g_t1=$(cfg_get "$t" upgrade_min_q_gain_pct 25)
    g_t2=$(cfg_get "$t" upgrade_fallback_min_q_gain_pct 30)
    g_std=$(cfg_get "$t" upgrade_min_gain_pct 35)
    full_profile=$(cfg_get "$t" probe_profile fast)
    cur_rate=$(cat_field "$live_id" 7); [ -n "$cur_rate" ] || cur_rate=1.0
    cur_loaded=$(cat_field "$live_id" 10); [ -n "$cur_loaded" ] || cur_loaded=0

    write_state_tsv "$full_profile"
    awk -F "$TAB" -v OFS="$TAB" -v action="$act" -v cur="$live_id" -v now="$now" \
        -v primary="$primary" -v fallback="$fallback" -v deny="$deny" \
        -v maxn="$maxn" -v maxf="$maxf" -v allowtest="$allowtest" \
        -v allow_fb_upgrade="$allow_fb_upgrade" \
        -v rf_base="$rf_base" -v rf_slope="$rf_slope" -v rf_min="$rf_min" -v rf_max="$rf_max" \
        -v lb="$loaded_bonus" -v ttl="$score_ttl" '
        NR == FNR {
            st[$1] = $2 "\t" $3 "\t" $4 "\t" $5 "\t" $6;
            next;
        }
        {
            id = $1; ident = $2; region = $5; tier = $6; rate = $7 + 0;
            probeable = $8; excluded = $9; loaded = $10;
            if (id == cur || ident == "" || probeable != 1 || excluded == 1) next;
            if (region == "" || index(" " deny " ", " " region " ") > 0) next;
            n = split(st[ident], s, "\t");
            se = (n >= 1 ? s[1] + 0 : 0); sc = (n >= 2 ? s[2] + 0 : 0);
            bo = (n >= 3 ? s[3] + 0 : 0); qu = (n >= 4 ? s[4] + 0 : 0);
            cd = (n >= 5 ? s[5] + 0 : 0);
            if (bo > now || qu > now) next;
            if (action != "failover" && cd > now) next;
            inp = index(" " primary " ", " " region " ") > 0;
            infb = index(" " fallback " ", " " region " ") > 0;
            testok = (tier == "test" && allowtest != "never");
            tt = 0;
            if (inp && tier == "prod" && rate <= maxn) tt = 1;
            else if (infb && tier == "prod" && rate <= maxn) tt = 2;
            else if (action == "failover" && inp && (tier == "prod" || testok) && rate <= maxf) tt = 3;
            else if (action == "failover" && infb && (tier == "prod" || testok) && rate <= maxf) tt = 4;
            if (tt == 0) next;
            if (action == "upgrade") {
                if (!(tt == 1 || (allow_fb_upgrade == 1 && tt == 2))) next;
            } else if (action != "failover" && tt != 1) {
                next;
            }
            fresh = (sc > 0 && se > 0 && (now - se) <= ttl);
            e = 999999999;
            if (fresh) {
                m = rf_base + rf_slope * rate; if (m < rf_min) m = rf_min; if (m > rf_max) m = rf_max;
                f = (loaded == 1) ? (100 - lb) / 100.0 : 1.0;
                e = int(sc * m * f);
            }
            print tt, e, (loaded == 1 ? 1 : 0), rate, id, ident, (fresh ? sc : 0);
        }' "$SG_STATE/round/node_state.tsv" "$tsv" \
        | LC_ALL=C sort -t "$TAB" -k1,1n -k2,2n -k3,3r -k4,4n -k5,5n > "$SG_STATE/round/ranked.tsv"

    while IFS=$TAB read -r ctier ce cloaded crate cid cident cq <&3; do
        [ -n "$cid" ] || continue
        if ! budget_left; then
            sg_log "eval_budget_exhausted $t $act"
            break
        fi
        # Zero-cost pre-filters do NOT consume the candidate probe budget.
        if [ "$cloaded" = 0 ] && [ "$(sg_mem_avail)" -lt "$mem_unloaded_commit" ]; then
            sg_log "skip_unloaded_memory $t $cid"
            continue
        fi
        if [ "$act" != failover ] && [ "$cloaded" = 0 ]; then
            local last_r
            last_r=$(sg_get "$SG_STATE/last_anytls_restart_switch" 0)
            if [ "$last_r" -gt 0 ] && [ $((now - last_r)) -lt "$anytls_cd" ]; then
                sg_log "skip_restart_cooldown $t $cid"
                continue
            fi
        fi
        if [ "$act" = night_migrate ] && ! rate_dropped "$cur_rate" "$crate" "$night_rate_drop"; then
            sg_log "skip_marginal $t $cid rate_not_lower"
            continue
        fi

        tried=$((tried + 1))
        [ "$tried" -le "$max_candidates" ] || break

        # admission: consecutive strict passes now (with probation expiry & rehabilitation)
        quntil=$(n_get "$cident" quarantine_until 0)
        if [ "$quntil" -gt 0 ] && [ "$now" -gt $((quntil + quarantine_probation)) ]; then
            n_put "$cident" quarantine_until 0
            quntil=0
        fi
        need=$admit_passes
        [ "$quntil" -gt 0 ] && need=$quarantine_admit_passes
        if [ "$act" = repatriate ]; then
            local rh
            rh=$(cfg_get "$t" repatriate_healthy_ticks 3)
            [ "$rh" -gt "$need" ] && need=$rh
        fi
        if ! budget_left; then
            sg_log "eval_budget_exhausted $t $act"
            abort=1; break
        fi
        probe_admit "$cid" "$full_profile" "$need"
        if [ "$PROBE_RC" = 2 ]; then
            if ! budget_left; then
                sg_log "eval_budget_exhausted $t $act"
                abort=1; break
            fi
            sg_log "skipped_probe $t admit $cid"
            continue
        fi
        if [ "$PROBE_RC" != 0 ]; then
            n_put "$cident" quarantine_until "$((now + quarantine_sec))"
            sg_log "failed_admit $t $cid rc=$PROBE_RC $act"
            continue
        fi
        # Rehabilitation: passing all admission rounds immediately clears quarantine.
        [ "$quntil" -gt 0 ] && n_put "$cident" quarantine_until 0

        cscore=$PROBE_SCORE
        if [ "$cscore" -le 0 ]; then
            cscore=$(node_score "$cident" "$full_profile")
        fi
        if [ "$cscore" -le 0 ]; then
            sg_log "failed_admit $t $cid invalid_score"
            continue
        fi
        ecand=$(calc_E "$cscore" "$crate" "$cloaded")

        if [ "$act" = repatriate ]; then
            prof_max_score=$(jq -r --arg p "$full_profile" '.slo[$p].max_score // 0' "$SG_POLICY" 2>/dev/null || echo 0)
            case "$prof_max_score" in ''|*[!0-9]*) prof_max_score=0 ;; esac
            if [ "$prof_max_score" -gt 0 ] &&
                ! awk -v s="$cscore" -v m="$prof_max_score" -v p="$repatriate_max_score_pct" \
                    'BEGIN { exit !(s * 100 <= m * p) }'; then
                sg_log "skip_marginal $t $cid repatriate score=$cscore max=$prof_max_score pct=${repatriate_max_score_pct}%"
                continue
            fi
        fi

        if [ "$act" != failover ]; then
            ccur=$(node_score "$live_ident" "$full_profile")
            if [ "$ccur" -le 0 ]; then
                if ! budget_left; then
                    sg_log "eval_budget_exhausted $t $act"
                    abort=1; break
                fi
                probe_fresh "$live_id" "$full_profile"
                if [ "$PROBE_RC" = 2 ]; then
                    sg_log "skipped_probe $t current $live_id"
                    abort=1; break
                fi
                if [ "$PROBE_RC" != 0 ] && [ "$PROBE_RC" != 3 ]; then
                    sg_log "abort_switch $t current_unhealthy rc=$PROBE_RC"
                    abort=1; break
                fi
                ccur=$(node_score "$live_ident" "$full_profile")
                if [ "$ccur" -le 0 ]; then
                    abort=1; break
                fi
            fi
            ecur=$(calc_E "$ccur" "$cur_rate" "$cur_loaded")
            need_gain=0
            case "$act" in
                upgrade)
                    if ! upgrade_gain_ok "$ctier" "$cscore" "$crate" "$cloaded" "$ccur" "$cur_rate" "$cur_loaded" "$g_t1" "$g_t2" "$g_std"; then
                        sg_log "skip_marginal $t $cid cand=$LAST_ECAND cur=$LAST_ECUR need=${LAST_GAIN}%"
                        continue
                    fi
                    ecand=$LAST_ECAND
                    ecur=$LAST_ECUR
                    need_gain=$LAST_GAIN
                    ;;
                night_migrate)
                    need_gain=$night_gain
                    if ! awk -v c="$ecand" -v u="$ecur" -v g="$need_gain" \
                        'BEGIN { exit !(c * 100 <= u * (100 - g)) }'; then
                        sg_log "skip_marginal $t $cid cand=$ecand cur=$ecur need=${need_gain}%"
                        continue
                    fi
                    ;;
                repatriate)
                    need_gain=0
                    ;;
            esac
        else
            ccur=0
            ecur=0
            need_gain=0
        fi

        # recheck the old path before switching
        prev_ccur=$ccur
        recheck_suffix=""
        recheck_cont=0
        if [ "$act" = failover ] && [ "$force_removed" = 1 ]; then
            :
        else
        if ! budget_left; then
            sg_log "eval_budget_exhausted $t $act"
            abort=1
        else
        probe_fresh "$live_id" "$full_profile"
        case "$act" in
            failover)
                if [ "$PROBE_RC" = 0 ]; then
                    tput fail_streak 0
                    tput slow_streak 0
                    sg_log "recheck_recovered $t $live_id"
                    abort=1
                elif [ "$PROBE_RC" = 2 ]; then
                    sg_log "recheck_skipped $t $live_id"
                    abort=1
                fi
                ;;
            upgrade)
                if [ "$PROBE_RC" = 0 ]; then
                    local need_slow new_ss
                    need_slow=$(cfg_get "$t" slow_streak_need 3)
                    new_ss=$((need_slow - 1))
                    [ "$new_ss" -lt 0 ] && new_ss=0
                    tput fail_streak 0
                    tput slow_streak "$new_ss"
                    tput healthy_ticks 0
                    sg_log "recheck_recovered $t $live_id"
                    abort=1
                elif [ "$PROBE_RC" = 2 ]; then
                    sg_log "recheck_skipped $t $live_id"
                    abort=1
                elif [ "$PROBE_RC" = 1 ]; then
                    ccur=$prev_ccur
                    recheck_suffix=";recheck_rc1"
                else
                    ccur=$(node_score "$live_ident" "$full_profile")
                    if [ "$ccur" -le 0 ] || ! upgrade_gain_ok "$ctier" "$cscore" "$crate" "$cloaded" "$ccur" "$cur_rate" "$cur_loaded" "$g_t1" "$g_t2" "$g_std"; then
                        sg_log "skip_marginal $t $cid recheck cand=$LAST_ECAND cur=$LAST_ECUR"
                        recheck_cont=1
                    else
                        ecand=$LAST_ECAND
                        ecur=$LAST_ECUR
                        need_gain=$LAST_GAIN
                    fi
                fi
                ;;
            night_migrate)
                if [ "$PROBE_RC" != 0 ]; then
                    sg_log "night_cancelled $t current_not_healthy rc=$PROBE_RC"
                    abort=1
                else
                    ccur=$(node_score "$live_ident" "$full_profile")
                    ecur=$(calc_E "$ccur" "$cur_rate" "$cur_loaded")
                    if [ "$ccur" -le 0 ] || ! awk -v c="$ecand" -v u="$ecur" -v g="$need_gain" \
                        'BEGIN { exit !(c * 100 <= u * (100 - g)) }'; then
                        sg_log "night_cancelled $t marginal"
                        abort=1
                    fi
                fi
                ;;
            repatriate)
                if [ "$PROBE_RC" = 1 ]; then
                    ccur=$prev_ccur
                    recheck_suffix=";recheck_rc1"
                elif [ "$PROBE_RC" = 2 ]; then
                    sg_log "recheck_skipped $t $live_id"
                    abort=1
                fi
                ;;
        esac
        fi
        fi
        if [ "$abort" = 1 ]; then break; fi
        if [ "$recheck_cont" = 1 ]; then continue; fi

        # selected
        local prio reason from_ident_out
        case "$act" in
            failover) prio=1; reason="fail_streak=$(tget "$t" fail_streak 0)${recheck_suffix}" ;;
            repatriate) prio=2; reason="emergency_since=$(tget "$t" emergency_since 0)${recheck_suffix}" ;;
            upgrade) prio=3; reason="slow_streak=$(tget "$t" slow_streak 0)${recheck_suffix}" ;;
            night_migrate) prio=4; reason="night_rate=${cur_rate}->${crate}" ;;
            *) prio=9; reason="$act" ;;
        esac
        if [ "$actionable" = 1 ]; then
            from_ident_out=$live_ident
            [ -n "$from_ident_out" ] || from_ident_out="-"
            printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \
                "$prio" "$act" "$t" "$live_id" "$from_ident_out" "$cid" "$cident" \
                "$cloaded" "$cscore" "$ccur" "$reason" >> "$plan_all"
            return 0
        fi
        sg_log "recommend $t $act $live_id->$cid e=${ecand}/${ecur} gain=${need_gain}%"
        return 0
    done 3< "$SG_STATE/round/ranked.tsv"
    if [ "$abort" = 1 ]; then
        return 1
    fi
    sg_log "no_healthy_alternate $t $act"
    return 1
}

profile_rank() {
    case "$1" in
        fast) echo 1 ;;
        google_light|ai_light|docker_light) echo 2 ;;
        default_full|docker_full|iap_full) echo 3 ;;
        *) echo 9 ;;
    esac
}

# Background cursor: when every active target is healthy and memory allows, probe one
# candidate that lacks a fresh score for the lightest allowed profile (<= scan_max_rank).
maybe_scan_candidate() {
    local t id ident prof best best_rank rk line count cursor idx pl tmode
    [ "$tick" = full ] || return 0
    [ -s "$plan_all" ] && return 0
    budget_left || return 0
    [ -e "$SG_STATE/hold" ] || [ -e "$SG_LEGACY_STATE/hold" ] && return 0
    interval=$(sg_policy '.global.candidate_scan_interval_sec // 1200')
    last=$(sg_get "$SG_STATE/last_candidate_scan" 0)
    if [ "$last" -gt 0 ] && [ $((now - last)) -lt "$interval" ]; then return 0; fi
    for t in $targets; do
        tmode=$(jq -r --arg t "$t" '.targets[$t].mode // .global.default_mode // "off"' "$SG_POLICY")
        [ "$tmode" = off ] && continue
        [ "$(tget "$t" fail_streak 0)" -eq 0 ] || return 0
        [ "$(tget "$t" slow_streak 0)" -eq 0 ] || return 0
    done
    [ "$(sg_mem_avail)" -ge "$(sg_policy '.global.mem_spawn_min_kib // 49152')" ] || return 0
    : > "$SG_STATE/round/scan.active"
    for t in $targets; do
        tmode=$(jq -r --arg t "$t" '.targets[$t].mode // .global.default_mode // "off"' "$SG_POLICY")
        [ "$tmode" = off ] && continue
        tget "$t" active_id "" >> "$SG_STATE/round/scan.active"
    done
    : > "$SG_STATE/round/scan.candidates"
    awk -F "$TAB" '{ print $1 }' "$tsv" | while IFS= read -r id; do
        [ -n "$id" ] || continue
        [ "$(cat_field "$id" 8)" = 1 ] || continue
        [ "$(cat_field "$id" 9)" = 0 ] || continue
        if grep -Fxq "$id" "$SG_STATE/round/scan.active"; then continue; fi
        ident=$(cat_field "$id" 2)
        [ -n "$ident" ] || continue
        [ "$(n_get "$ident" backoff_until 0)" -le "$now" ] || continue
        [ "$(n_get "$ident" quarantine_until 0)" -le "$now" ] || continue
        [ "$(n_get "$ident" cooldown_until 0)" -le "$now" ] || continue
        best=""
        best_rank=99
        for t in $targets; do
            tmode=$(jq -r --arg t "$t" '.targets[$t].mode // .global.default_mode // "off"' "$SG_POLICY")
            [ "$tmode" = off ] && continue
            [ "$(classify_tier "$t" "$id")" = 1 ] || continue
            prof=$(cfg_get "$t" probe_profile fast)
            rk=$(profile_rank "$prof")
            [ "$rk" -le "$scan_max_rank" ] || continue
            if [ "$rk" -lt "$best_rank" ]; then
                best=$prof
                best_rank=$rk
            fi
        done
        [ -n "$best" ] || continue
        [ "$(node_score "$ident" "$best")" -gt 0 ] && continue
        printf '%s\t%s\t%s\n' "$id" "$ident" "$best" >> "$SG_STATE/round/scan.candidates"
    done
    [ -s "$SG_STATE/round/scan.candidates" ] || return 0
    cursor=$(sg_get "$SG_STATE/candidate_cursor" 0)
    line=$(awk -F "$TAB" -v c="$cursor" '$1 + 0 > c + 0 { print; exit }' "$SG_STATE/round/scan.candidates")
    if [ -z "$line" ]; then
        line=$(head -n 1 "$SG_STATE/round/scan.candidates")
    fi
    id=$(printf '%s' "$line" | cut -f1)
    ident=$(printf '%s' "$line" | cut -f2)
    prof=$(printf '%s' "$line" | cut -f3)
    [ -n "$id" ] || return 0
    sg_put "$SG_STATE/candidate_cursor" "$id"
    sg_put "$SG_STATE/last_candidate_scan" "$now"
    probe_fresh "$id" "$prof"
    sg_log "probe_candidate $id $prof rc=$PROBE_RC score=$PROBE_SCORE"
    return 0
}

# ---------------------------------------------------------------------------
# Phase 1: probe all enabled active targets and queue eligible actions
# ---------------------------------------------------------------------------
actions_file="$SG_STATE/round/actions.tsv"
: > "$actions_file"
for t in $targets; do
    cfg_mode=$(jq -r --arg t "$t" '.targets[$t].mode // .global.default_mode // "off"' "$SG_POLICY")
    [ "$cfg_mode" = off ] && continue
    actionable=0
    if { [ "$action" = auto ] || [ "$action" = plan ]; } && [ "$cfg_mode" = auto ]; then
        actionable=1
    fi
    kind=$(cfg_get "$t" kind rule)
    rule_id=$(cfg_get "$t" rule_id "$t")
    req_preset=$(cfg_get "$t" required_preset "")
    probe_profile=$(cfg_get "$t" probe_profile fast)
    light_profile=$(cfg_get "$t" light_probe_profile "")

    live_id=""
    live_ident=""
    expect=""
    forced_failover=0
    skip_target=0
    if [ "$kind" = rule ]; then
        rinfo=$(jq -r --arg id "$rule_id" '
            def en: if has("enabled") and .enabled != null then (.enabled | tostring) else "1" end;
            [ .[] | select((.id // "") == $id) ] as $r |
            if ($r | length) == 0 then "absent"
            elif ($r | length) > 1 then "duplicate"
            else
                [ (if (($r[0] | en) as $e | $e == "0" or $e == "false" or $e == "") then "0" else "1" end),
                  (($r[0].target_node_id // "") | tostring),
                  (($r[0].target_node_identity // "") | tostring),
                  (($r[0].source // "") | tostring),
                  (($r[0].preset // "") | tostring),
                  (($r[0].custom_b64 // "") | tostring) ] | join("\u001f")
            end' "$rules_json")
        case "$rinfo" in
            absent|duplicate)
                sg_log "target_${rinfo} $t" ; continue ;;
        esac
        IFS=$SEP read -r ren raw_id expect rsource rpreset rcustom <<EOF
$rinfo
EOF
        [ "$ren" = 1 ] || { sg_log "target_disabled $t"; continue; }
        upid=$(printf '%s' "$raw_id" | tr 'a-z' 'A-Z')
        case "$upid" in DIRECT|REJECT) sg_log "target_direct $t"; continue ;; esac
        if [ "$rsource" != builtin ]; then
            sg_log "target_non_native $t source=$rsource"; continue
        fi
        if [ -n "$req_preset" ] && { [ "$rpreset" != "$req_preset" ] || [ -n "$rcustom" ]; }; then
            sg_log "target_preset_drift $t"; continue
        fi
        live_id=$raw_id
    else
        def_cfg=$(dbus get ss_basic_shunt_default_node 2>/dev/null || true)
        def_cfg_id=$(dbus get ss_basic_shunt_default_node_identity 2>/dev/null || true)
        upid=$(printf '%s' "$def_cfg" | tr 'a-z' 'A-Z')
        case "$upid" in DIRECT|REJECT) sg_log "target_direct $t"; continue ;; esac
        if sg_uint "$def_cfg"; then
            live_id=$def_cfg
            expect=$def_cfg_id
        else
            cur=$(dbus get fss_node_current 2>/dev/null || true)
            cur_idn=$(dbus get fss_node_current_identity 2>/dev/null || true)
            if sg_uint "$cur"; then
                live_id=$cur
                expect=$cur_idn
            else
                sg_log "target_absent $t"; continue
            fi
        fi
    fi

    if ! sg_uint "$live_id"; then
        # A non-numeric target with an identity can still be reconciled.
        if [ -n "$expect" ]; then
            live_ident=""
        else
            sg_log "target_absent $t"; continue
        fi
    fi
    live_ident=$(cat_ident "$live_id")
    did_finalize_last=0
    finalize_pending "$t" "$live_id" "$live_ident"

    # ---- reconcile / drift ----
    if [ -n "$expect" ]; then
        if [ -n "$live_ident" ] && [ "$live_ident" = "$expect" ]; then
            : # consistent
        else
            resolved=$(cat_ident_by_id "$expect")
            if [ -n "$resolved" ] && [ "$(classify_tier "$t" "$resolved")" != 0 ]; then
                from_ident=$live_ident
                [ -n "$from_ident" ] || from_ident=$expect
                sg_log "drift_reconcile $t $live_id->$resolved"
                if [ "$actionable" = 1 ]; then
                    loaded=$(cat_field "$resolved" 10); [ -n "$loaded" ] || loaded=0
                    from_id_out=$live_id
                    [ -n "$from_id_out" ] || from_id_out="-"
                    printf '0\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \
                        reconcile "$t" "$from_id_out" "$from_ident" "$resolved" "$expect" \
                        "$loaded" 0 0 subscription_drift >> "$plan_all"
                else
                    sg_log "recommend $t reconcile $live_id->$resolved"
                fi
                continue
            fi
            if [ -z "$resolved" ] && [ -n "$live_ident" ] &&
                [ "$(classify_tier "$t" "$live_id")" != 0 ] &&
                printf '%s' "$expect" | grep -Eq '^[0-9a-fA-F]{6,12}$'; then
                # Legacy/truncated identity shadow with a still-valid numeric target.
                sg_log "drift_shadow_refresh $t $live_id"
                if [ "$actionable" = 1 ]; then
                    loaded=$(cat_field "$live_id" 10); [ -n "$loaded" ] || loaded=0
                    from_id_out=$live_id
                    [ -n "$from_id_out" ] || from_id_out="-"
                    printf '0\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \
                        reconcile "$t" "$from_id_out" "$live_ident" "$live_id" "$live_ident" \
                        "$loaded" 0 0 legacy_shadow >> "$plan_all"
                else
                    sg_log "recommend $t reconcile $live_id->$live_id"
                fi
                continue
            fi
            if [ -n "$resolved" ]; then
                sg_log "drift_out_of_pool $t $live_id->$resolved"
            else
                sg_log "drift_removed $t id=$live_id identity=$expect"
            fi
            forced_failover=1
        fi
    else
        if [ -z "$live_ident" ]; then
            sg_log "drift_removed $t id=$live_id"
            forced_failover=1
        else
            # Fill a missing identity shadow without touching routing.
            sg_log "drift_identity_fill $t $live_id"
            if [ "$actionable" = 1 ]; then
                loaded=$(cat_field "$live_id" 10); [ -n "$loaded" ] || loaded=0
                from_id_out=$live_id
                [ -n "$from_id_out" ] || from_id_out="-"
                printf '0\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \
                    reconcile "$t" "$from_id_out" "$live_ident" "$live_id" "$live_ident" \
                    "$loaded" 0 0 identity_shadow >> "$plan_all"
            else
                sg_log "recommend $t reconcile $live_id->$live_id"
            fi
            continue
        fi
    fi

    # ---- subscription node removed: immediate failover ----
    if [ "$forced_failover" = 1 ]; then
        qa_id=${live_id:--}
        qa_ident=${live_ident:-$expect}
        [ -n "$qa_ident" ] || qa_ident="-"
        printf '1\tfailover\t%s\t%s\t%s\t%s\t1\t-\n' "$t" "$qa_id" "$qa_ident" "$actionable" >> "$actions_file"
        continue
    fi

    # ---- probes on active node ----
    if [ "$(cat_field "$live_id" 8)" != 1 ]; then
        sg_log "skipped_unprobeable $t $live_id"
        continue
    fi

    # ---- manual switch vs recorded active ----
    recorded_id=$(tget "$t" active_id "")
    recorded_ident=$(tget "$t" active_identity "")
    if [ -z "$recorded_id" ] && [ -z "$recorded_ident" ]; then
        tput active_id "$live_id"
        tput active_identity "$live_ident"
        sg_log "manual_baseline $t $live_id"
    elif [ -n "$recorded_ident" ] && [ "$live_ident" != "$recorded_ident" ]; then
        sg_log "manual_switch $t $recorded_id->$live_id"
        tput active_id "$live_id"
        tput active_identity "$live_ident"
        tput fail_streak 0
        tput slow_streak 0
        tput healthy_ticks 0
        tput emergency_auto 0
        tput emergency_since 0
        tput last_switch "$now"
        tput switched_from "$recorded_id"
        tput night_last_switch "$now"
        tput repatriate_eff_after 0
        tput last_repatriate_epoch 0
        tput repatriate_last_attempt 0
    elif [ -n "$recorded_id" ] && [ "$recorded_id" != "$live_id" ] && { [ -z "$recorded_ident" ] || [ "$recorded_ident" != "$live_ident" ]; }; then
        sg_log "manual_switch $t $recorded_id->$live_id"
        tput active_id "$live_id"
        tput active_identity "$live_ident"
        tput fail_streak 0
        tput slow_streak 0
        tput healthy_ticks 0
        tput emergency_auto 0
        tput emergency_since 0
        tput last_switch "$now"
        tput switched_from "$recorded_id"
        tput night_last_switch "$now"
        tput repatriate_eff_after 0
        tput last_repatriate_epoch 0
        tput repatriate_last_attempt 0
    else
        tput active_id "$live_id"
        tput active_identity "$live_ident"
    fi

    emerg=$(tget "$t" emergency_auto 0)
    last_rep=$(tget "$t" last_repatriate_epoch 0)
    if [ "$emerg" = 0 ] && [ "$last_rep" -gt 0 ] && [ $((now - last_rep)) -ge "$repatriate_bounce_reset" ]; then
        tput repatriate_eff_after 0
        tput last_repatriate_epoch 0
    fi

    profile=$probe_profile
    is_light=0
    if [ "$tick" = light ] && [ -n "$light_profile" ] && [ "$light_profile" != "$probe_profile" ]; then
        if [ "$light_promote_on_slow" != 1 ] || [ "$(tget "$t" slow_streak 0)" -eq 0 ]; then
            profile=$light_profile
            is_light=1
        fi
    fi
    probe_cached "$live_id" "$profile" "$is_light"
    sg_hist "probe $t $live_id $profile rc=$PROBE_RC score=$PROBE_SCORE"
    case "$PROBE_RC" in
        2)
            sg_log "skipped_probe $t $live_id $profile"
            continue
            ;;
        0)
            # A lightweight pass never clears full-profile fail/slow streaks.
            if [ "$is_light" = 0 ]; then
                tput fail_streak 0
                tput slow_streak 0
                tput healthy_ticks "$(( $(tget "$t" healthy_ticks 0) + 1 ))"
            fi
            ;;
        3)
            if [ "$is_light" = 0 ]; then
                tput fail_streak 0
                tput slow_streak "$(( $(tget "$t" slow_streak 0) + 1 ))"
                tput healthy_ticks 0
            fi
            ;;
        1)
            tput fail_streak "$(( $(tget "$t" fail_streak 0) + 1 ))"
            if [ "$is_light" = 0 ]; then
                tput slow_streak 0
            fi
            tput healthy_ticks 0
            ;;
    esac

    fs=$(tget "$t" fail_streak 0)
    ss=$(tget "$t" slow_streak 0)
    ht=$(tget "$t" healthy_ticks 0)
    last_switch=$(tget "$t" last_switch 0)
    emerg=$(tget "$t" emergency_auto 0)
    emerg_since=$(tget "$t" emergency_since 0)
    night_last=$(tget "$t" night_last_switch 0)

    qa_id=${live_id:--}
    qa_ident=${live_ident:--}
    if [ "$fs" -ge "$(cfg_get "$t" fail_streak_need 2)" ] &&
        { [ "$last_switch" = 0 ] || [ $((now - last_switch)) -ge "$(cfg_get "$t" failover_cooldown_sec 600)" ]; }; then
        printf '1\tfailover\t%s\t%s\t%s\t%s\t0\t-\n' "$t" "$qa_id" "$qa_ident" "$actionable" >> "$actions_file"
    elif [ "$is_light" = 0 ]; then
        rep_base=$(cfg_get "$t" repatriate_after_sec 3600)
        rep_eff=$(tget "$t" repatriate_eff_after 0)
        [ "$rep_eff" -ge "$rep_base" ] || rep_eff=$rep_base
        rep_last=$(tget "$t" repatriate_last_attempt 0)
        rep_ready=0
        if [ "$rep_last" = 0 ] || [ $((now - rep_last)) -ge "$repatriate_retry_cd" ]; then
            rep_ready=1
        fi
        can_rep=0
        if [ "$emerg" = 1 ] && [ "$emerg_since" -gt 0 ] &&
            [ $((now - emerg_since)) -ge "$rep_eff" ] &&
            [ "$(classify_tier "$t" "$live_id")" != 1 ] &&
            [ "$rep_ready" = 1 ]; then
            can_rep=1
        fi
        can_upg=0
        if [ "$ss" -ge "$(cfg_get "$t" slow_streak_need 3)" ] &&
            { [ "$last_switch" = 0 ] || [ $((now - last_switch)) -ge "$(cfg_get "$t" upgrade_cooldown_sec 1800)" ]; }; then
            can_upg=1
        fi
        if [ "$can_rep" = 1 ]; then
            fb_act="-"
            [ "$can_upg" = 1 ] && fb_act=upgrade
            printf '2\trepatriate\t%s\t%s\t%s\t%s\t0\t%s\n' "$t" "$qa_id" "$qa_ident" "$actionable" "$fb_act" >> "$actions_file"
        elif [ "$can_upg" = 1 ]; then
            printf '3\tupgrade\t%s\t%s\t%s\t%s\t0\t-\n' "$t" "$qa_id" "$qa_ident" "$actionable" >> "$actions_file"
        elif [ "$night_on" = 1 ] && sg_list_has "$t" "$night_targets" &&
            sg_in_night_window && [ "$ht" -ge "$night_healthy" ] &&
            { [ "$last_switch" = 0 ] || [ $((now - last_switch)) -ge "$night_dwell" ]; } &&
            { [ "$night_last" = 0 ] || [ $((now - night_last)) -ge "$night_cd" ]; }; then
            printf '4\tnight_migrate\t%s\t%s\t%s\t%s\t0\t-\n' "$t" "$qa_id" "$qa_ident" "$actionable" >> "$actions_file"
        fi
    fi
done

# ---------------------------------------------------------------------------
# Phase 2: execute queued actions in strict priority order
# ---------------------------------------------------------------------------
if [ -s "$actions_file" ]; then
    LC_ALL=C sort -t "$TAB" -k1,1n -k3,3 "$actions_file" > "$SG_STATE/round/actions.sorted"
    while IFS=$TAB read -r a_prio a_act t a_id a_ident a_actionable a_force a_fb <&4; do
        [ -n "$t" ] || continue
        [ "$a_id" = "-" ] && a_id=""
        [ "$a_ident" = "-" ] && a_ident=""
        if ! budget_left; then
            sg_log "eval_budget_exhausted $t $a_act"
            break
        fi
        if attempt_action "$t" "$a_act" "$a_id" "$a_ident" "$a_actionable" "$a_force"; then
            :
        elif [ "$a_act" = repatriate ]; then
            tput repatriate_last_attempt "$now"
            if [ "$a_fb" = upgrade ] && budget_left; then
                attempt_action "$t" upgrade "$a_id" "$a_ident" "$a_actionable" 0 || :
            fi
        fi
    done 4< "$SG_STATE/round/actions.sorted"
fi

maybe_scan_candidate

# ---------------------------------------------------------------------------
# plan trimming and pending markers
# ---------------------------------------------------------------------------
if [ -s "$plan_all" ]; then
    LC_ALL=C sort -t "$TAB" -k1,1n -k3,3 "$plan_all" > "$SG_STATE/round/plan.sorted"
    default_key=$(jq -r '[.targets | to_entries[] | select(.value.kind == "default") | .key][0] // "default"' "$SG_POLICY")
    rule_targets_tsv() {
        jq -r --slurpfile pol "$SG_POLICY" '
            def en: if has("enabled") and .enabled != null then (.enabled | tostring) else "1" end;
            def on: (en as $e | $e != "0" and $e != "false" and $e != "");
            [ .[] | select(on) ] as $r |
            [ $pol[0].targets | to_entries[]
              | select((.value.kind // "rule") == "rule")
              | (.value.rule_id // .key) ] as $managed |
            ( $pol[0].targets | to_entries[]
              | select((.value.kind // "rule") == "rule")
              | .key as $t | (.value.rule_id // $t) as $rid
              | ($r | map(select(.id == $rid)) | .[0].target_node_id // empty) as $nid
              | select(($nid | tostring) | test("^[0-9]+$"))
              | [ $t, ($nid | tostring) ] | @tsv ),
            ( $r[]
              | . as $rule
              | select(($managed | index($rule.id)) == null)
              | ($rule.target_node_id // "") as $nid
              | select(($nid | tostring) | test("^[0-9]+$"))
              | [ ("__rule_" + ($rule.id | tostring)), ($nid | tostring) ] | @tsv )' "$rules_json" 2>/dev/null || true
    }
    make_target_ids() { # [plan]
        local pf=${1:-} def def_up cur_def
        {
            rule_targets_tsv
            def=$(dbus get ss_basic_shunt_default_node 2>/dev/null || true)
            def_up=$(printf '%s' "$def" | tr 'a-z' 'A-Z')
            case "$def_up" in
                DIRECT|REJECT) ;;
                *)
                    if sg_uint "$def"; then
                        printf '%s\t%s\n' "$default_key" "$def"
                    else
                        cur_def=$(dbus get fss_node_current 2>/dev/null || true)
                        sg_uint "$cur_def" && printf '%s\t%s\n' "$default_key" "$cur_def"
                    fi
                    ;;
            esac
        } > "$SG_STATE/round/target_ids.tsv"
        if [ -n "$pf" ] && [ -s "$pf" ]; then
            awk -F "$TAB" 'NR == FNR { to[$3] = $6; next } { id = ($1 in to) ? to[$1] : $2; if (id ~ /^[0-9]+$/) print id }'                 "$pf" "$SG_STATE/round/target_ids.tsv" | LC_ALL=C sort -u | wc -l | tr -d ' '
        else
            awk -F "$TAB" '$2 ~ /^[0-9]+$/ { print $2 }' "$SG_STATE/round/target_ids.tsv" | LC_ALL=C sort -u | wc -l | tr -d ' '
        fi
    }
    unloaded_count() {
        awk -F "$TAB" '($8 == 0 && !($2 == "reconcile" && $4 == $6)) { seen[$6] = 1 } END { n = 0; for (k in seen) n++; print n }' "$1"
    }
    trim_file="$SG_STATE/round/plan.trimmed"
    cp "$SG_STATE/round/plan.sorted" "$trim_file"
    while [ "$(make_target_ids "$trim_file")" -gt "$max_targets" ]; do
        drop=$(awk -F "$TAB" 'BEGIN { maxp = -1 } { v = $1 + 0; if (v > maxp) { maxp = v; line = NR } } END { if (line) print line }' "$trim_file")
        [ -n "$drop" ] || break
        dt=$(awk -F "$TAB" -v n="$drop" 'NR == n { print $2 " " $3 }' "$trim_file")
        awk -F "$TAB" -v n="$drop" 'NR != n' "$trim_file" > "$trim_file.tmp" && mv "$trim_file.tmp" "$trim_file"
        sg_log "plan_trimmed $dt max_active_targets=$max_targets"
    done
    while [ "$(unloaded_count "$trim_file")" -gt "$max_unloaded_per_batch" ]; do
        drop=$(awk -F "$TAB" 'BEGIN { maxp = -1; line = 0 } ($8 == 0 && !($2 == "reconcile" && $4 == $6)) { v = $1 + 0; if (v >= maxp) { maxp = v; line = NR } } END { if (line) print line }' "$trim_file")
        [ -n "$drop" ] || break
        dt=$(awk -F "$TAB" -v n="$drop" 'NR == n { print $2 " " $3 }' "$trim_file")
        awk -F "$TAB" -v n="$drop" 'NR != n' "$trim_file" > "$trim_file.tmp" && mv "$trim_file.tmp" "$trim_file"
        sg_log "plan_trimmed $dt max_unloaded_per_batch=$max_unloaded_per_batch"
    done
    cp "$trim_file" "$plan_file"
    if [ "$action" = auto ]; then
        while IFS=$TAB read -r prio act t from_id from_ident to_id to_ident to_loaded score_cand score_cur reason; do
            [ -n "$t" ] || continue
            sg_put "$(tstate_dir "$t")/pending" "$(printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s' "$act" "$from_id" "$from_ident" "$to_id" "$to_ident" "$to_loaded" "$now" "$reason")"
        done < "$plan_file"
    fi
fi
exit 0
