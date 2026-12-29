#!/bin/sh
# Profile probes over one local AnyTLS loopback SOCKS port.
# Exit codes: 0 = strict pass, 1 = hard failure, 3 = soft degraded.
# Usage: probes.sh <port> <fast|google_light|ai_light|docker_light|iap_head|iap_full|held>
set -u
set -o pipefail
umask 077
case "$0" in */*) here=${0%/*} ;; *) here=. ;; esac
. "$here/lib.sh"

port=${1:-}
profile=${2:-}
case "$port" in ''|*[!0-9]*) exit 2 ;; esac
[ "$port" -ge 1024 ] && [ "$port" -le 65535 ] || exit 2
case "$profile" in
    fast|google_light|ai_light|docker_light|iap_head|iap_full|held) ;;
    *) exit 2 ;;
esac

CURL=${SG_CURL:-curl-fancyss}
GAI_URL=${SG_GAI_URL:-https://generativelanguage.googleapis.com/}
OPENAI_URL=${SG_OPENAI_URL:-https://api.openai.com/v1/models}
DOCKER_URL=${SG_DOCKER_URL:-https://registry-1.docker.io/v2/}
GDOWN_URL=${SG_GDOWN_URL:-https://dl.google.com/chrome/mac/universal/stable/GGRO/googlechrome.dmg}
UP_URL=${SG_UP_URL:-https://speed.cloudflare.com/__up}
G204_URL=${SG_G204_URL:-https://www.gstatic.com/generate_204}
CP204_URL=${SG_CP204_URL:-https://cp.cloudflare.com/generate_204}
IAP1_URL=${SG_IAP1_URL:-https://tunnel.cloudproxy.app/}
MTLS_URL=${SG_MTLS_URL:-https://mtls.tunnel.cloudproxy.app/}
COMPUTE_URL=${SG_COMPUTE_URL:-https://compute.googleapis.com/}

mkdir -p "$SG_STATE"
out="$SG_STATE/probes.$$.txt"
: > "$out" || exit 2
trap 'rm -f "$out"' EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

slo() {
    jq -r --arg p "$profile" --arg k "$1" --arg d "$2" '.slo[$p][$k] // ($d | tonumber)' "$SG_POLICY" 2>/dev/null || echo "$2"
}

classify_rc() {
    case "$1" in
        28) echo timeout ;;
        35|52|56) echo tls_eof ;;
        7|97) echo connect ;;
        *) echo "rc_$1" ;;
    esac
}

# sample <kind> [curl args... ending in URL]; prints "kind code total ttfb" or "kind failed reason".
sample() {
    local kind=$1 rc=0 info code ul dl total ttfb reason
    shift
    info=$("$CURL" -q -4 -sS --max-time "$timeout" --socks5-hostname "127.0.0.1:$port" \
        -w '%{http_code} %{size_upload} %{size_download} %{time_total} %{time_starttransfer}' \
        -o /dev/null "$@" 2>/dev/null) || rc=$?
    if [ "$rc" -ne 0 ]; then
        reason=$(classify_rc "$rc")
        echo "$kind failed $reason"
        return 1
    fi
    set -- $info
    code=${1:-000}; ul=${2:-0}; dl=${3:-0}; total=${4:-0}; ttfb=${5:-0}
    case "$kind" in
        up)
            if [ "$code" = 200 ] && [ "$ul" = 393216 ]; then
                echo "$kind $code $total $ttfb"; return 0
            fi
            if [ "$code" = 200 ]; then reason="short_$code"; else reason="http_$code"; fi
            echo "$kind failed $reason"; return 1
            ;;
        gdown)
            if [ "$code" = 206 ] && [ "$dl" = 393216 ]; then
                echo "$kind $code $total $ttfb"; return 0
            fi
            if [ "$code" = 206 ]; then reason="short_$code"; else reason="http_$code"; fi
            echo "$kind failed $reason"; return 1
            ;;
        g204_1|g204_2|cp204)
            if [ "$code" = 204 ]; then echo "$kind $code $total $ttfb"; return 0; fi
            echo "$kind failed http_$code"; return 1
            ;;
        gai)
            if [ "$code" = 200 ] || [ "$code" = 404 ]; then echo "$kind $code $total $ttfb"; return 0; fi
            echo "$kind failed http_$code"; return 1
            ;;
        openai|docker)
            if [ "$code" = 401 ] || [ "$code" = 200 ]; then echo "$kind $code $total $ttfb"; return 0; fi
            echo "$kind failed http_$code"; return 1
            ;;
        *)
            if [ "$code" = 200 ] || [ "$code" = 404 ]; then echo "$kind $code $total $ttfb"; return 0; fi
            echo "$kind failed http_$code"; return 1
            ;;
    esac
}

leg() {
    sample "$@" >> "$out" 2>/dev/null
}

finish_fail() {
    cat "$out"
    echo "result 1 0 failed"
    exit 1
}

if [ "$profile" = held ]; then
    info=$("$CURL" -q -4 -sI --max-time 5 --socks5-hostname "127.0.0.1:$port" \
        -w '%{http_code} %{time_total}' -o /dev/null "$IAP1_URL" 2>/dev/null) || {
        echo "held failed unreachable"
        echo "result 0 0 held"
        exit 0
    }
    set -- $info
    echo "held ${1:-000} ${2:-0}"
    echo "result 0 0 held"
    exit 0
fi

timeout=6
[ "$profile" = iap_full ] && timeout=10

# ---- iap_full: full Google IAP + auxiliary upload (mirrors gcloud quality.sh) ----
if [ "$profile" = iap_full ]; then
    leg iap1 "$IAP1_URL" || finish_fail
    leg iap2 "$IAP1_URL" || finish_fail
    leg mtls "$MTLS_URL" || finish_fail
    leg compute "$COMPUTE_URL" || finish_fail
    leg gdown -r 0-393215 "$GDOWN_URL" || finish_fail
    up_rc=0
    dd if=/dev/urandom bs=16384 count=24 2>/dev/null |
        sample up -H 'Content-Type: application/octet-stream' --data-binary @- "$UP_URL" >> "$out" || up_rc=$?
    mg=$(slo max_google_sec 2.0)
    mb=$(slo max_bulk_sec 4.0)
    ms=$(slo max_score 20000)
    res=$(awk -v up_rc="$up_rc" -v mg="$mg" -v mb="$mb" -v ms="$ms" '
        $2 ~ /^[0-9]+$/ { v[$1] = $3 + 0 }
        END {
            if (!("iap1" in v) || !("iap2" in v) || !("mtls" in v) || !("compute" in v) || !("gdown" in v)) {
                print "1 0 invalid"; exit
            }
            im = (v["iap1"] > v["iap2"] ? v["iap1"] : v["iap2"]);
            if (up_rc != 0) {
                print "3 " (int(1000 * (3 * v["gdown"] + 2 * im + v["mtls"] + v["compute"])) + 30000) " degraded_up";
                exit;
            }
            if (!("up" in v) || v["up"] <= 0) { print "1 0 invalid"; exit }
            s = int(1000 * (3 * v["gdown"] + 3 * v["up"] + 2 * im + v["mtls"] + v["compute"]));
            if (v["iap1"] <= mg && v["iap2"] <= mg && v["mtls"] <= mg && v["compute"] <= mg &&
                v["gdown"] <= mb && v["up"] <= mb && s <= ms)
                print "0 " s " pass";
            else
                print "3 " s " degraded";
        }' "$out")
    set -- $res
    cat "$out"
    echo "result $1 ${2:-0} ${3:-invalid}"
    exit "${1:-1}"
fi

# ---- iap_head: light tick reachability only (no score, no bulk transfer) ----
if [ "$profile" = iap_head ]; then
    leg iap1 "$IAP1_URL" || finish_fail
    leg compute "$COMPUTE_URL" || finish_fail
    cat "$out"
    echo "result 0 0 pass"
    exit 0
fi

# ---- fast base legs shared by fast and *_light ----
base_fail=0
leg g204_1 "$G204_URL" || base_fail=1
leg g204_2 "$G204_URL" || base_fail=1

if [ "$profile" = fast ]; then
    if [ "$base_fail" = 1 ]; then
        leg cp204 "$CP204_URL" || :
        finish_fail
    fi
    ml=$(slo max_leg_sec 2.0)
    ms=$(slo max_score 8000)
    res=$(awk -v ml="$ml" -v ms="$ms" '
        $2 ~ /^[0-9]+$/ { v[$1] = $3 + 0 }
        END {
            if (!("g204_1" in v) || !("g204_2" in v) || v["g204_1"] <= 0 || v["g204_2"] <= 0) {
                print "1 0 invalid"; exit
            }
            s = int(1000 * (v["g204_1"] + 3 * v["g204_2"]));
            if (v["g204_1"] <= ml && v["g204_2"] <= ml && s <= ms) print "0 " s " pass";
            else print "3 " s " degraded";
        }' "$out")
    set -- $res
    cat "$out"
    echo "result $1 ${2:-0} ${3:-invalid}"
    exit "${1:-1}"
fi

# ---- *_light: fast base legs + one service leg ----
svc_url=""
svc_kind=""
case "$profile" in
    google_light) svc_kind=gai; svc_url=$GAI_URL ;;
    ai_light) svc_kind=openai; svc_url=$OPENAI_URL ;;
    docker_light) svc_kind=docker; svc_url=$DOCKER_URL ;;
esac

svc_fail=0
leg "$svc_kind" "$svc_url" || svc_fail=1
if [ "$base_fail" = 1 ] || [ "$svc_fail" = 1 ]; then
    finish_fail
fi
ml=$(slo max_leg_sec 2.5)
ms=$(slo max_score 10000)
res=$(awk -v k="$svc_kind" -v ml="$ml" -v ms="$ms" '
    $2 ~ /^[0-9]+$/ { v[$1] = $3 + 0 }
    END {
        if (!("g204_1" in v) || !("g204_2" in v) || !(k in v) ||
            v["g204_1"] <= 0 || v["g204_2"] <= 0 || v[k] <= 0) {
            print "1 0 invalid"; exit
        }
        s = int(1000 * (v["g204_1"] + 2 * v["g204_2"] + 2 * v[k]));
        if (v["g204_1"] <= ml && v["g204_2"] <= ml && v[k] <= ml && s <= ms) print "0 " s " pass";
        else print "3 " s " degraded";
    }' "$out")
set -- $res
cat "$out"
echo "result $1 ${2:-0} ${3:-invalid}"
exit "${1:-1}"
