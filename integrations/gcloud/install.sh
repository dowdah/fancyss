#!/bin/sh
# Run from a freshly transferred directory on the router after validating the route.
set -eu
set -o pipefail
umask 077
export PATH=/koolshare/bin:/bin:/usr/bin:/usr/sbin:/sbin
src=${0%/*}
dest=/jffs/scripts/gcloud-shunt
hook=/jffs/scripts/services-start
line='/bin/sh /jffs/scripts/gcloud-shunt/boot.sh'
state=/tmp/fss-gcloud-quality
[ ! -e "$dest" ] && [ -f "$hook" ] && [ ! -L "$hook" ] || exit 1
if grep -Fq "$line" "$hook" || cru l | grep -q fss_gcloud_quality;then exit 1;fi
/bin/sh "$src/router.sh" status >/dev/null
for f in router.sh candidate.sh quality.sh monitor.sh boot.sh anytls_guard.sh;do /bin/sh -n "$src/$f";done
mkdir "$dest"
cp -p "$hook" "$dest/services-start.before"
for f in router.sh candidate.sh quality.sh monitor.sh boot.sh anytls_guard.sh;do
    cp "$src/$f" "$dest/$f"
    chmod 700 "$dest/$f"
done
if [ -f "$src/policy.conf" ]; then
    cp "$src/policy.conf" "$dest/policy.conf"
    chmod 600 "$dest/policy.conf"
fi
next=$dest/services-start.new
cp -p "$hook" "$next"
printf '\n%s\n' "$line" >>"$next"
/bin/sh -n "$next"
cmp -s "$hook" "$dest/services-start.before"
mkdir -p "$state"
# Seed ranking hints only. No saved result can substitute for fresh admission tests.
if [ -n "${1:-}" ];then
    now=$(cut -d. -f1 /proc/uptime)
    for n in $(dbus get fss_node_order|tr , ' ');do
        case "$n" in ''|*[!0-9]*) continue;;esac
        [ -s "$1/q$n" ] || continue
        awk -v t="$now" '$1=="iap1"{i1=$3} $1=="iap2"{i2=$3} $1=="mtls"{m=$3}
           $1=="compute"{c=$3} $1=="gdown"{gd=$3} $1=="up"{u=$3}
           END{if(i1>0&&i2>0&&m>0&&c>0&&gd>0&&u>0){im=(i1>i2?i1:i2); printf "%s %d\n",t,1000*(3*gd+3*u+2*im+m+c)}}' \
           "$1/q$n" >"$state/score.$n"
    done
fi
mv "$next" "$hook"
if ! /bin/sh "$dest/boot.sh" ensure || ! cru l | grep -F "$dest/monitor.sh auto" | grep -q fss_gcloud_quality;then
    cru d fss_gcloud_quality >/dev/null 2>&1 || :
    cp -p "$dest/services-start.before" "$hook"
    echo "schedule registration failed" >&2
    exit 1
fi
/bin/sh "$dest/boot.sh" start
echo scheduled
