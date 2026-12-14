#!/bin/sh
# Replace only a verified plugin listener. A lingering master ignores SIGTERM on HND.
set -eu
f=/var/run/fancyss-websocketd.pid
owned() {
    [ "$(awk '{print $22}' /proc/"$1"/stat)" = "$2" ] &&
    tr '\000' '\n' <"/proc/$1/cmdline" | grep -Fxq /koolshare/ss/websocket &&
    tr '\000' '\n' <"/proc/$1/cmdline" | grep -Fxq -- --port=803
}
for p in $(pidof websocketd || :); do
    stamp=$(awk '{print $22}' "/proc/$p/stat")
    owned "$p" "$stamp" || continue
    [ "$(readlink /proc/"$p"/exe)" = '/jffs/.koolshare/bin/websocketd (deleted)' ] || exit 0
    kill "$p" || :
    sleep 2
    if kill -0 "$p" 2>/dev/null && owned "$p" "$stamp"; then
        kill -9 "$p"
        sleep 1
    fi
    ! kill -0 "$p" 2>/dev/null || exit 1
done
rm -f "$f"
/koolshare/bin/start-stop-daemon -S -q -b -m -p "$f" -x /koolshare/bin/websocketd -- --port=803 /koolshare/ss/websocket
sleep 1
kill -0 "$(cat "$f")"
