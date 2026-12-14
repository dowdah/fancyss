#!/bin/sh
# Pin only the hash of the management interface. Never fall back to a leased IP.
set -eu
export PATH=/koolshare/bin:/usr/sbin:/usr/bin:/sbin:/bin
pin=/jffs/f366/device
mac=$(dbus get ss_acl_mac_1 | tr A-F a-f)
echo "$mac" | grep -Eq '^([0-9a-f]{2}:){5}[0-9a-f]{2}$'
[ "$(dbus get ss_acl_mode_1)" = 0 ]
[ "$(dbus get ss_basic_proxy_ipv6)" = 0 ]
[ "$(dbus get ss_basic_dns_hijack)" = 1 ]
digest=$(echo "$mac" | sha256sum | cut -d' ' -f1)
case "$1" in
pin|session)
    ip=${SSH_CONNECTION%% *}
    [ -n "$ip" ] && ip route get "$ip" | grep -q 'dev br0 ' || exit 1
    [ "$mac" = "$(awk -v ip="$ip" '$1==ip && $6=="br0"{print tolower($4)}' /proc/net/arp)" ]
    if [ "$1" = pin ]; then
        [ "$digest" = "$2" ] && [ ! -e "$pin" ] || exit 1
        (umask 077; set -C; echo "$digest" > "$pin")
    fi ;;
esac
[ "$digest" = "$(cat "$pin")" ]
[ "$1" != pin ] || exit 0
check() {
    awk -v mac="$mac" -v chain="$2" -v proto="$3" -v port="$4" '
    $1=="-A" && $2==chain {
        s=tolower($0)
        if(index(s,"--mac-source " mac " ") && index(s,"-p " proto " ") && $NF=="RETURN"){
            if (port==443 && s!~/--dport 443 /) exit 1
            if (!port && s~/--dport|--sport/) exit 1
            for(i=3;i<=NF;i++) if($i!="mac" && $i!="-p" && $i!=proto && $i!="-m" && $i!="--mac-source" && tolower($i)!=mac && $i!="-j" && $i!="RETURN" && !(port && ($i=="--dport" || $i==443))) exit 1
            seen++
        } else if ($NF!="RETURN") {
            if(!seen) exit 1
            policy++
        }
    } END {if(seen!=1 || !policy)exit 1}'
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
