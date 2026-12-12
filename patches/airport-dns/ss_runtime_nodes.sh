# The existing independent 6053 resolver calls this adapter during periodic sync.
fss_runtime_nodes_read() {
    pidof xray >/dev/null || return 1
    /koolshare/bin/jq -er '[.outbounds[].tag | select(test("^proxy[0-9]+$")) | .[5:]] | unique | .[]' /koolshare/ss/xray.json
}
