#!/bin/sh
# Router only. No shell evaluation of dbus values. No raw backup leaves the device.
set -eu
set -o pipefail
umask 077
export PATH=/bin:/usr/bin:/usr/sbin:/sbin:/koolshare/bin LC_ALL=C
R=/jffs/f368
W=/tmp/f368-private
cd /
keys() {
    { dbus list ss; dbus list fss; dbus list softcenter_module_shadowsocks; } |
        cut -d= -f1 | grep -E '^(ss_|ssconf_|fss_|softcenter_module_shadowsocks_)[0-9A-Za-z_]+$' | sort -u
}
record() {
    mkdir -p "$W/db"
    keys > "$W/keys"
    while read -r k; do dbus get "$k" > "$W/db/$k"; done < "$W/keys"
    test "$(wc -l < "$W/keys")" -gt 100
    cru l | grep -E '#(ssupdate|ssnodeupdate|sslatencyjob|airport_node_dns)#' > "$W/jobs"
    cat /proc/sys/kernel/random/boot_id > "$W/boot"
    cd /
    # Build this list from the old installation AND the candidate manifest.
    { cat "$R/targets"
      for p in jffs/.koolshare/scripts/ss_* jffs/.koolshare/webs/Module_shadowsocks* \
          jffs/.koolshare/init.d/*shadowsocks.sh jffs/.koolshare/init.d/*socks5.sh \
          jffs/.koolshare/perp/fss-anytls-* jffs/.koolshare/bin/client_linux_arm* \
          jffs/scripts/airport-node-dns*.sh jffs/configs/airport-node-dns.*; do
          if [ -e "$p" ] || [ -L "$p" ]; then echo "$p"; fi
      done
    } | sort -u > "$W/targets"
    : > "$W/present"
    while read -r p; do
        case "$p" in *..*|/*|'') exit 3;; esac
        if [ -e "$p" ] || [ -L "$p" ]; then echo "$p" >> "$W/present"; fi
    done < "$W/targets"
    while read -r p; do find "$p" -exec ls -ld {} \; ; done < "$W/present" | awk '{print $1,$9}' | sort > "$W/modes"
    cp "$W/present" "$W/pack"
    echo tmp/f368-private >> "$W/pack"
    : > "$W/links"
    while read -r p; do find "$p" -type l; done < "$W/present" | while read -r p; do
        printf '%s %s\n' "$p" "$(readlink "$p")"
    done > "$W/links"
    { while read -r p; do find "$p" -type f; done < "$W/present"
      find tmp/f368-private/db -type f
      printf '%s\n' tmp/f368-private/keys tmp/f368-private/targets tmp/f368-private/links tmp/f368-private/jobs
    } | while IFS= read -r p; do sha256sum "$p"; done > "$W/checks"
}
fetch() {
    curl -q --noproxy '*' -fsS --max-time 50 "$(cat "$R/url")" -o "$X/archive"
    test "$(sha256sum "$X/archive" | cut -d' ' -f1)" = "$(cat "$R/digest")"
}
decrypt() { openssl enc -d -aes-256-cbc -pbkdf2 -iter 100000 -pass file:"$R/key" -in "$X/archive"; }
verify() {
    mkdir "$X/tree"
    decrypt | (umask 000; tar xzf - -C "$X/tree")
    rm -f "$X/archive"
    (cd "$X/tree"
     while read -r p; do find "$p" -exec ls -ld {} \; ; done < tmp/f368-private/present | awk '{print $1,$9}' | sort > "$X/modes"
     cmp -s "$X/modes" tmp/f368-private/modes
     test "$(cat tmp/f368-private/db/ss_basic_version_local)" = 3.6.6
     sha256sum -c tmp/f368-private/checks > "$X/results" 2>&1
     while read -r p target; do test "$(readlink "$p")" = "$target"; done < tmp/f368-private/links
     while read -r k; do test -f "tmp/f368-private/db/$k"; done < tmp/f368-private/keys
     echo "restore_verified files=$(wc -l < "$X/results") keys=$(wc -l < tmp/f368-private/keys) links=$(wc -l < tmp/f368-private/links)")
}
restore() {
    D="$X/tree/tmp/f368-private"
    # Verified on this router before any live changes. Only plugin-owned roots.
    /bin/sh /koolshare/ss/ssconfig.sh stop > "$X/stop.log" 2>&1 || :
    for p in $(pidof anytls-zig 2>/dev/null || :); do
        case "$(readlink /proc/$p/exe)" in /data/anytls-zig|/jffs/.koolshare/bin/anytls-zig) kill "$p" || :;; esac
    done
    while read -r p; do
        case "$p" in
          jffs/.koolshare/ss|jffs/.koolshare/configs/fancyss|jffs/.koolshare/perp/fss-anytls-*) rm -rf "/$p";;
          jffs/.koolshare/*|data/*) rm -f "/$p";;
          jffs/configs/*|jffs/scripts/*|jffs/bin/*) :;;
          *) exit 9;;
        esac
    done < "$D/targets"
    # Do not replace a running standalone 6053 executable.
    (cd "$X/tree"; grep -v '^jffs/bin/airdns$' tmp/f368-private/present > "$X/restore-list"
     tar cf - -T "$X/restore-list") | (umask 000; tar xf - -C /)
    test -x /jffs/bin/airdns || cp -p "$X/tree/jffs/bin/airdns" /jffs/bin/airdns
    for p in jffs/.koolshare/bin/dns_cache_mgr jffs/.koolshare/bin/timeout-zig jffs/.koolshare/scripts/ss_chinadns_cache.sh; do
        grep -Fqx "$p" "$D/present" || rm -f "/$p"
    done
    grep -v '  tmp/f368-private/' "$D/checks" > "$X/livechecks"
    sha256sum -c "$X/livechecks" > "$X/live-result" 2>&1
    keys > "$X/current"
    while read -r k; do grep -qxF "$k" "$D/keys" || dbus remove "$k"; done < "$X/current"
    while read -r k; do
        val=$(cat "$D/db/$k"; printf .)
        val=${val%.}
        val=${val%?}
        dbus set "$k=$val"
    done < "$D/keys"
    while read -r line; do
        case "$line" in *'#airport_node_dns#'*) cru a airport_node_dns "${line%#airport_node_dns#*}";; esac
    done < "$D/jobs"
    /bin/sh /jffs/scripts/airport-node-dns.sh ensure
    /bin/sh /koolshare/ss/ssconfig.sh restart > "$X/restart.log" 2>&1
    test "$(dbus get ss_basic_version_local)" = 3.6.6
    pidof xray >/dev/null && pidof smartdns >/dev/null && pidof anytls-zig >/dev/null || exit 8
    netstat -nlpt | grep '127.0.0.1:23456 ' | grep -q xray
    /bin/sh "$R/acl.sh" live
    [ "$(/bin/sh "$R/identity.sh")" = "$(cat "$R/identity")" ]
    /bin/sh "$R/ws.sh"
    sync
    echo old_stack_restored
}
X=/tmp/f368-snapshot.$$
mkdir -m 700 "$X"
trap 'rm -rf "$X"' EXIT
case "${1:-}" in
capture|drill) [ "$(awk '/MemAvailable:/{print $2}' /proc/meminfo)" -ge 102400 ] || exit 11 ;;
restore) [ -f "$R/rolling" ] || exit 1 ;;
esac
case "${1:-}" in
capture)
    /bin/sh "$R/acl.sh" session
    [ "$(/bin/sh "$R/identity.sh")" = "$(cat "$R/identity")" ]
    test ! -e "$R/digest" && test ! -e "$R/key" && test ! -e "$W" || exit 4
    test "$(dbus get ss_basic_version_local)" = 3.6.6
    mkdir -m 700 "$W"
    trap 'rm -rf "$X" "$W"' EXIT
    record
    needed=$(du -sk $(cat "$W/present") | awk '{sum+=$1}END{print 2*sum+24576}')
    [ "$(awk '/MemAvailable:/{print $2}' /proc/meminfo)" -gt "$needed" ] || exit 12
    echo "peak_budget_kib=$needed"
    openssl rand -hex 32 > "$R/key"
    chmod 600 "$R/key"
    tar czf - -T "$W/pack" | openssl enc -aes-256-cbc -salt -pbkdf2 -iter 100000 -pass file:"$R/key" -out "$X/archive"
    sha256sum "$X/archive" | cut -d' ' -f1 > "$R/digest"
    sync
    curl -q --noproxy '*' -fsS -H 'Expect:' --max-time 90 -T "$X/archive" "$(cat "$R/url")"
    echo "encrypted_bytes=$(wc -c < "$X/archive")"
    ;;
drill) fetch; verify;;
restore)
    if [ "$(awk '/MemAvailable:/ {print $2}' /proc/meminfo)" -lt 90000 ]; then
        /bin/sh /koolshare/ss/ssconfig.sh stop > "$X/stop.log" 2>&1 || :
    fi
    fetch
    verify
    restore;;
*) exit 2;;
esac
