# The 6053 bootstrap resolver serves node hosts even while the business resolver is down.
f364_ordered_dns() {
    [ "$ss_basic_mode" = 7 ] && [ "$ss_basic_dns_plan" = 2 ] &&
        [ "${ss_basic_dns_serverx:-0}" = 0 ] && [ "$shunt_hot_restart" != 1 ] &&
        [ -x /jffs/scripts/airport-node-dns.sh ]
}

f364_start_ordered() {
    local attempt=0
    wait_async_xray_test
    start_xray_launch
    until fss_named_listener tcp 23456 xray local4 >/dev/null 2>&1; do
        attempt=$((attempt+1))
        [ "$attempt" -lt 80 ] || { echo_date F364_XRAY_NOT_READY; return 1; }
        usleep 100000
    done
    echo_date F364_XRAY_READY
    start_dns_x "$1" || return 1
    fss_named_listener udp 7913 smartdns >/dev/null 2>&1 || {
        echo_date F364_SMARTDNS_NOT_READY
        return 1
    }
    echo_date F364_SMARTDNS_READY
    restart_dnsmasq
}
