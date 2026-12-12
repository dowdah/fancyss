"""Run only on a LAN probe. No environment proxies or raw public IPs in output."""
import argparse
import concurrent.futures
import hashlib
import ipaddress
import json
import os
import socket
import struct
import subprocess
import time

def check(host):
    p = subprocess.run(['curl','-q','--noproxy','*','-4','-s','--max-time','7',
                        '-o','/dev/null','-w','%{http_code} %{time_namelookup} %{time_total}',
                        'https://'+host+'/'], capture_output=True, text=True)
    result = p.stdout.split()
    return result if len(result)==3 else ['000','0','0']

def stun(host,port):
    tx = os.urandom(12)
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
        sock.settimeout(4)
        sock.connect((host,port))
        sock.send(struct.pack('!HHI',1,0,0x2112a442)+tx)
        data=sock.recv(2048)
    if data[:2]!=b'\x01\x01' or data[4:20]!=bytes.fromhex('2112a442')+tx:
        raise ValueError('unexpected STUN response')
    i=20
    while i+4<=len(data):
        t,n=struct.unpack('!HH',data[i:i+4])
        if t in (1,32) and n>=8 and data[i+5]==1:
            addr=int.from_bytes(data[i+8:i+12],'big') ^ (0x2112a442 if t==32 else 0)
            return hashlib.sha256(str(ipaddress.ip_address(addr)).encode()).hexdigest()[:16]
        i+=4+((n+3)//4)*4
    raise ValueError('missing address')

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('gateway')
    p.add_argument('--count',type=int,default=1)
    p.add_argument('--interval',type=int,default=15)
    p.add_argument('--udp',action='store_true')
    args=p.parse_args()
    route=subprocess.check_output(['ip','-4','route','show','default'],text=True)
    if route.split()[:3]!=['default','via',args.gateway]:
        raise SystemExit('LAN probe default route mismatch')
    if args.udp:
        for host,port in [('stun.l.google.com',19302),('stun.cloudflare.com',3478)]:
            try:
                print(host,stun(host,port))
            except (OSError, ValueError) as exc:
                print(host,type(exc).__name__)
    else:
        hosts=['www.baidu.com','www.qq.com','www.google.com','www.youtube.com','www.cloudflare.com']
        with concurrent.futures.ThreadPoolExecutor(5) as pool:
            for i in range(args.count):
                start=time.monotonic()
                print(json.dumps(dict(at=int(time.time()),**dict(zip(hosts,pool.map(check,hosts))))),flush=True)
                if i+1<args.count:
                    time.sleep(max(0,args.interval-time.monotonic()+start))
