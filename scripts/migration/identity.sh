#!/bin/sh
set -eu
set -o pipefail
# Verify actual node records and routing preferences, excluding volatile caches.
{
    dbus list fss_node_ | grep -E '^fss_node_([0-9]+|current|order|failover)=' | sort
    for k in ss_basic_shunt_custom_presets ss_basic_mode ss_basic_dns_plan ss_basic_shunt_ingress_mode ss_basic_shunt_hot_reload ss_basic_proxy_ipv6 ss_acl_default_udp ss_acl_default_ports ss_wan_black_domain ss_wan_white_domain; do dbus get "$k"; done
    /koolshare/bin/jq -Sc '[.[]|[.id,.enabled,.source,.preset,.custom_b64,.target_node_id]]' /koolshare/configs/fancyss/node_shunt_rules.json
} | sha256sum | cut -d' ' -f1
