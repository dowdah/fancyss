#!/bin/sh
# Profile probes over one local AnyTLS loopback SOCKS port.
# Exit codes: 0 = strict pass, 1 = hard failure, 3 = soft degraded.
# Usage: probes.sh <port> <fast|google_light|ai_light|docker_light|default_full|docker_full|iap_head|iap_full|held>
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
    fast|google_light|ai_light|docker_light|default_full|docker_full|iap_head|iap_full|held) ;;
    *) exit 2 ;;
esac

CURL=${SG_CURL:-curl-fancyss}
GAI_URL=${SG_GAI_URL:-https://generativelanguage.googleapis.com/}
OPENAI_URL=${SG_OPENAI_URL:-https://api.openai.com/v1/models}
DOCKER_URL=${SG_DOCKER_URL:-https://registry-1.docker.io/v2/}
GDOWN_URL=${SG_GDOWN_URL:-https://dl.google.com/chrome/mac/universal/stable/GGRO/googlechrome.dmg}
CFDOWN_URL=${SG_CFDOWN_URL:-https://speed.cloudflare.com/__down?bytes=262144}
UP_URL=${SG_UP_URL:-https://speed.cloudflare.com/__up}
G204_URL=${SG_G204_URL:-https://www.gstatic.com/generate_204}
CP204_URL=${SG_CP204_URL:-https://cp.cloudflare.com/generate_204}
IAP1_URL=${SG_IAP1_URL:-https://tunnel.cloudproxy.app/}
MTLS_URL=${SG_MTLS_URL:-https://mtls.tunnel.cloudproxy.app/}
COMPUTE_URL=${SG_COMPUTE_URL:-https://compute.googleapis.com/}
CONN_TIMEOUT=${SG_CONNECT_TIMEOUT:-4}

mkdir -p "$SG_STATE"
out="$SG_STATE/probes.$$.txt"
: > "$out" || exit 2
trap 'rm -f "$out"' EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

TAB=$(printf '\t')
slo_leg=""
slo_ttfb=""
slo_body=""
slo_bulk=""
slo_google=""
slo_score=""
slo_line=$(jq -r --arg p "$profile" '
    (.slo[$p] // {}) as $s |
    [ ($s.max_leg_sec // 0), ($s.max_ttfb_sec // 0), ($s.max_body_sec // 0),
      ($s.max_bulk_sec // 0), ($s.max_google_sec // 0), ($s.max_score // 0) ]
    | map(tostring) | join("\t")' "$SG_POLICY" 2>/dev/null || echo "")
if [ -n "$slo_line" ]; then
    IFS=$TAB read -r slo_leg slo_ttfb slo_body slo_bulk slo_google slo_score <<EOF
$slo_line
EOF
fi
slo_or() {
    local v=$1 d=$2
    if [ -n "$v" ] && [ "$v" != "0" ]; then echo "$v"; else echo "$d"; fi
}

classify_rc() {
    case "$1" in
        18) echo partial_file ;;
        28) echo timeout ;;
        35|52|56) echo tls_eof ;;
        55) echo send_error ;;
        60) echo tls_cert ;;
        7|97) echo connect ;;
        92) echo http2_stream ;;
        *) echo "rc_$1" ;;
    esac
}

is_num() {
    case "${1:-}" in ''|*[!0-9]*) return 1 ;; esac
    return 0
}

# sample <kind> [curl args... ending in URL]
# Return codes: 0 = pass, 1 = hard fail, 4 = partial timeout (gdown/cfdown), 5 = origin HTTP error (gdown/cfdown)
sample() {
    local kind=$1 rc=0 info code ul dl total ttfb reason ok_code expected
    shift
    info=$("$CURL" -q -4 -sS --connect-timeout "$CONN_TIMEOUT" --max-time "$timeout" \
        --socks5-hostname "127.0.0.1:$port" \
        -w '%{http_code} %{size_upload} %{size_download} %{time_total} %{time_starttransfer}' \
        -o /dev/null "$@" 2>/dev/null) || rc=$?
    set -- $info
    code=${1:-000}; ul=${2:-0}; dl=${3:-0}; total=${4:-0}; ttfb=${5:-0}
    case "$kind" in
        gdown|cfdown)
            if [ "$kind" = gdown ]; then
                ok_code=206; expected=393216
            else
                ok_code=200; expected=262144
            fi
            if [ "$rc" -eq 0 ]; then
                if [ "$code" = "$ok_code" ] && [ "$dl" = "$expected" ]; then
                    echo "$kind $code $total $ttfb $dl"; return 0
                fi
                if [ "$code" = "$ok_code" ]; then
                    reason="short_$code"
                    echo "$kind failed $reason"; return 1
                fi
                reason="http_$code"
                echo "$kind failed $reason"
                case "$code" in
                    404|410|429|5[0-9][0-9]) return 5 ;;
                    *) return 1 ;;
                esac
            fi
            if [ "$rc" -eq 28 ] && [ "$code" = "$ok_code" ] && is_num "$dl" && [ "$dl" -gt 0 ]; then
                echo "${kind}_partial $code $total $ttfb $dl"; return 4
            fi
            reason=$(classify_rc "$rc")
            echo "$kind failed $reason"; return 1
            ;;
        up)
            if [ "$rc" -ne 0 ]; then
                reason=$(classify_rc "$rc")
                echo "$kind failed $reason"; return 1
            fi
            if [ "$code" = 200 ] && [ "$ul" = 393216 ]; then
                echo "$kind $code $total $ttfb"; return 0
            fi
            if [ "$code" = 200 ]; then reason="short_$code"; else reason="http_$code"; fi
            echo "$kind failed $reason"; return 1
            ;;
        g204_1|g204_2|cp204)
            if [ "$rc" -ne 0 ]; then
                reason=$(classify_rc "$rc")
                echo "$kind failed $reason"; return 1
            fi
            if [ "$code" = 204 ]; then echo "$kind $code $total $ttfb"; return 0; fi
            echo "$kind failed http_$code"; return 1
            ;;
        gai)
            if [ "$rc" -ne 0 ]; then
                reason=$(classify_rc "$rc")
                echo "$kind failed $reason"; return 1
            fi
            if [ "$code" = 200 ] || [ "$code" = 404 ]; then echo "$kind $code $total $ttfb"; return 0; fi
            echo "$kind failed http_$code"; return 1
            ;;
        openai|docker)
            if [ "$rc" -ne 0 ]; then
                reason=$(classify_rc "$rc")
                echo "$kind failed $reason"; return 1
            fi
            if [ "$code" = 401 ] || [ "$code" = 200 ]; then echo "$kind $code $total $ttfb"; return 0; fi
            echo "$kind failed http_$code"; return 1
            ;;
        *)
            if [ "$rc" -ne 0 ]; then
                reason=$(classify_rc "$rc")
                echo "$kind failed $reason"; return 1
            fi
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
    info=$("$CURL" -q -4 -sI --connect-timeout "$CONN_TIMEOUT" --max-time 5 --socks5-hostname "127.0.0.1:$port" \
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
    mg=$(slo_or "$slo_google" 2.0)
    mb=$(slo_or "$slo_bulk" 4.0)
    ms=$(slo_or "$slo_score" 20000)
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

# ---- default_full / docker_full: pure-body throughput probes with cfdown error fallback ----
if [ "$profile" = default_full ] || [ "$profile" = docker_full ]; then
    if [ "$profile" = default_full ]; then
        sec_key=g204_2
        timeout=5
        if ! leg g204_1 "$G204_URL"; then
            timeout=3; leg cp204 "$CP204_URL" || :
            finish_fail
        fi
        timeout=5
        if ! leg g204_2 "$G204_URL"; then
            timeout=3; leg cp204 "$CP204_URL" || :
            finish_fail
        fi
        ml=$(slo_or "$slo_leg" 2.0)
        mt=$(slo_or "$slo_ttfb" 2.0)
        mb=$(slo_or "$slo_body" 1.6)
        mk=$(slo_or "$slo_bulk" 2.5)
        ms=$(slo_or "$slo_score" 10500)
    else
        sec_key=docker
        timeout=5
        leg g204_1 "$G204_URL" || finish_fail
        timeout=5
        leg docker "$DOCKER_URL" || finish_fail
        ml=$(slo_or "$slo_leg" 2.5)
        mt=$(slo_or "$slo_ttfb" 2.0)
        mb=$(slo_or "$slo_body" 1.6)
        mk=$(slo_or "$slo_bulk" 2.5)
        ms=$(slo_or "$slo_score" 11500)
    fi

    timeout=8
    gdown_rc=0
    leg gdown -r 0-393215 "$GDOWN_URL" || gdown_rc=$?
    cfdown_rc=99
    if [ "$gdown_rc" -ne 0 ]; then
        timeout=6
        cfdown_rc=0
        leg cfdown "$CFDOWN_URL" || cfdown_rc=$?
    fi

    res=$(awk -v sec_key="$sec_key" -v gd_rc="$gdown_rc" -v cf_rc="$cfdown_rc" \
        -v ml="$ml" -v mt="$mt" -v mb="$mb" -v mk="$mk" -v ms="$ms" '
        function eval_full(k, scale,    tot, ttfb, body, body_eq, tot_eq, s, ok) {
            tot = v_tot[k]; ttfb = v_ttfb[k];
            body = (tot > ttfb ? tot - ttfb : 0.05);
            body_eq = body * scale;
            tot_eq = ttfb + body_eq;
            s = int(1000 * (v_tot["g204_1"] + 2 * v_tot[sec_key] + ttfb + 5 * body_eq));
            ok = (v_tot["g204_1"] <= ml && v_tot[sec_key] <= ml && ttfb <= mt && body_eq <= mb && tot_eq <= mk && s <= ms);
            res_s = s; res_ok = ok;
        }
        function eval_partial(k,    tot, ttfb, dl, tx, bps, body_eq) {
            tot = v_tot[k]; ttfb = v_ttfb[k]; dl = v_dl[k];
            tx = (tot - ttfb > 0.2 ? tot - ttfb : 0.2);
            bps = dl / tx;
            if (bps < 10240) bps = 10240;
            body_eq = 393216.0 / bps;
            if (body_eq > 12.0) body_eq = 12.0;
            return int(1000 * (v_tot["g204_1"] + 2 * v_tot[sec_key] + ttfb + 5 * body_eq));
        }
        $2 ~ /^[0-9]+$/ {
            v_tot[$1] = $3 + 0;
            v_ttfb[$1] = $4 + 0;
            v_dl[$1] = $5 + 0;
        }
        END {
            if (!("g204_1" in v_tot) || !(sec_key in v_tot) || v_tot["g204_1"] <= 0 || v_tot[sec_key] <= 0) {
                print "1 0 invalid"; exit;
            }
            if (gd_rc == 0) {
                if (!("gdown" in v_tot)) { print "1 0 invalid"; exit }
                eval_full("gdown", 1.0);
                if (res_ok) print "0 " res_s " pass";
                else print "3 " res_s " degraded";
                exit;
            }
            if (gd_rc == 5) {
                if (cf_rc == 0 && ("cfdown" in v_tot)) {
                    eval_full("cfdown", 1.5);
                    if (res_ok) print "0 " res_s " pass_fallback";
                    else print "3 " res_s " degraded";
                } else if (cf_rc == 4 && ("cfdown_partial" in v_tot)) {
                    print "3 " eval_partial("cfdown_partial") " degraded";
                } else {
                    print "1 0 failed";
                }
                exit;
            }
            if (gd_rc == 4) {
                if (!("gdown_partial" in v_tot)) { print "1 0 invalid"; exit }
                s_gd = eval_partial("gdown_partial");
                if (cf_rc == 0 && ("cfdown" in v_tot)) {
                    eval_full("cfdown", 1.5);
                    if (res_ok) print "3 " (res_s + 8000) " degraded_gdown";
                    else print "3 " (s_gd > res_s ? s_gd : res_s) " degraded";
                } else if (cf_rc == 4 && ("cfdown_partial" in v_tot)) {
                    s_cf = eval_partial("cfdown_partial");
                    print "3 " (s_gd > s_cf ? s_gd : s_cf) " degraded";
                } else {
                    print "3 " s_gd " degraded";
                }
                exit;
            }
            # Other gdown failure (transport error, zero-byte timeout, short read)
            if (cf_rc == 0 && ("cfdown" in v_tot)) {
                eval_full("cfdown", 1.5);
                if (res_ok) print "3 " (res_s + 8000) " degraded_gdown";
                else print "3 " res_s " degraded";
            } else if (cf_rc == 4 && ("cfdown_partial" in v_tot)) {
                print "3 " eval_partial("cfdown_partial") " degraded";
            } else {
                print "1 0 failed";
            }
        }' "$out")
    set -- $res
    cat "$out"
    echo "result $1 ${2:-0} ${3:-invalid}"
    exit "${1:-1}"
fi

# ---- fast base legs shared by fast and *_light (fail-fast on g204_1) ----
if [ "$profile" = fast ]; then
    if ! leg g204_1 "$G204_URL"; then
        timeout=3; leg cp204 "$CP204_URL" || :
        finish_fail
    fi
    if ! leg g204_2 "$G204_URL"; then
        timeout=3; leg cp204 "$CP204_URL" || :
        finish_fail
    fi
    ml=$(slo_or "$slo_leg" 2.0)
    ms=$(slo_or "$slo_score" 8000)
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

# ---- *_light: fast base legs + one service leg (fail-fast) ----
leg g204_1 "$G204_URL" || finish_fail
leg g204_2 "$G204_URL" || finish_fail

svc_url=""
svc_kind=""
case "$profile" in
    google_light) svc_kind=gai; svc_url=$GAI_URL ;;
    ai_light) svc_kind=openai; svc_url=$OPENAI_URL ;;
    docker_light) svc_kind=docker; svc_url=$DOCKER_URL ;;
esac

leg "$svc_kind" "$svc_url" || finish_fail
ml=$(slo_or "$slo_leg" 2.5)
ms=$(slo_or "$slo_score" 10000)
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
