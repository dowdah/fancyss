#!/bin/sh
# Return only the active tag and loopback SOCKS port numbers.
export PATH=/koolshare/bin:$PATH
set -eu
cfg=/koolshare/ss/xray.json
[ "$(dbus get ss_basic_version_local):$(dbus get ss_basic_mode)" = 3.6.8:7 ]
active=$(xapi-tool routing-test-route --server 127.0.0.1:10085 --domain tunnel.cloudproxy.app --inbound-tag tproxy-in |jq -er .outbound_tag)
jq -ec --arg active "$active" '
  select(any(.routing.rules[]; .ruleTag=="fss_gcloud_iap_domain" and .outboundTag==$active)) |
  {active:$active, ports:([.outbounds[]|select(.tag|test("^proxy[0-9]+$"))|
   select(.protocol=="socks" and .settings.servers[0].address=="127.0.0.1")|
   {key:.tag,value:.settings.servers[0].port}]|from_entries)}' "$cfg"
