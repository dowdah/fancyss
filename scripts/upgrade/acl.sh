#!/bin/sh
# Verify the management path is on the LAN. Never fall back to a leased IP.
# ACL rows may be empty; only the pinned management MAC digest is checked.
set -eu
export PATH=/koolshare/bin:/usr/sbin:/usr/bin:/sbin:/bin
pin=/jffs/f368/device
session_mac() {
    ip=${SSH_CONNECTION%% *}
    [ -n "$ip" ] && ip route get "$ip" | grep -q 'dev br0 ' || return 1
    mac=$(awk -v ip="$ip" '$1==ip && $6=="br0"{print tolower($4)}' /proc/net/arp)
    echo "$mac" | grep -Eq '^([0-9a-f][0-9a-f]:){5}[0-9a-f][0-9a-f]$' || return 1
    printf '%s\n' "$mac"
}
digest_of() { sha256sum | cut -d' ' -f1; }
[ "$(dbus get ss_basic_proxy_ipv6)" = 0 ]
[ "$(dbus get ss_basic_dns_hijack)" = 1 ]
case "$1" in
pin)
    mac=$(session_mac)
    digest=$(printf '%s\n' "$mac" | digest_of)
    [ "$digest" = "${2:-}" ] && [ ! -e "$pin" ] || exit 1
    (umask 077; set -C; echo "$digest" > "$pin")
    exit 0 ;;
session)
    mac=$(session_mac)
    digest=$(printf '%s\n' "$mac" | digest_of)
    [ "$digest" = "$(cat "$pin")" ] || exit 1 ;;
live)
    [ -s "$pin" ] || exit 1 ;;
check) ;;
*) exit 2 ;;
esac
check() {
    awk -v chain="$2" '
    function valid_mac(m) { return m ~ /^[0-9a-f][0-9a-f]:[0-9a-f][0-9a-f]:[0-9a-f][0-9a-f]:[0-9a-f][0-9a-f]:[0-9a-f][0-9a-f]:[0-9a-f][0-9a-f]$/ }
    function valid_src(s) { return s ~ /^[0-9][0-9.]*(\/[0-9][0-9]*)?$/ }
    $1=="-A" && $2==chain {
        line=$0
        if (line in seen) exit 1
        seen[line]=1
        lc=tolower(line)
        source=0
        if (index(lc," --mac-source ") > 0) {
            for (i=1;i<NF;i++) if ($i=="--mac-source") {
                if (!valid_mac($(i+1))) exit 1
                source=1
            }
        }
        if (index(lc," -s ") > 0) {
            for (i=1;i<NF;i++) if ($i=="-s") {
                if (!valid_src($(i+1))) exit 1
                source=1
            }
        }
        if (source) {
            if ($NF!="RETURN") exit 1
            if (policy) exit 1
        } else if ($NF!="RETURN") {
            policy++
        }
    }
    END { if (!policy) exit 1 }'
}
table() {
    if [ -n "${2:-}" ]; then cat "$2/4.$1.new"; else iptables -t "$1" -S; fi
}
table nat "${2:-}" | check nat SHADOWSOCKS tcp 0
table nat "${2:-}" | check nat SHADOWSOCKS_DNS_0 udp 0
table mangle "${2:-}" | check mangle SHADOWSOCKS udp 0
table filter "${2:-}" | check filter SHADOWSOCKS udp 443
if [ "$1" = session ] || [ "$1" = live ]; then
    iptables -t nat -C PREROUTING -p tcp -j SHADOWSOCKS
    iptables -t nat -C PREROUTING -i br0 -p udp --dport 53 -j SHADOWSOCKS_DNS_0
    iptables -t mangle -C PREROUTING -p udp -j SHADOWSOCKS
    iptables -t filter -C FORWARD -p udp --dport 443 -j SHADOWSOCKS
fi
