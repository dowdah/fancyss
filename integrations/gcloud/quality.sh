#!/bin/sh
# Each call uses one AnyTLS loopback listener. Never read node credentials.
# Exit codes: 0 = all legs passed, 1 = Google leg failed, 3 = Google passed but aux upload failed.
set -eu
set -o pipefail
umask 077
export PATH=/koolshare/bin:/bin:/usr/bin:/usr/sbin:/sbin
port=$1
case "$port" in ''|*[!0-9]*) exit 2;; esac
[ "$port" -ge 1024 ] && [ "$port" -le 65535 ] || exit 2
gdown_url=${GC_GDOWN_URL:-https://dl.google.com/chrome/mac/universal/stable/GGRO/googlechrome.dmg}

classify_rc(){
    case "$1" in
        28) echo timeout ;;
        35|52|56) echo tls_eof ;;
        7|97) echo connect ;;
        *) echo "rc_$1" ;;
    esac
}

sample(){
    local kind=$1 rc=0 info code ul dl total ttfb reason
    shift
    info=$(curl-fancyss -q -4 -sS --max-time 10 --socks5-hostname "127.0.0.1:$port" \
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
                echo "$kind $code $total $ttfb"
                return 0
            fi
            if [ "$code" = 200 ]; then reason="short_$code"; else reason="http_$code"; fi
            echo "$kind failed $reason"
            return 1
            ;;
        gdown)
            if [ "$code" = 206 ] && [ "$dl" = 393216 ]; then
                echo "$kind $code $total $ttfb"
                return 0
            fi
            if [ "$code" = 206 ]; then reason="short_$code"; else reason="http_$code"; fi
            echo "$kind failed $reason"
            return 1
            ;;
        *)
            if [ "$code" = 404 ] || [ "$code" = 200 ]; then
                echo "$kind $code $total $ttfb"
                return 0
            fi
            echo "$kind failed http_$code"
            return 1
            ;;
    esac
}

sample iap1 https://tunnel.cloudproxy.app/ || exit 1
sample iap2 https://tunnel.cloudproxy.app/ || exit 1
sample mtls https://mtls.tunnel.cloudproxy.app/ || exit 1
sample compute https://compute.googleapis.com/ || exit 1
sample gdown -r 0-393215 "$gdown_url" || exit 1
up_rc=0
dd if=/dev/urandom bs=16384 count=24 2>/dev/null |
    sample up -H 'Content-Type: application/octet-stream' --data-binary @- https://speed.cloudflare.com/__up || up_rc=$?
if [ "$up_rc" -ne 0 ]; then exit 3; fi
