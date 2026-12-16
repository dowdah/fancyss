#!/bin/sh
# Start detached from a fresh LAN session only after guard arm + independent preflight.
set -eu
set -o pipefail
export PATH=/bin:/usr/bin:/usr/sbin:/sbin:/koolshare/bin
umask 077
R=/jffs/f368
T=/tmp/f368
cd "$T"
mark(){ echo "$(date +%s) $1" >>phase; }
[ ! -e phase ]
[ -e "$R/pending" ]
kill -0 "$(cat "$R/ready")"
[ "$(cat /proc/sys/kernel/random/boot_id)" = "$(cat "$R/tested")" ]
[ "$(cat "$R/limit")" -gt $(($(cut -d. -f1 /proc/uptime)+400)) ]
[ "$(dbus get ss_basic_shunt_hot_reload):$(dbus get ss_basic_status)" = 0:1 ]
[ ! -f /tmp/webtest.lock ]
[ -z "$(pidof iso-dns iso-core iso-zig || :)" ]
[ "$(awk '/MemAvailable:/{print $2}' /proc/meminfo)" -gt 81920 ]
[ "$(awk 'NR==1{s=$1} END{print $1-s}' samples)" -ge 600 ]
sha256sum -c tools.sha256 >tools.result
cp plan.sha256 original.plan
/bin/sh install.sh preflight >last-plan.log 2>&1
cmp -s original.plan plan.sha256
[ "$(curl -q --noproxy '*' -fsS --max-time 45 "$(cat "$R/url")" |sha256sum|cut -d' ' -f1)" = "$(cat "$R/digest")" ]
/bin/sh "$R/acl.sh" session
[ "$(/bin/sh "$R/identity.sh")" = "$(cat "$R/identity")" ]
for group in google_ai cm_recording_body docker_hub_pull;do
    sha256sum "/tmp/fancyss_shunt/rules/$group.domains" >>before.rules
done
cru l | grep -E '#(ssupdate|ssnodeupdate|sslatencyjob|airport_node_dns)#' | sort >before.cron
mark verified
for job in ssupdate ssnodeupdate sslatencyjob;do cru d "$job" || :;done
mark stopping
/bin/sh /koolshare/ss/ssconfig.sh stop >stop.log 2>&1
[ -z "$(pidof xray smartdns anytls-zig || :)" ]
pidof airdns >/dev/null
mark installing
/bin/sh install.sh install >install.log 2>&1
[ "$(/bin/sh "$R/identity.sh")" = "$(cat "$R/identity")" ]
[ "$(dbus get ss_basic_enable)" = 1 ]
mark starting
(umask 022; /bin/sh /koolshare/ss/ssconfig.sh restart) >start.log 2>&1
mark started
sleep 3
/bin/sh "$R/acl.sh" session
[ "$(/bin/sh "$R/identity.sh")" = "$(cat "$R/identity")" ]
sha256sum -c before.rules
cru l | grep -E '#(ssupdate|ssnodeupdate|sslatencyjob|airport_node_dns)#' | sort >after.cron
cmp -s before.cron after.cron
[ "$(dbus get ss_basic_status)" = 1 ]
[ "$(dbus get ss_basic_shunt_hot_reload)" = 0 ]
for svc in xray smartdns anytls-zig airdns;do [ "$(pidof "$svc"|wc -w)" = 1 ];done
sync
sleep 2
for part in /jffs /data; do [ "$(df -k "$part" |awk 'END{print $4}')" -ge 2048 ]; done
mark checked
