# 6053 is independent of the proxy. Never start business DNS against a dead SOCKS listener.
f368_ordered() {
    [ "$ss_basic_mode" = 7 ] && [ "$ss_basic_dns_plan" = 2 ] &&
        [ "${ss_basic_dns_serverx:-0}" = 0 ] && [ -x /jffs/scripts/airport-node-dns.sh ]
}

f368_ready() {
    local port ports
    fss_named_listener tcp 23456 xray local4 >/dev/null || return 1
    if [ -s /tmp/anytls_shunt.json ]; then
        ports=$(jq -er '.endpoints[].listen | split(":")[-1]' /tmp/anytls_shunt.json) || return 1
        for port in $ports; do
            fss_named_listener tcp "$port" anytls-zig local4 >/dev/null || return 1
        done
    fi
}

f368_start() {
    local attempt=0
    wait_async_xray_test
    if [ "$shunt_hot_restart" = 1 ] && shunt_configs_equivalent "$shunt_prev_xray_json" /koolshare/ss/xray.json; then
        fss_shunt_start_anytls_sidecar && fss_shunt_start_protocol_sidecars || return 1
        echo_date F368_REUSE
    else
        if [ "$shunt_hot_restart" = 1 ]; then
            FSS_SKIP_XRAY_PORT_CLEANUP=""
            kill_process
        fi
        start_xray_launch
    fi
    until f368_ready; do
        attempt=$((attempt+1))
        [ "$attempt" -lt 80 ] || return 1
        usleep 100000
    done
    echo_date F368_XRAY_READY
    start_dns_x "$1" || return 1
    fss_named_listener udp 7913 smartdns >/dev/null || return 1
    echo_date F368_SMARTDNS_READY
    restart_dnsmasq
}
