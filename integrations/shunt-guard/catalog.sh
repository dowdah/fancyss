#!/bin/sh
# Build a credential-free node catalog from node-tool metadata and live xray outbounds.
set -eu
set -o pipefail
umask 077
case "$0" in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/lib.sh"

out=${1:-$SG_STATE/catalog.json}
mkdir -p "${out%/*}" "$SG_STATE"

raw="$SG_STATE/catalog.raw.$$"
trap 'rm -f "$raw" "$raw.out" "$raw.err"' EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

"$SG_NODE_TOOL" list --format json --effective > "$raw" 2>/dev/null || {
    sg_log "catalog_failed node_tool_read"
    exit 1
}
jq -e 'type == "array"' "$raw" >/dev/null 2>&1 || {
    sg_log "catalog_failed node_tool_format"
    exit 1
}

loaded='{}'
if [ -s "$SG_XRAY" ]; then
    loaded=$(jq -c '
        [ .outbounds[]?
          | select(.protocol == "socks"
                   and ((.tag // "") | test("^proxy[0-9]+$"))
                   and ((.settings.servers[0]?.address // "") == "127.0.0.1"))
          | { key: (.tag[5:]), value: ((.settings.servers[0]?.port) | select(type == "number")) } ]
        | map(select(.value != null)) | from_entries' "$SG_XRAY" 2>/dev/null) || loaded='{}'
    [ -n "$loaded" ] || loaded='{}'
fi

prog=$(cat <<'JQ'
def txt($v): if $v == null then "" else ($v | tostring) end;
def region_of($name; $p):
    (($name | match($p.region_prefix_regex; "i")) // null) as $m
    | if $m != null then ($m.captures[0].string | ascii_upcase)
      else
        (($p.region_aliases // {}) | to_entries
         | map(. as $e | select(($name | ascii_downcase) | contains($e.key | ascii_downcase)) | ($e.value | ascii_upcase))
         | .[0]) // "OTHER"
      end;
def tier_of($name; $p):
    if ($name | test($p.test_tier_regex; "i")) then "test" else "prod" end;
def rate_of($name; $p):
    (($name | match("([0-9]+(?:\\.[0-9]+)?)\\s*(?:倍率|倍)"; "i"))
     // ($name | match($p.rate_regex; "i"))
     // null) as $m
    | if $m != null then ($m.captures[0].string | tonumber) else 1.0 end;
def ex_ids($p):
    ($p.global.exclude_identities // []) as $g
    | if ($g | length) > 0 then $g else ($p.parser.exclude_identities // []) end;
def ex_re($p):
    ($p.global.exclude_name_regex // "") as $g
    | if $g != "" then $g else ($p.parser.exclude_name_regex // "") end;
. as $raw
| {
    generated: ($now | tonumber),
    nodes: ([ $raw[]
      | txt(.id) as $id
      | select($id | test("^[0-9]+$"))
    ] | unique_by(.id | tostring)
      | map(
          (.id | tostring) as $id
          | txt(.identity) as $ident
          | txt(.name) as $name
          | txt(.protocol) as $proto
          | txt(.type) as $type
          | region_of($name; $pol[0].parser) as $region
          | tier_of($name; $pol[0].parser) as $tier
          | rate_of($name; $pol[0].parser) as $rate
          | ( (((($pol[0].parser.probeable_protocols // []) | index($proto)) != null)
                or ((($pol[0].parser.probeable_protocols // []) | index($type)) != null)) ) as $probeable
          | ( (ex_ids($pol[0]) | index($ident)) != null ) as $ex_id
          | ( ((ex_re($pol[0]) != "") and ($name | test(ex_re($pol[0]); "i"))) ) as $ex_name
          | ($loaded[$id] // null) as $port
          | {
              id: $id,
              identity: $ident,
              name: $name,
              protocol: (if $proto != "" then $proto else $type end),
              type: $type,
              region: (if $region == "" then "OTHER" else $region end),
              tier: $tier,
              rate: $rate,
              probeable: $probeable,
              excluded: ($ex_id or $ex_name),
              loaded_port: $port,
              loaded: ($port != null)
            })
      | sort_by(.id | tonumber))
  }
JQ
)

if ! jq -c --argjson loaded "$loaded" --arg now "$(sg_clock)" \
        --slurpfile pol "$SG_POLICY" "$prog" "$raw" > "$raw.out" 2>"$raw.err"; then
    sg_log "catalog_failed parse_error"
    rm -f "$raw.err"
    exit 1
fi
rm -f "$raw.err"
mv "$raw.out" "$out"
echo "$out"
