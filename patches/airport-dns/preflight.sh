    if [ "${ss_basic_mode}" = 7 ] && [ -x /jffs/scripts/airport-node-dns.sh ]; then
        fss_require_shunt_lib || return 1
        local f364_ids="/tmp/f364-ids.$$" f364_rc=0
        {
            fss_get_current_node_id
            fss_shunt_get_default_node_id
            fss_shunt_get_effective_default_target
            fss_shunt_rules_json_resolved | jq -r '.[]?|select((.enabled//1|tostring)!="0")|.target_node_id//empty'
        } | awk '/^[0-9]+$/ && !seen[$0]++' > "$f364_ids"
        [ -s "$f364_ids" ] && /bin/sh /jffs/scripts/airport-node-dns.sh sync --ids-file "$f364_ids" || f364_rc=75
        rm -f "$f364_ids"
        [ "$f364_rc" = 0 ] || { echo_date 'AIRPORT_DNS_PREFLIGHT_FAILED'; return 75; }
    fi
