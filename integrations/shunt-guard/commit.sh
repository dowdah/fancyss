#!/bin/sh
# Transactional commit for a merged policy_eval plan.
# Locks fancyss, verifies preconditions/stamp, backs up all 8 DBus keys, writes
# once, calls one start_shunt_hot, verifies, and rolls back completely on failure.
# Exit codes: 0 committed, 1 failed and rolled back, 2 skipped (no writes), 3 rc=2 deferred + rolled back.
set -eu
set -o pipefail
umask 077
case "$0" in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/lib.sh"

plan_in=${1:-}
[ -n "$plan_in" ] && [ -s "$plan_in" ] || exit 0
mkdir -p "$SG_STATE"
round="$SG_STATE/round"
mkdir -p "$round"
TAB=$(printf '\t')
SEP=$(printf '\037')

DEFAULT_KEYS="ss_basic_shunt_rules ss_basic_shunt_custom_presets ss_basic_shunt_default_node ss_basic_shunt_default_node_identity fss_node_current fss_node_current_identity ssconf_basic_node ss_basic_shunt_rule_ts"
mem_loaded=$(sg_policy '.global.mem_loaded_min_kib // 24576')
mem_spawn=$(sg_policy '.global.mem_spawn_min_kib // 49152')
mem_unloaded_commit=$(sg_policy '.global.mem_unloaded_commit_min_kib // 65536')
max_targets=$(sg_policy '.global.max_active_targets // 8')
cold_fallback=$(sg_policy '.global.allow_cold_fallback // "never"')
quarantine_sec=$(sg_policy '.global.quarantine_sec // 1800')

# ---- 1. filter plan to actionable, valid lines ----
plan_ready="$round/commit.plan"
: > "$plan_ready"
while IFS=$TAB read -r prio act t from_id from_ident to_id to_ident to_loaded sc sc_cur reason; do
    [ -n "$t" ] || continue
    case "$act" in reconcile|failover|repatriate|upgrade|night_migrate) ;; *) sg_log "commit_skip_action $t $act"; continue ;; esac
    jq -e --arg t "$t" '.targets[$t] != null' "$SG_POLICY" >/dev/null 2>&1 || { sg_log "commit_skip_unknown_target $t"; continue; }
    mode=$(jq -r --arg t "$t" '.targets[$t].mode // .global.default_mode // "off"' "$SG_POLICY")
    [ "$mode" = auto ] || { sg_log "commit_skip_mode $t $mode"; continue; }
    sg_uint "$to_id" || { sg_log "commit_skip_invalid_ids $t"; continue; }
    if [ "$act" = reconcile ]; then
        { [ "$from_id" = "-" ] || sg_uint "$from_id"; } || { sg_log "commit_skip_invalid_ids $t"; continue; }
    else
        sg_uint "$from_id" || { sg_log "commit_skip_invalid_ids $t"; continue; }
    fi
    [ -n "$to_ident" ] || { sg_log "commit_skip_no_identity $t"; continue; }
    if [ "$from_id" = "$to_id" ] && [ "$act" != reconcile ]; then
        sg_log "commit_skip_same_node $t"; continue
    fi
    if [ ! -s "$SG_STATE/catalog.json" ]; then
        sg_log "commit_skip_catalog $t"; continue
    fi
    cinfo=$(jq -r --arg id "$to_id" '
        [ .nodes[] | select(.id == $id) | [.identity, (if .probeable then "1" else "0" end), (if .excluded then "1" else "0" end)] | join("\u001f") ][0] // ""' \
        "$SG_STATE/catalog.json" 2>/dev/null || true)
    IFS=$SEP read -r cident cprobe cexcl <<EOF
$cinfo
EOF
    if [ "$cident" != "$to_ident" ] || [ "$cprobe" != 1 ] || [ "$cexcl" != 0 ]; then
        sg_log "commit_skip_candidate $t $to_id"
        continue
    fi
    node_order=",$(dbus get fss_node_order 2>/dev/null || true),"
    case "$node_order" in
        *",$to_id,"*) ;;
        *) sg_log "commit_skip_not_in_order $t $to_id"; continue ;;
    esac
    if awk -F "$TAB" -v t="$t" '$3 == t { found = 1 } END { exit !found }' "$plan_ready"; then
        sg_log "commit_skip_duplicate_target $t"
        continue
    fi
    printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \
        "$prio" "$act" "$t" "$from_id" "$from_ident" "$to_id" "$to_ident" "$to_loaded" "$sc" "$sc_cur" "$reason" >> "$plan_ready"
done < "$plan_in"
[ -s "$plan_ready" ] || exit 0

tx="$SG_STATE/tx.$$"
mkdir -p "$tx/bak"

# ---- 2. TOCTOU stamp before and after lock ----
stamp_keys() {
    {
        for k in fss_node_order ss_basic_shunt_rules ss_basic_shunt_default_node fss_node_current; do
            printf '%s=' "$k"
            dbus get "$k" 2>/dev/null || :
            printf '\n'
        done
        for id in $(awk -F "$TAB" '{ print $4; print $6 }' "$1" | LC_ALL=C sort -u); do
            case "$id" in ''|*[!0-9]*) continue ;; esac
            printf 'fss_node_%s=' "$id"
            dbus get "fss_node_$id" 2>/dev/null || :
            printf '\n'
        done
    } | sha256sum | cut -d' ' -f1
}
stamp_pre=$(stamp_keys "$plan_ready")

skip() { # code message
    sg_log "commit_skip_$1"
    rm -rf "$tx"
    exit "${2:-2}"
}

case "$SG_LOCK" in */*) lock_dir=${SG_LOCK%/*} ;; *) lock_dir=. ;; esac
[ -d "$lock_dir" ] && [ -w "$lock_dir" ] || skip lock_unavailable
if [ -e "$SG_LOCK" ] && [ ! -w "$SG_LOCK" ]; then skip lock_unavailable; fi
exec 5>"$SG_LOCK"
flock -n 5 || skip busy

[ ! -e "$SG_STATE/hold" ] && [ ! -e "$SG_LEGACY_STATE/hold" ] || skip precondition_hold
[ "$(dbus get ss_basic_enable 2>/dev/null || true)" = 1 ] || skip precondition_disabled
[ "$(dbus get ss_basic_mode 2>/dev/null || true)" = 7 ] || skip precondition_mode
[ "$(dbus get ss_basic_shunt_hot_reload 2>/dev/null || true)" = 1 ] || skip precondition_hot_reload
if [ "$(dbus get ss_failover_enable 2>/dev/null || true)" = 1 ]; then
    sg_log "native_failover_conflict"
    rm -rf "$tx"
    exit 2
fi
[ -z "$(dbus get fss_node_postsave_ids 2>/dev/null || true)" ] || skip precondition_postsave
sg_version_ok || skip precondition_version
[ ! -e "$SG_PENDING_FILE" ] && [ -s "$SG_HOT_STATE/applied" ] || skip precondition_pending
[ ! -e "$SG_WEBTEST_LOCK" ] || skip precondition_webtest
stamp_post=$(stamp_keys "$plan_ready")
[ "$stamp_pre" = "$stamp_post" ] || skip precondition_changed

live() {
    xapi-tool routing-list-rule --server "$SG_XAPI_SERVER" 2>/dev/null | jq -e --slurpfile c "$SG_XRAY" '
        .rules == ($c[0].routing.rules | map({ rule_tag: (.ruleTag // ""), tag: .outboundTag }))' >/dev/null 2>&1
}
live || skip precondition_live_drift

# ---- 3. decode rules and build changes ----
old_rules_b64=$(dbus get ss_basic_shunt_rules 2>/dev/null || true)
[ -n "$old_rules_b64" ] || skip precondition_rules_missing
printf '%s' "$old_rules_b64" | base64 -d > "$tx/rules.before.json" 2>/dev/null || skip precondition_rules_decode
jq -e 'type == "array"' "$tx/rules.before.json" >/dev/null 2>&1 || skip precondition_rules_format

jq -Rs 'split("\n") | map(select(length > 0) | split("\t") |
    { priority: .[0], action: .[1], target: .[2], from_id: .[3], from_ident: .[4],
      to_id: .[5], to_ident: .[6], to_loaded: .[7], score_cand: .[8], score_cur: .[9], reason: .[10] })' \
    "$plan_ready" > "$tx/plan.json"

jq -c --slurpfile plan "$tx/plan.json" '
    . as $pol |
    [ $plan[0][] | . as $p | ($pol.targets[$p.target]) as $c |
      select(($c.kind // "rule") == "rule") |
      { action: $p.action, target: $p.target, rule_id: ($c.rule_id // $p.target),
        from_id: (if $p.from_id == "-" then "" else $p.from_id end),
        to_id: $p.to_id, to_ident: $p.to_ident } ]' \
    "$SG_POLICY" > "$tx/changes.json"

# default target line (if any)
def_line=""
def_action=""
def_target=""
def_from=""
def_to=""
def_to_ident=""
while IFS=$TAB read -r p_prio p_act p_t p_from p_from_ident p_to p_to_ident p_to_loaded p_sc p_scur p_reason; do
    [ -n "$p_t" ] || continue
    k=$(jq -r --arg t "$p_t" '.targets[$t].kind // "rule"' "$SG_POLICY")
    if [ "$k" = default ]; then
        def_line="1"
        def_action=$p_act
        def_target=$p_t
        def_from=$p_from
        def_to=$p_to
        def_to_ident=$p_to_ident
        break
    fi
done < "$plan_ready"

# rule targets must be native builtin and point at from_id
jq -e --slurpfile ch "$tx/changes.json" --slurpfile pol "$SG_POLICY" '
    def en: if has("enabled") and .enabled != null then (.enabled | tostring) else "1" end;
    . as $rules |
    all($ch[0][]; . as $c |
        ($rules | map(select(.id == $c.rule_id))) as $m |
        ($m | length) == 1 and
        (($m[0] | en) as $e | $e != "0" and $e != "false" and $e != "") and
        ($m[0].source // "") == "builtin" and
        (($m[0].target_node_id // "") | tostring) == $c.from_id and
        (($pol[0].targets[$c.target].required_preset // "") as $rp |
            if $rp == "" then true
            else (($m[0].preset // "") == $rp and (($m[0].custom_b64 // "") == "")) end)
    )' "$tx/rules.before.json" >/dev/null 2>&1 || skip precondition_rule_changed

if [ -n "$def_line" ]; then
    def_cfg=$(dbus get ss_basic_shunt_default_node 2>/dev/null || true)
    def_cur=$(dbus get fss_node_current 2>/dev/null || true)
    if [ "$def_cfg" = "$def_from" ]; then
        :
    elif [ -z "$def_cfg" ] && [ "$def_cur" = "$def_from" ]; then
        :
    else
        skip precondition_default_changed
    fi
fi

# cardinality: active distinct proxy targets after the change
count_active() {
    {
        if jq -e 'length > 0' "$tx/changes.json" >/dev/null 2>&1; then
            jq -r 'def en: if has("enabled") and .enabled != null then (.enabled | tostring) else "1" end;
                .[] | select((en as $e | $e != "0" and $e != "false" and $e != "")) | (.target_node_id // "") | tostring | select(test("^[0-9]+$"))' "$tx/rules.after.json"
        else
            jq -r 'def en: if has("enabled") and .enabled != null then (.enabled | tostring) else "1" end;
                .[] | select((en as $e | $e != "0" and $e != "false" and $e != "")) | (.target_node_id // "") | tostring | select(test("^[0-9]+$"))' "$tx/rules.before.json"
        fi
        if [ -n "$def_line" ]; then
            echo "$def_to"
        else
            def_val=$(dbus get ss_basic_shunt_default_node 2>/dev/null || true)
            def_up=$(printf '%s' "$def_val" | tr 'a-z' 'A-Z')
            case "$def_up" in
                DIRECT|REJECT) ;;
                *)
                    if sg_uint "$def_val"; then
                        echo "$def_val"
                    else
                        cur_val=$(dbus get fss_node_current 2>/dev/null || true)
                        sg_uint "$cur_val" && echo "$cur_val"
                    fi
                    ;;
            esac
        fi
    } | awk '/^[0-9]+$/' | LC_ALL=C sort -u | wc -l | tr -d ' '
}

# build rules.after (only .target_node_id/.target_node_identity change)
has_rule_changes=0
if jq -e 'length > 0' "$tx/changes.json" >/dev/null 2>&1; then
    has_rule_changes=1
    jq --slurpfile ch "$tx/changes.json" '
        reduce $ch[0][] as $c (.;
            map(if .id == $c.rule_id then .target_node_id = $c.to_id | .target_node_identity = $c.to_ident else . end))
        ' "$tx/rules.before.json" > "$tx/rules.after.json" || skip precondition_build_rules
    jq -e --slurpfile before "$tx/rules.before.json" '
        map(del(.target_node_id, .target_node_identity)) ==
        ($before[0] | map(del(.target_node_id, .target_node_identity)))' \
        "$tx/rules.after.json" >/dev/null 2>&1 || skip precondition_rules_mutation
    jq -e --slurpfile ch "$tx/changes.json" '
        . as $rules |
        all($ch[0][]; . as $c |
            any($rules[]; .id == $c.rule_id and
                ((.target_node_id | tostring) == $c.to_id) and
                ((.target_node_identity // "") == $c.to_ident)))' \
        "$tx/rules.after.json" >/dev/null 2>&1 || skip precondition_rules_apply
else
    cp "$tx/rules.before.json" "$tx/rules.after.json"
fi
if [ "$has_rule_changes" = 1 ]; then
    new_rules_b64=$(jq -c . "$tx/rules.after.json" | base64 | tr -d '\n')
else
    new_rules_b64=$old_rules_b64
fi

active_after=$(count_active)
[ "$active_after" -le "$max_targets" ] || skip precondition_max_targets

# invariants baseline (must already hold) and direct-rule check
check_invariants() { # rules.json xray.json
    local rj=$1 cf=$2 rid present a b
    for rid in $(jq -r '.invariants.direct_rules_must_stay_direct // [] | .[]' "$SG_POLICY"); do
        present=$(jq -r --arg id "$rid" '[.[] | select(.id == $id)] | length' "$rj" 2>/dev/null || echo 0)
        if [ "$present" -gt 0 ]; then
            jq -e --arg id "$rid" 'all(.[] | select(.id == $id); ((.target_node_id // "") | ascii_upcase) == "DIRECT")' "$rj" >/dev/null 2>&1 || return 1
        fi
    done
    jq -r '.invariants.rule_order_must_precede // [] | .[] | @tsv' "$SG_POLICY" | while IFS=$TAB read -r a b; do
        [ -n "$a" ] || continue
        jq -e --arg a "$a" --arg b "$b" '
            ([.routing.rules[]? | .ruleTag // ""]) as $tags |
            ($tags | index($a)) as $ia | ($tags | index($b)) as $ib |
            if $ia == null or $ib == null then true else $ia < $ib end' "$cf" >/dev/null 2>&1 || exit 1
    done
}
check_invariants "$tx/rules.before.json" "$SG_XRAY" || skip precondition_invariant

# memory gate: unloaded destination requires the stricter cushion
mem_req=$mem_loaded
is_loaded() {
    jq -e --arg t "proxy$1" 'any(.outbounds[]?; .tag == $t and .protocol == "socks" and .settings.servers[0].address == "127.0.0.1")' "$SG_XRAY" >/dev/null 2>&1
}
for id in $(awk -F "$TAB" '{ print $6 }' "$plan_ready" | LC_ALL=C sort -u); do
    is_loaded "$id" || mem_req=$mem_unloaded_commit
done
[ "$(sg_mem_avail)" -ge "$mem_req" ] || skip precondition_memory

# ---- 4. backup 8 keys, unmanaged rule hash, xray pid ----
for k in $DEFAULT_KEYS; do
    v=$(dbus get "$k" 2>/dev/null || true)
    printf '%s' "$v" > "$tx/bak/$k"
done
pid_before=$(pidof xray 2>/dev/null || true)
tags_json=$(
    {
        if [ "$has_rule_changes" = 1 ]; then
            jq -r '.[] | "fss_\(.rule_id)_domain", "fss_\(.rule_id)_ip"' "$tx/changes.json"
        fi
        if [ -n "$def_line" ]; then
            printf '%s\n' fss_default fss_socks_in fss_internal_proxy_site fss_internal_proxy_cidr fss_status_probe fss_dns_udp_relay
        fi
    } | awk 'NF' | jq -R -s 'split("\n") | map(select(length > 0))'
)
# ss_shunt_hot_reload.sh re-emits every fss_*_domain / fss_*_ip / fss_default
# rule on each hot reload, so raw rule JSON (domain/ip payloads, key order,
# formatting) legitimately differs from the cold-start copy. Verify the routing
# contract instead: the ordered list of unmanaged (ruleTag, outboundTag) pairs.
other_norm() { # xray.json -> one normalized JSON pair per line
    jq -c --argjson tags "$tags_json" '
        .routing.rules[]?
        | select((.ruleTag // "") as $t | ($tags | index($t)) == null)
        | [(.ruleTag // ""), (.outboundTag // "")]' "$1"
}
other_norm_hash() { # config output_file -> sha256 of normalized pairs
    other_norm "$1" > "$2"
    sha256sum "$2" | cut -d' ' -f1
}
before_hash=$(other_norm_hash "$SG_XRAY" "$tx/other.before" 2>/dev/null) || before_hash="unavailable"

restore_all() {
    local k cur bak
    for k in $DEFAULT_KEYS; do
        cur=$(dbus get "$k" 2>/dev/null || true)
        bak=$(cat "$tx/bak/$k" 2>/dev/null || true)
        [ "$cur" = "$bak" ] || sg_restore_key "$k" "$bak"
    done
}

summary=$(awk -F "$TAB" '{ printf "%s%s:%s->%s", (n++ ? "," : ""), $3, $4, $6 }' "$plan_ready")

apply() {
    FSS_CONFIG_FORM_LOCK=1 /bin/sh "$SG_SS_CONFIG" start_shunt_hot 5>&- 7>&- </dev/null >/dev/null 2>&1
}

# Short-term quarantine for failed switch destinations so policy_eval does not
# retry the same failing candidate every tick.
quarantine_failed() {
    local qnow quntil p_prio p_act p_t p_from p_from_ident p_to p_to_ident p_rest dir old
    qnow=$(sg_clock)
    quntil=$((qnow + quarantine_sec))
    while IFS=$TAB read -r p_prio p_act p_t p_from p_from_ident p_to p_to_ident p_rest; do
        [ "$p_act" = reconcile ] && continue
        [ -n "$p_to_ident" ] || continue
        dir="$SG_STATE/nodes/$(sg_safe_key "$p_to_ident")"
        mkdir -p "$dir"
        old=$(sg_get "$dir/quarantine_until" 0)
        [ "$old" -ge "$quntil" ] && continue
        printf '%s\n' "$quntil" > "$dir/quarantine_until"
        sg_log "failed_candidate_quarantined $p_to $p_to_ident until=$quntil"
    done < "$plan_ready"
}

dirty=0
rollback() {
    trap - EXIT HUP INT TERM
    if [ "$dirty" = 1 ]; then
        restore_all
        dirty=0
        if apply && live; then
            sg_log "rolled_back $summary"
        else
            sg_log "rollback_check_required $summary"
        fi
    fi
    rm -rf "$tx"
}
trap rollback EXIT
trap 'exit 1' HUP INT TERM

# ---- 5. single transactional write + single hot reload ----
dirty=1
if [ "$has_rule_changes" = 1 ]; then
    dbus set "ss_basic_shunt_rules=$new_rules_b64"
fi
if [ -n "$def_line" ]; then
    dbus set "ss_basic_shunt_default_node=$def_to"
    dbus set "ss_basic_shunt_default_node_identity=$def_to_ident"
    dbus set "fss_node_current=$def_to"
    dbus set "fss_node_current_identity=$def_to_ident"
    dbus set "ssconf_basic_node=$def_to"
fi
dbus set "ss_basic_shunt_rule_ts=$(sg_now_ms)"

arc=0
apply || arc=$?
if [ "$arc" = 2 ]; then
    sg_log "hot_reload_deferred_rc2 $summary"
    rollback
    exit 3
elif [ "$arc" != 0 ]; then
    quarantine_failed
    sg_log "failed_apply rc=$arc $summary"
    rollback
    exit 1
fi

# ---- 6. verification ----
vreason=""
verify_fail() { vreason=$1; }
live || verify_fail live_mismatch
# A malformed post-apply config must still reach the failure branch so the
# diagnostic is saved and rollback runs instead of aborting under set -e.
after_hash=$(other_norm_hash "$SG_XRAY" "$tx/other.after" 2>/dev/null) || after_hash="unavailable"
[ -n "$vreason" ] || { [ "$after_hash" = "$before_hash" ] || verify_fail unmanaged_rules_changed; }
if [ -z "$vreason" ] && [ "$cold_fallback" = never ]; then
    [ "$(pidof xray 2>/dev/null || true)" = "$pid_before" ] || verify_fail xray_pid_changed
fi
if [ -z "$vreason" ] && [ "$has_rule_changes" = 1 ]; then
    for rid in $(jq -r '.[].rule_id' "$tx/changes.json"); do
        to=$(jq -r --arg r "$rid" '.[] | select(.rule_id == $r) | .to_id' "$tx/changes.json" | head -n 1)
        jq -e --arg rid "$rid" --arg o "proxy$to" '
            [ .routing.rules[]? | select((.ruleTag // "") | test("^fss_" + $rid + "_(domain|ip)$")) ] as $rs |
            ($rs | length) > 0 and all($rs[]; .outboundTag == $o)' "$SG_XRAY" >/dev/null 2>&1 ||
            verify_fail "rule_outbound_$rid"
    done
fi
if [ -z "$vreason" ] && [ -n "$def_line" ]; then
    jq -e --arg o "proxy$def_to" '
        ([.routing.rules[]? | select((.ruleTag // "") == "fss_default")]) as $d |
        ([.routing.rules[]? | select((.ruleTag // "") == "fss_socks_in")]) as $s |
        ($d | length) == 1 and $d[0].outboundTag == $o and
        ($s | length) == 1 and $s[0].outboundTag == $o and
        all(.routing.rules[]? | select((.ruleTag // "") as $t |
            ["fss_internal_proxy_site","fss_internal_proxy_cidr","fss_status_probe","fss_dns_udp_relay"] | index($t) != null);
            .outboundTag == $o)' "$SG_XRAY" >/dev/null 2>&1 || verify_fail default_outbound
fi
if [ -z "$vreason" ]; then
    check_invariants "$tx/rules.after.json" "$SG_XRAY" || verify_fail invariant_after
fi
if [ -z "$vreason" ]; then
    [ "$(dbus get ss_basic_shunt_rules 2>/dev/null || true)" = "$new_rules_b64" ] || verify_fail dbus_rules_readback
fi
if [ -z "$vreason" ] && [ -n "$def_line" ]; then
    for pair in "ss_basic_shunt_default_node=$def_to" "ss_basic_shunt_default_node_identity=$def_to_ident" \
                "fss_node_current=$def_to" "fss_node_current_identity=$def_to_ident" "ssconf_basic_node=$def_to"; do
        [ "$(dbus get "${pair%%=*}" 2>/dev/null || true)" = "${pair#*=}" ] || { verify_fail "dbus_default_readback_${pair%%=*}"; break; }
    done
fi
if [ -z "$vreason" ]; then
    for id in $(awk -F "$TAB" '($2 != "reconcile" || $4 != $6) { print $6 }' "$plan_ready" | LC_ALL=C sort -u); do
        qrc=0
        "$SG_PROBE_RUNNER" "$id" fast 5>&- >/dev/null 2>&1 || qrc=$?
        if [ "$qrc" != 0 ] && [ "$qrc" != 3 ]; then
            sleep 2
            qrc=0
            "$SG_PROBE_RUNNER" "$id" fast 5>&- >/dev/null 2>&1 || qrc=$?
        fi
        if [ "$qrc" = 2 ]; then
            # Resource/config skip is not proof of failure; keep the verified hot reload.
            sg_log "failed_verify_probe_skipped $id rc=2"
        elif [ "$qrc" != 0 ] && [ "$qrc" != 3 ]; then
            verify_fail "loopback_probe_${id}_${qrc}"
            break
        fi
    done
fi

# Local verification mismatches (unmanaged rule drift, live mismatch, xray PID,
# invariants, DBus readback) do not prove the candidate node is unhealthy.
# Only failures tied to the candidate's own routing or probe behavior quarantine.
candidate_verification_failure() {
    case "$1" in
        rule_outbound_*|default_outbound|loopback_probe_*) return 0 ;;
        *) return 1 ;;
    esac
}

# Bounded, secret-free diagnostic for the last failed verification. Records
# only normalized (ruleTag, outboundTag) pairs and counts, never xray
# outbounds, node configs, or credentials.
save_verify_diff() {
    local reason=$1 out="$SG_STATE/last_verify_diff" tmp rm_f ad_f
    tmp="$out.tmp.$$"
    rm_f="$tx/diff.removed"
    ad_f="$tx/diff.added"
    : > "$rm_f" 2>/dev/null || true
    : > "$ad_f" 2>/dev/null || true
    if [ -f "$tx/other.before" ] && [ -f "$tx/other.after" ]; then
        awk 'FILENAME == ARGV[1] { avail[$0]++; next }
             { if (avail[$0] > 0) { avail[$0]--; next } print }' \
            "$tx/other.after" "$tx/other.before" > "$rm_f" 2>/dev/null || true
        awk 'FILENAME == ARGV[1] { avail[$0]++; next }
             { if (avail[$0] > 0) { avail[$0]--; next } print }' \
            "$tx/other.before" "$tx/other.after" > "$ad_f" 2>/dev/null || true
    fi
    {
        printf 'time=%s\n' "$(date '+%Y-%m-%d %H:%M:%S')"
        printf 'reason=%s\n' "$reason"
        printf 'summary=%s\n' "$summary"
        printf 'before_hash=%s\n' "$before_hash"
        printf 'after_hash=%s\n' "${after_hash:-}"
        printf 'before_count=%s\n' "$(wc -l < "$tx/other.before" 2>/dev/null | tr -d ' ' || true)"
        printf 'after_count=%s\n' "$(wc -l < "$tx/other.after" 2>/dev/null | tr -d ' ' || true)"
        if [ "$before_hash" != "${after_hash:-}" ] && [ ! -s "$rm_f" ] && [ ! -s "$ad_f" ]; then
            printf 'order_changed=1\n'
        fi
        if [ -s "$rm_f" ]; then
            printf '%s\n' '--- removed_or_changed (before) ---'
            head -n 40 "$rm_f" 2>/dev/null || true
        fi
        if [ -s "$ad_f" ]; then
            printf '%s\n' '--- added_or_changed (after) ---'
            head -n 40 "$ad_f" 2>/dev/null || true
        fi
        if [ -n "$tags_json" ] && [ "$tags_json" != "[]" ] && [ -f "$SG_XRAY" ]; then
            printf '%s\n' '--- checked_rules_actual ---'
            jq -c --argjson tags "$tags_json" '
                .routing.rules[]?
                | select((.ruleTag // "") as $t | ($tags | index($t)) != null)
                | [(.ruleTag // ""), (.outboundTag // "")]' "$SG_XRAY" 2>/dev/null | head -n 40 || true
        fi
    } 2>/dev/null | head -n 120 > "$tmp" || true
    mv -f "$tmp" "$out" 2>/dev/null || rm -f "$tmp" 2>/dev/null || true
}

if [ -n "$vreason" ]; then
    save_verify_diff "$vreason"
    if candidate_verification_failure "$vreason"; then quarantine_failed; fi
    sg_log "failed_verify $vreason $summary"
    rollback
    exit 1
fi

dirty=0
trap - EXIT HUP INT TERM
rm -rf "$tx"
sg_log "committed $summary"
exit 0
