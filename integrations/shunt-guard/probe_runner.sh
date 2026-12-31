#!/bin/sh
# Probe one effective node through its already loaded anytls-zig listener, or a
# private one-shot listener for a not-yet-loaded AnyTLS node. Serial: one probe at a time.
# Exit codes: 0/1/3 from probes.sh, 2 = resource/config skip.
set -eu
set -o pipefail
umask 077
case "$0" in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/lib.sh"

id=${1:-}
profile=${2:-fast}
passes=${3:-1}
case "$id" in ''|0*|*[!0-9]*) exit 2 ;; esac
case "$profile" in fast|google_light|ai_light|docker_light|default_full|docker_full|iap_head|iap_full|held) ;; *) exit 2 ;; esac
case "$passes" in ''|0|*[!0-9]*) exit 2 ;; esac

mem_loaded=$(sg_policy '.global.mem_loaded_min_kib // 24576')
mem_spawn=$(sg_policy '.global.mem_spawn_min_kib // 49152')
mem_post=$(sg_policy '.global.mem_post_spawn_min_kib // 40960')

[ "$(sg_mem_avail)" -ge "$mem_loaded" ] || exit 2
[ ! -e "$SG_WEBTEST_LOCK" ] && [ ! -e "$SG_PENDING_FILE" ] || exit 2
if [ -e "$SG_STATE/hold" ] || [ -e "$SG_LEGACY_STATE/hold" ]; then
    case "$profile" in iap_full|default_full|docker_full) exit 2 ;; esac
fi

mkdir -p "$SG_STATE" || exit 2
exec 4>"$SG_STATE/probe.lock"
flock -n 4 || exit 2

d="$SG_STATE/probe.$$"
mkdir "$d" || exit 2
pid=''
clean() {
    if [ -n "$pid" ]; then
        kill "$pid" 2>/dev/null || :
        wait "$pid" 2>/dev/null || :
    fi
    rm -rf "$d"
}
trap clean EXIT
trap 'exit 2' INT TERM HUP

"$SG_NODE_TOOL" runtime-artifact --profile shunt --effective --ids "$id" --output-dir "$d/a" >"$d/build" 2>&1 || exit 2
base=$d/a/nodes/${id}
tag=proxy$id
out=${base}_outbounds.json
cfg=$SG_XRAY
sidecar=$SG_SIDECAR
port=$SG_PROBE_PORT
kind=$(jq -er --arg t "$tag" 'select(.tag==$t and .proxySettings==null) | .protocol' "$out" 2>/dev/null) || exit 2

if [ -s "${base}_anytls_endpoint.json" ] && [ "$kind" = socks ]; then
    ep=${base}_anytls_endpoint.json
    live=$(jq -r --arg t "$tag" '.outbounds[]? | select(.tag==$t and .protocol=="socks" and .settings.servers[0].address=="127.0.0.1") | .settings.servers[0].port' "$cfg" 2>/dev/null | head -n 1 || true)
    if [ -n "$live" ]; then
        jq -e --arg l "127.0.0.1:$live" --slurpfile fresh "$ep" \
            'any(.endpoints[]?; .listen==$l and (del(.listen)==($fresh[0]|del(.listen))))' "$sidecar" >/dev/null 2>&1 || exit 2
        port=$live
    else
        # Spawning a temporary anytls-zig helper requires a stricter memory cushion.
        [ "$(sg_mem_avail)" -ge "$mem_spawn" ] || exit 2
        jq -e --arg l "127.0.0.1:$port" '{endpoints:[.listen=$l]}' "$ep" > "$d/run.json" || exit 2
        cp -L "$SG_ANYTLS_BIN" "$d/probe-anytls" || exit 2
        "$d/probe-anytls" -c "$d/run.json" 4>&- </dev/null >/dev/null 2>&1 &
        pid=$!
    fi
else
    # Only AnyTLS endpoints are probed on the 512 MiB router; never spawn a second Xray core.
    exit 2
fi

if [ -n "$pid" ]; then
    i=0
    until netstat -ntlp 2>/dev/null | awk -v p="$pid/" -v a="127.0.0.1:$port" '$4==a && index($7,p)==1{ok=1} END{exit !ok}'; do
        kill -0 "$pid" 2>/dev/null || exit 2
        i=$((i + 1))
        [ "$i" -lt 12 ] || exit 2
        usleep 200000 2>/dev/null || sleep 1
    done
    [ "$(sg_mem_avail)" -ge "$mem_post" ] || exit 2
else
    [ "$(sg_mem_avail)" -ge "$mem_loaded" ] || exit 2
fi

if [ "$passes" -eq 1 ]; then
    qrc=0
    /bin/sh "$here/probes.sh" "$port" "$profile" || qrc=$?
    exit "$qrc"
fi

# Multi-pass admission reuse: keep one probe-anytls instance alive across
# consecutive rounds, stop on first non-pass, and emit the worst (max) score.
i=1
max_score=0
while [ "$i" -le "$passes" ]; do
    if [ "$i" -gt 1 ] && [ -n "${SG_PROBE_DEADLINE:-}" ]; then
        case "$SG_PROBE_DEADLINE" in
            ''|*[!0-9]*) ;;
            *) [ "$(sg_clock)" -lt "$SG_PROBE_DEADLINE" ] || exit 2 ;;
        esac
    fi
    qrc=0
    /bin/sh "$here/probes.sh" "$port" "$profile" > "$d/pass.out" || qrc=$?
    cat "$d/pass.out"
    if [ "$qrc" -ne 0 ]; then
        exit "$qrc"
    fi
    ps=$(awk '$1 == "result" { s = $3 } END { print (s == "" ? 0 : s) }' "$d/pass.out" 2>/dev/null || echo 0)
    case "$ps" in ''|*[!0-9]*) ps=0 ;; esac
    [ "$ps" -gt "$max_score" ] && max_score=$ps
    i=$((i + 1))
done
echo "result 0 $max_score pass"
exit 0
