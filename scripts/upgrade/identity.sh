#!/bin/sh
set -eu
set -o pipefail
export PATH=/koolshare/bin:/usr/sbin:/usr/bin:/bin:/sbin LC_ALL=C
{
    dbus list fss_node_ | grep -E '^fss_node_([0-9]+|current|current_identity|order|failover)=' | sort
    dbus list ss_acl_ | sort
    dbus list ss_subprof_ | grep -v '_state=' | sort
    for k in ss_basic_shunt_custom_presets ss_basic_mode ss_basic_dns_plan ss_basic_dns_serverx ss_basic_smrt ss_basic_dns_hijack ss_basic_shunt_ingress_mode ss_basic_shunt_default_node ss_basic_proxy_ipv6 ss_basic_tfo ss_wan_black_domain ss_wan_white_domain; do dbus get "$k"; done
    dbus get ss_basic_shunt_rules | base64 -d | jq -ceS '[.[]|[.id,.enabled,.source,.preset,.custom_b64,.target_node_id]]'
} | sha256sum | cut -d' ' -f1
