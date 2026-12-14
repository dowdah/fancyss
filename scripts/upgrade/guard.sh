#!/bin/sh
set -eu
umask 077
export PATH=/bin:/usr/bin:/usr/sbin:/sbin:/koolshare/bin
R=/jffs/f366
hook=/koolshare/init.d/S95f366-rollback.sh
now() { cut -d. -f1 /proc/uptime; }
boot() { cat /proc/sys/kernel/random/boot_id; }
lock() { exec 9>"$R/state.lock"; flock -x 9; }
release() { flock -u 9; exec 9>&-; }
deadline() { echo $(($(now)+600)) > "$R/limit.new"; mv "$R/limit.new" "$R/limit"; }
expired() {
    [ "$(cat "$R/boot")" != "$(boot)" ] || [ "$(now)" -ge "$(cat "$R/limit")" ]
}
finish() {
    mv "$R/pending" "$R/$1"
    rm -f "$hook" "$R/ready"
    sync
}
recover() {
    if [ "$R" != /jffs/f366 ]; then
        /bin/sh /jffs/f366/snapshot.sh drill
        finish simulated
        return
    fi
    : > "$R/rolling"
    for attempt in 1 2 3; do
        if /bin/sh "$R/snapshot.sh" restore 8>&- 9>&- >>"$R/recovery.log" 2>&1; then
            finish restored
            rm -f "$R/rolling"
            return 0
        fi
        sleep 15
    done
    return 1
}
health() {
    [ -f "$R/pending" ] && [ ! -e "$R/rolling" ] && ! expired || return 1
    [ "$(dbus get ss_basic_version_local)" = 3.6.6 ] || return 1
    for service in xray anytls-zig smartdns airdns; do pidof "$service" >/dev/null || return 1; done
    [ ! -e "$R/failed" ] || return 1
    [ "$(/bin/sh "$R/identity.sh")" = "$(cat "$R/identity")" ] || return 1
    /bin/sh "$R/acl.sh" session || return 1
    [ "$(dbus get ss_basic_status)" = 1 ] || return 1
    [ "$(dbus get ss_basic_shunt_hot_reload)" = 0 ] || return 1
    sample=$(curl -q --noproxy '*' -fsS --max-time 8 "${url%/*}/health") || return 1
    [ "$sample" -gt "$(cat "$R/last")" ] || return 1
    echo "$sample" > "$R/last"
}
watch() {
    exec 8>"$R/watch.lock"
    flock -n 8 || exit 0
    echo $$ > "$R/ready"
    while [ -f "$R/pending" ]; do
        lock
        [ -f "$R/pending" ] || exit 0
        if expired || [ -e "$R/rolling" ] || [ -e "$R/failed" ]; then
            recover
            exit 0
        fi
        release
        sleep 4
    done
}
url=$(cat /jffs/f366/url)
case "$1" in
drill)
    R=/tmp/f366/drill.$$
    mkdir -m 700 "$R"
    hook="$R/dummy-hook"
    boot > "$R/boot"; echo 0 > "$R/limit"; touch "$hook" "$R/pending"
    (watch)
    [ -f "$R/simulated" ] && [ ! -e "$hook" ] && [ ! -e "$R/pending" ] || exit 1
    (watch)
    [ -f "$R/simulated" ]
    rm -rf "$R"
    boot > /jffs/f366/tested
    echo timeout_drill_ok;;
arm)
    lock
    [ "$(cat "$R/tested")" = "$(boot)" ]
    for flag in pending rolling committed failed restored; do [ ! -e "$R/$flag" ] || exit 1; done
    [ ! -e "$hook" ]
    /bin/sh "$R/acl.sh" session
    [ "$(/bin/sh "$R/identity.sh")" = "$(cat "$R/identity")" ]
    [ "$(dbus get ss_basic_version_local)" = 3.6.4 ]
    curl -q --noproxy '*' -fsS --max-time 8 "${url%/*}/health" >"$R/last"
    now > "$R/start"
    boot > "$R/boot"; deadline
    printf '%s\n' '#!/bin/sh' '[ "$1" = stop ] || nohup /bin/sh /jffs/f366/guard.sh watch </dev/null >/dev/null 2>&1 &' > "$hook"
    chmod 700 "$hook"; touch "$R/pending"; sync
    release
    nohup /bin/sh "$R/guard.sh" watch </dev/null >"$R/watch.log" 2>&1 &
    sleep 2; kill -0 "$(cat "$R/ready")"; echo armed;;
watch) watch;;
renew) lock; health; deadline; echo renewed;;
commit) lock; health; test $(($(now)-$(cat "$R/start"))) -ge 600; finish committed; echo committed;;
rollback) lock; [ -e "$R/pending" ] || mv "$R/committed" "$R/pending"; recover;;
status) for f in pending committed restored rolling failed; do if [ -e "$R/$f" ]; then echo "$f"; fi; done
    if [ -f "$R/pending" ]; then echo "left=$(( $(cat "$R/limit") - $(now) ))"; fi;;
*) exit 2;;
esac
