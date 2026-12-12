#!/bin/sh
# Narrowly guarded hotfix. On failure restore only the working 3.6.4 start script.
set -eu
umask 077
export PATH=/koolshare/bin:/usr/bin:/bin:/usr/sbin:/sbin
T=/tmp/f364/sequence-fix
live=/koolshare/ss/ssconfig.sh
previous=423f0698b5610e36540167b34d12a84c8cf6134a9f5ee463626cd7fd227a62d7
next=430970b1dc383734b4e1f03069f46ac4b681fa48958247c54929eed7eb124a08
cd "$T"
hash() { sha256sum "$1" | cut -d' ' -f1; }
install_one() {
    test "$(hash "$1")" = "$2"
    cp "$1" "$live.new.$$"
    chmod 755 "$live.new.$$"
    /bin/sh -n "$live.new.$$"
    mv -f "$live.new.$$" "$live"
    sync
}
restart() {
    (umask 022; /bin/sh "$live" restart) >"$1" 2>&1
}
lock() { exec 9>lock; flock -x 9; }
healthy() {
    test "$(dbus get ss_basic_version_local)" = 3.6.4
    test "$(dbus get ss_basic_status)" = 1
    test "$(/bin/sh /jffs/f364/identity.sh)" = "$(cat /jffs/f364/identity)"
    for proc in xray smartdns anytls-zig airdns; do pidof "$proc" >/dev/null; done
}
case "$1" in
stage)
    healthy
    test "$(hash "$live")" = "$previous"
    test "$(hash ssconfig.sh)" = "$next"
    test ! -e pending
    /bin/sh -n ssconfig.sh
    cp -p "$live" original
    test "$(hash original)" = "$previous"
    echo patch_ready;;
watch)
    echo $$ >watch.pid
    while test -e pending; do
        if [ "$(cut -d. -f1 /proc/uptime)" -ge "$(cat deadline)" ]; then
            lock
            test -f pending || exit 0
            test "$(hash "$live")" = "$next" || exit 1
            install_one original "$previous"
            restart restore.log 9>&-
            mv pending restored
            exit 0
        fi
        sleep 3
    done;;
apply)
    healthy
    test "$(hash "$live")" = "$previous"
    test "$(hash original)" = "$previous"
    test ! -e /tmp/webtest.lock
    test ! -e pending
    echo $(( $(cut -d. -f1 /proc/uptime) + 420 )) >deadline
    touch pending
    nohup /bin/sh "$T/dns-fix.sh" watch </dev/null >watch.log 2>&1 &
    sleep 2
    kill -0 "$(cat watch.pid)"
    install_one ssconfig.sh "$next"
    date -u
    restart patch.log
    grep -Eo 'F364_[A-Z_]+' patch.log
    healthy
    date -u;;
confirm)
    lock
    test -f pending
    healthy
    test "$(hash "$live")" = "$next"
    grep -q F364_XRAY_READY patch.log
    grep -q F364_SMARTDNS_READY patch.log
    (cd /koolshare; sha256sum -c "$T/live.sha256")
    cp live.sha256 ../live.sha256
    mv pending confirmed
    echo patch_confirmed;;
*) exit 2;;
esac
