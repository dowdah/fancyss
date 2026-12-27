#!/bin/sh
# Run on a 3.6.8 router under the local watchdog or authenticated SSH. No node secrets leave it.
set -eu
set -o pipefail
umask 077
export PATH=/bin:/usr/bin:/usr/sbin:/sbin:/koolshare/bin
cfg=/koolshare/ss/xray.json
state=/var/run/fancyss-shunt-hot
key=ss_basic_shunt_rules
pkey=ss_basic_shunt_custom_presets
preset_id=custom_gcloud_iap
preset_label="GCloud IAP"
preset_desc="Google Cloud IAP 隧道与 Compute API"
api=127.0.0.1:10085
domains='tunnel.cloudproxy.app mtls.tunnel.cloudproxy.app compute.googleapis.com iap.googleapis.com'
body=$(printf 'full:%s\n' $domains | base64 | tr -d '\n')
fail(){ echo "$1" >&2; exit 1; }
route(){
    xapi-tool routing-test-route --server "$api" --domain "$1" --inbound-tag tproxy-in | jq -er '.outbound_tag'
}
live(){
    xapi-tool routing-list-rule --server "$api" | jq -e --slurpfile c "$cfg" '
      .rules==($c[0].routing.rules|map({rule_tag:(.ruleTag//""),tag:.outboundTag}))' >/dev/null
}
active(){
    jq -er '[.routing.rules[]|select(.ruleTag=="fss_gcloud_iap_domain")]|select(length==1)|.[0].outboundTag' "$cfg"
}
valid(){
    case "$1" in ''|0*|*[!0-9]*) return 1;; esac
    case ",$(dbus get fss_node_order)," in *",$1,"*) return 0;; *) return 1;; esac
}
stamp(){
    valid "$1" && valid "$2" || return 1
    { dbus get "fss_node_$1"; dbus get "fss_node_$2"; } | sha256sum | cut -d' ' -f1
}
node_identity(){
    if [ -r /koolshare/scripts/ss_node_common.sh ]; then
        ( set +eu; . /koolshare/scripts/ss_node_common.sh >/dev/null 2>&1 && fss_get_node_identity_by_id "$1" 2>/dev/null ) || true
    fi
}
is_loaded(){
    jq -e --arg t "proxy$1" 'any(.outbounds[]; .tag==$t and .protocol=="socks" and .settings.servers[0].address=="127.0.0.1")' "$cfg" >/dev/null 2>&1
}
presets_json(){
    local raw
    raw=$(dbus get "$pkey")
    if [ -z "$raw" ]; then
        echo '[]'
        return 0
    fi
    printf '%s' "$raw" | base64 -d
}
preset_ok(){
    presets_json | jq -e --arg id "$preset_id" --arg body "$body" '
      type=="array" and
      ([.[] | select(.id==$id)] as $p |
        ($p | length)==1 and
        $p[0].policy=="proxy" and
        $p[0].domain_b64==$body and
        (($p[0].ip_b64 // "")==""))' >/dev/null
}
rule_ok(){
    dbus get "$key" | base64 -d | jq -e --arg pid "$preset_id" '
      type=="array" and
      ([.[] | select(.id=="gcloud_iap")] as $r |
        ($r | length)==1 and
        $r[0].source=="builtin" and
        $r[0].preset==$pid and
        $r[0].enabled=="1" and
        (($r[0].custom_b64 // "")==""))' >/dev/null
}
base(){
    [ "$(dbus get ss_basic_version_local):$(dbus get ss_basic_mode):$(dbus get ss_basic_shunt_hot_reload)" = 3.6.8:7:1 ] || fail incompatible
    [ ! -e "$state/pending" ] && [ -s "$state/applied" ] || fail pending
    live || fail live_drift
}
check(){
    [ "$(active)" = "proxy$1" ] || return 1
    for d in $domains;do [ "$(route "$d")" = "proxy$1" ] || return 1; done
}
edit_presets(){
    jq -cer --arg action "$1" --arg id "$preset_id" --arg label "$preset_label" \
      --arg desc "$preset_desc" --arg body "$body" '
      select(type=="array") |
      if $action=="remove" then
        map(select(.id!=$id))
      elif $action=="upsert" then
        {id:$id,label:$label,policy:"proxy",description:$desc,domain_b64:$body,ip_b64:""} as $item |
        if any(.[]; .id==$id) then
          map(if .id==$id then $item else . end)
        else
          . + [$item]
        end
      else error("invalid preset action") end | @base64'
}
# Limit the transaction to a managed rule backed by custom_gcloud_iap. Keep every other rule untouched.
edit(){
    jq -cer --arg body "$body" --arg pid "$preset_id" --arg label "$preset_label" \
      --arg target "$1" --arg from "$2" --arg ident "${3:-}" '
      def ours: .id=="gcloud_iap";
      def is_legacy: .source=="custom" and .enabled=="1" and .custom_b64==$body;
      def is_native: .source=="builtin" and .enabled=="1" and .preset==$pid and ((.custom_b64 // "")=="");
      def original: map(select(ours|not));
      select(type=="array" and ([.[]|select(.id=="google_ai")]|length)==1) |
      [ .[]|select(ours) ] as $found |
      select(
        if $from=="new" then ($found|length)==0
        elif $from=="migrate" then ($found|length)==1 and ($found[0]|(is_legacy or is_native))
        elif $target=="remove" then ($found|length)==1 and ($found[0]|(is_legacy or is_native))
        else ($found|length)==1 and ($found[0]|is_native) and $found[0].target_node_id==$from
        end
      ) |
      if $target=="remove" then original
      elif $from=="new" then
        [ .[] | if .id=="google_ai" then
          {id:"gcloud_iap",source:"builtin",enabled:"1",preset:$pid,remark:$label,
           custom_b64:"",target_node_id:$target,target_node_identity:$ident}, .
          else . end ]
      elif $from=="migrate" then
        [ .[] | if ours then
          {id:"gcloud_iap",source:"builtin",enabled:"1",preset:$pid,remark:$label,
           custom_b64:"",
           target_node_id:(if $target=="" then .target_node_id else $target end),
           target_node_identity:$ident}
          else . end ]
      else
        [ .[] | if ours then
          .target_node_id=$target | .target_node_identity=$ident
          else . end ]
      end | @base64'
}
apply(){
    FSS_CONFIG_FORM_LOCK=1 /bin/sh /koolshare/scripts/ss_config.sh start_shunt_hot 5>&- </dev/null >/dev/null 2>&1
}
other(){
    jq -c '[.routing.rules[]|select(.ruleTag!="fss_gcloud_iap_domain")]' "$cfg" | sha256sum
}
restore_key(){
    if [ -n "$2" ]; then
        dbus set "$1=$2"
    else
        dbus remove "$1" >/dev/null 2>&1 || dbus set "$1="
    fi
}
case "${1:-}" in
    status)
        base
        preset_ok || fail preset_drift
        rule_ok || fail rule_drift
        current=$(active)
        check "${current#proxy}" || fail drift
        echo "${current#proxy}"
        exit ;;
    stamp) stamp "$2" "$3"; exit ;;
    install) from=new; target=${2:-10}; valid "$target" || fail invalid ;;
    migrate)
        from=migrate
        target=${2:-}
        if [ -n "$target" ]; then valid "$target" || fail invalid; fi ;;
    switch)
        from=$2; target=$3
        valid "$from" && valid "$target" && [ "$from" != "$target" ] || fail invalid ;;
    remove) from=remove; target=remove ;;
    *) fail invalid ;;
esac
exec 5>/var/lock/fancyss.lock
flock -n 5 || fail busy
base
[ -z "$(dbus get fss_node_postsave_ids)" ] || fail pending_nodes
old_rules=$(dbus get "$key")
old_presets=$(dbus get "$pkey")
if [ "$1" = migrate ]; then
    orig_target=$(printf '%s' "$old_rules" | base64 -d | jq -er '[.[]|select(.id=="gcloud_iap")]|select(length==1)|.[0].target_node_id') || fail rule_conflict
    if [ -z "$target" ]; then target=$orig_target; fi
    valid "$target" || fail invalid
fi
if [ "$1" = switch ] || { [ "$1" = migrate ] && [ "$target" != "$orig_target" ]; }; then
    if [ "$1" = switch ]; then
        [ "$(stamp "$from" "$target")" = "$4" ] || fail changed
        preset_ok || fail preset_drift
        rule_ok || fail rule_drift
        check "$from" || fail drift
    fi
    mem_req=49152
    if is_loaded "$target"; then mem_req=24576; fi
    [ "$(awk '/MemAvailable:/{print $2}' /proc/meminfo)" -ge "$mem_req" ] || fail memory
fi
if [ "$1" = remove ]; then from=$(active); from=${from#proxy}; fi
if [ "$1" = install ] && active >/dev/null 2>&1; then
    preset_ok && rule_ok && check "$target" && echo installed
    exit
fi
ident=""
if [ "$target" != remove ]; then ident=$(node_identity "$target"); fi
preset_action=upsert
if [ "$target" = remove ]; then preset_action=remove; fi
new_presets=$(presets_json | edit_presets "$preset_action") || fail preset_conflict
new_rules=$(printf '%s' "$old_rules" | base64 -d | edit "$target" "$from" "$ident") || fail rule_conflict
before=$(other)
pid=$(pidof xray)
rollback(){
    trap - EXIT HUP INT TERM
    restore_key "$pkey" "$old_presets"
    restore_key "$key" "$old_rules"
    apply && live && echo rolled_back >&2 || echo rollback_check_required >&2
}
trap rollback EXIT
trap 'exit 1' HUP INT TERM
dbus set "$pkey=$new_presets"
dbus set "$key=$new_rules"
apply || fail apply_failed
live && [ "$(other)" = "$before" ] && [ "$(pidof xray)" = "$pid" ] || fail verification
if [ "$target" = remove ]; then
    if active >/dev/null 2>&1; then fail removal; fi
    if preset_ok >/dev/null 2>&1; then fail preset_removal; fi
else
    preset_ok && rule_ok && check "$target" || fail verification
    if [ "$1" = switch ] || { [ "$1" = migrate ] && [ "$target" != "$orig_target" ]; }; then
        # Re-test the newly published handler through its live loopback socket.
        # Allow one settle retry right after a fresh anytls-zig reload.
        qrc=0
        /bin/sh "${0%/*}/candidate.sh" "$target" >/dev/null || qrc=$?
        if [ "$qrc" -ne 0 ] && [ "$qrc" -ne 3 ]; then
            sleep 2
            qrc=0
            /bin/sh "${0%/*}/candidate.sh" "$target" >/dev/null || qrc=$?
        fi
        [ "$qrc" -eq 0 ] || [ "$qrc" -eq 3 ] || fail new_path_failed
    fi
fi
trap - EXIT HUP INT TERM
echo "verified $target"
