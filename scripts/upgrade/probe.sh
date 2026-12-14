#!/bin/sh
set -eu
umask 077
p=scripts/verify
gw=$(ip -4 route show default|awk 'NR==1{print $3}')
[ "$gw" = "$1" ]
nohup python3 "$p"/lan.py "$gw" --count 720 --interval 15 >during.jsonl 2>probe.log </dev/null &
echo $! >lan.pid
nohup sh -c 'while [ ! -e end ]; do date +%s; python3 scripts/verify/dns.py "$1"; sleep 15; done' sh "$gw" >dns.log 2>&1 </dev/null &
echo $! >dns.pid
nohup sh -c 'while [ ! -e end ]; do date +%s; python3 scripts/verify/lan.py "$1" --udp; sleep 60; done' sh "$gw" >udp.log 2>&1 </dev/null &
echo $! >udp.pid
date +%s
