#!/bin/sh
set -eu
umask 077
export PATH=/bin:/usr/bin:/usr/sbin:/sbin:/koolshare/bin
cd /tmp/f366
f=/koolshare/scripts/ss_webtest.sh
mem(){ awk '/MemAvailable:/{print $2}' /proc/meminfo; }
procs(){ for n in xray anytls-zig smartdns airdns;do p=$(pidof "$n");awk '{print $1,$22}' "/proc/$p/stat"; done; }
[ "$(dbus get ss_basic_version_local)" = 3.6.6 ]
[ "$(dbus get ss_basic_latency_val)" = 2 ]
[ ! -f /tmp/webtest.lock ]
/bin/sh /jffs/f366/acl.sh live
procs >bench.before
low=$(mem)
[ "$low" -ge 81920 ] || exit 12
start=$(date +%s)
case "$1" in
small) /bin/sh "$f" group_webtest 3.5.11 >bench.small.log 2>&1 ;;
cancel|one|two) /bin/sh "$f" manual_webtest >"bench.$1.log" 2>&1 ;;
*) exit 2 ;;
esac
[ -e /tmp/webtest.lock ] || exit 3
abort=0
while [ -f /tmp/webtest.lock ];do
    free=$(mem)
    [ "$free" -ge "$low" ] || low=$free
    seconds=$(($(date +%s)-start))
    if [ "$low" -lt 49152 ] || [ "$seconds" -ge 120 ];then abort=1;fi
    if [ "$abort" = 1 ] || { [ "$1" = cancel ] && [ "$seconds" -ge 3 ] && [ -s /tmp/fancyss_webtest/webtest.state ]; };then
        /bin/sh "$f" ws_stop_batch >bench.stop.log 2>&1
        break
    fi
    usleep 250000
done
echo "$1 seconds=$(($(date +%s)-start)) low_kib=$low abort=$abort"
sleep 3
[ ! -e /tmp/webtest.lock ]
[ -z "$(pidof wt-xray wt-anytls-zig || :)" ]
procs >bench.after
cmp -s bench.before bench.after
awk -F '>' -v mode="$1" '
$1~/^[0-9]+$/ && (mode!="small"||$1==3||$1==5||$1==11){a[$1]=$2}
END{for(i in a){n++;if(a[i]~/^[0-9]+$/){ok++; if(!min||a[i]<min)min=a[i]; if(a[i]+0>max)max=a[i]+0}
else if(a[i]=="stopped"||a[i]=="canceled")stop++; else if(a[i]=="failed")fail++;else if(a[i]=="timeout")timeout++;else misc++}
print "nodes",n,"ok",ok+0,"stopped",stop+0,"failed",fail+0,"timeout",timeout+0,"other",misc+0,"ms",min,max
if(n!=(mode=="small"?3:20)|| (mode=="cancel" && !stop))exit 1}' /tmp/upload/webtest.txt
[ "$abort" = 0 ]
