#!/bin/sh
# Independent local rollback for temporary rule changes. Keep the full snapshot intact.
set -eu
set -o pipefail
export PATH=/bin:/usr/bin:/usr/sbin:/sbin:/koolshare/bin
umask 077
R=/jffs/f368
D=$R/hot
T=/tmp/f368
F=/var/run/fancyss-shunt-hot
hook=/koolshare/init.d/S95f368-trial.sh
fields='ss_basic_shunt_hot_reload ss_basic_shunt_rules ss_basic_shunt_custom_presets ss_basic_shunt_default_node ss_basic_shunt_default_node_identity ss_basic_shunt_ingress_mode ss_basic_shunt_rule_ts fss_node_current fss_node_current_identity ssconf_basic_node'
clock(){ cut -d. -f1 /proc/uptime; }
boot(){ cat /proc/sys/kernel/random/boot_id; }
lock(){ exec 7>"$D/lock"; flock -x 7; }
decrypt(){
    [ "$(sha256sum "$D/settings.enc"|cut -d' ' -f1)" = "$(cat "$D/sha")" ]
    openssl enc -d -aes-256-cbc -pbkdf2 -iter 100000 -in "$D/settings.enc" -pass file:"$R/key" | tar xzf - -C "$1"
}
setfield(){
    value=$(cat "$1/$2";printf .)
    value=${value%.}
    value=${value%?}
    if [ -n "$value" ]; then dbus set "$2=$value"; else dbus remove "$2"; fi
}
check(){
    [ "$(dbus get ss_basic_version_local):$(dbus get ss_basic_status)" = 3.6.8:1 ]
    [ "$(/bin/sh "$R/identity.sh")" = "$(cat "$R/identity")" ]
    /bin/sh "$R/acl.sh" session
    for s in xray anytls-zig smartdns airdns;do [ "$(pidof "$s"|wc -w)" = 1 ];done
    url=$(cat "$R/url")
    curl -q --noproxy '*' -fsS --max-time 8 "${url%/*}/health" >/dev/null
}
state(){
    for name in xray anytls-zig airdns;do
        pid=$(pidof "$name")
        awk -v n="$name" '{print n,$1,$22}' /proc/"$pid"/stat
    done
}
routes(){
    /koolshare/bin/xapi-tool routing-list-rule --server 127.0.0.1:10085 |
      jq -e --slurpfile cfg /koolshare/ss/xray.json '.rules==($cfg[0].routing.rules|map({rule_tag:(.ruleTag//""),tag:.outboundTag}))' >/dev/null
    jq -e '(.routing.rules|map(.ruleTag)) as $r | ($r|index("fss_cm_recording_body_domain")) as $a | $a!=null and $a<($r|index("fss_internal_proxy_site"))' /koolshare/ss/xray.json >/dev/null
}
restart(){
    (umask 022; /bin/sh /koolshare/ss/ssconfig.sh restart 7>&- 6>&-) >"$T/$1.log" 2>&1
    /bin/sh "$R/acl.sh" live
    routes
}
expiry(){
    echo $(($(clock)+600)) >"$D/until.new"
    mv "$D/until.new" "$D/until"
}
finish(){
    mv "$D/pending" "$D/$1"
    rm -f "$hook"
    sync
}
restore(){
    [ -f "$D/pending" ]
    [ "$(dbus get ss_basic_version_local)" = 3.6.8 ]
    mkdir -p "$T"
    work=$T/restore.$$
    mkdir "$work"
    decrypt "$work"
    for k in $fields; do setfield "$work" "$k";done
    rm -rf "$work"
    restart restored
    [ "$(/bin/sh "$R/identity.sh")" = "$(cat "$R/identity")" ]
    finish restored
}
case "$1" in
save)
    [ -e "$R/committed" ] && [ ! -e "$R/pending" ] && [ ! -e "$D" ] || exit 1
    check
    routes
    [ "$(dbus get ss_basic_shunt_hot_reload)" = 0 ]
    mkdir "$D"
    mkdir "$T/base" "$T/verify"
    for k in $fields;do dbus get "$k" >"$T/base/$k";done
    (cd "$T/base"; tar czf - $fields) | openssl enc -aes-256-cbc -salt -pbkdf2 -iter 100000 -pass file:"$R/key" -out "$D/settings.enc"
    sha256sum "$D/settings.enc"|cut -d' ' -f1 >"$D/sha"
    decrypt "$T/verify"
    for k in $fields;do cmp -s "$T/base/$k" "$T/verify/$k";done
    rm -rf "$T/verify"
    sha256sum /tmp/ss_shunt_proxy.txt /tmp/black_list.txt /tmp/smartdns_chnlist_noipset.txt >"$T/dns.sha"
    sync
    echo hot_checkpoint_verified ;;
arm)
    lock
    check
    [ ! -e "$D/pending" ] && [ ! -e "$hook" ] && [ -s "$D/sha" ] || exit 1
    boot >"$D/boot"
    expiry
    printf '%s\n' '#!/bin/sh' '[ "$1" = stop ] || nohup /bin/sh /jffs/f368/trial.sh watch </dev/null >/dev/null 2>&1 &' >"$hook"
    chmod 700 "$hook"
    touch "$D/pending"
    sync
    nohup /bin/sh "$R/trial.sh" watch 7>&- </dev/null >"$D/watch.log" 2>&1 &
    echo "$!" >"$D/pid"
    sleep 2
    kill -0 "$(cat "$D/pid")"
    echo trial_armed ;;
watch)
    exec 6>"$D/watch.lock"
    flock -n 6 || exit 0
    while [ -f "$D/pending" ];do
        if [ "$(boot)" != "$(cat "$D/boot")" ] || [ "$(clock)" -ge "$(cat "$D/until")" ]; then
            lock
            [ -f "$D/pending" ] || exit 0
            if [ "$(boot)" != "$(cat "$D/boot")" ] || [ "$(clock)" -ge "$(cat "$D/until")" ];then restore;exit;fi
            flock -u 7
        fi
        sleep 4
    done ;;
restore) lock; restore ;;
status)
    for x in pending restored committed;do if [ -f "$D/$x" ];then echo "$x";fi;done
    if [ -f "$D/pending" ];then echo left=$(($(cat "$D/until")-$(clock)));fi ;;
*)
    lock
    [ -f "$D/pending" ] && [ "$(boot)" = "$(cat "$D/boot")" ] || exit 1
    kill -0 "$(cat "$D/pid")"
    [ "$(clock)" -lt "$(cat "$D/until")" ]
    [ "$(dbus get ss_basic_version_local)" = 3.6.8 ]
    /bin/sh "$R/acl.sh" session
    case "$1" in
    enable|reapply|cold)
        check
        [ "$(($(cat "$D/until")-$(clock)))" -gt 120 ]
        if [ "$1" = enable ]; then dbus set ss_basic_shunt_hot_reload=1; fi
        if [ "$1" = cold ]; then export FSS_FORCE_RESTART=1; fi
        restart "$1"
        [ -s "$F/applied" ] && [ -s "$F/stamps" ] && [ -s "$F/core" ] || exit 1
        [ ! -e "$F/pending" ]
        state >"$T/core"
        cat "$T/core"
        echo seeded ;;
    test)
        state | cmp -s - "$T/core"
        [ "$(dbus get ss_basic_shunt_hot_reload)" = 1 ]
        [ "$(($(cat "$D/until")-$(clock)))" -gt 60 ]
        target=$2
        src=$T/base/ss_basic_shunt_rules
        exec 5>/var/lock/fancyss.lock
        flock -x 5
        case "$target" in
        clear) setfield "$T/base" ss_basic_shunt_rules; setfield "$T/base" ss_basic_shunt_rule_ts ;;
        11|5|3)
            jq -e --arg tag "proxy$target" 'any(.outbounds[];.tag==$tag and .protocol=="socks")' /koolshare/ss/xray.json >/dev/null
            rules=$(base64 -d <"$src" | jq -cer --arg t "$target" '
                select(all(.[];.id!="f368probe")) |
                ([{id:"f368probe",source:"custom",enabled:"1",preset:"",remark:"",custom_b64:("full:icanhazip.com"|@base64),target_node_id:$t}]+.)|@base64')
            dbus set "ss_basic_shunt_rules=$rules" ;;
        *) exit 2 ;;
        esac
        FSS_CONFIG_FORM_LOCK=1 /bin/sh /koolshare/scripts/ss_config.sh start_shunt_hot 5>&- 7>&- >"$T/apply.$target.log" 2>&1
        flock -u 5
        state | cmp -s - "$T/core"
        routes
        if [ "$target" = clear ];then
            [ "$(/bin/sh "$R/identity.sh")" = "$(cat "$R/identity")" ]
            ! grep -q f368probe /koolshare/ss/xray.json || exit 1
            sha256sum -c "$T/dns.sha"
        else
            jq -e --arg t "proxy$target" 'any(.routing.rules[];.ruleTag=="fss_f368probe_domain" and .outboundTag==$t and .domain==["full:icanhazip.com"])' /koolshare/ss/xray.json >/dev/null
        fi
        /bin/sh "$R/acl.sh" session
        echo "trial=$target smartdns=$(pidof smartdns)" ;;
    renew|commit)
        check
        routes
        sha256sum -c "$T/dns.sha"
        [ ! -e "$F/pending" ] && [ ! -e "$F/dns.pending" ] || exit 1
        if [ "$1" = renew ];then expiry;else
            [ "$(dbus get ss_basic_shunt_hot_reload)" = 1 ]
            [ -s "$F/applied" ] && [ -s "$F/stamps" ] || exit 1
            finish committed
        fi
        echo "$1 ok" ;;
    *) exit 2 ;;
    esac ;;
esac
