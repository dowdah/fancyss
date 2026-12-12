"""Measure resolver availability once per second from the LAN during a guarded restart."""
import concurrent.futures
import json
import os
import socket
import sys
import time

def ask(name):
    tx=os.urandom(2)
    wire=b''.join(bytes([len(part)])+part.encode() for part in name.split('.'))
    q=tx+bytes.fromhex('01000001000000000000')+wire+bytes.fromhex('0000010001')
    try:
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
            s.settimeout(.95)
            s.connect((sys.argv[1],53))
            s.send(q)
            r=s.recv(2048)
            return int(len(r)>12 and r[:2]==tx and r[3]&15==0 and int.from_bytes(r[6:8],'big')>0)
    except OSError:
        return 0

if __name__=='__main__':
    start=time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        for n in range(165):
            t=int(time.time())
            print(json.dumps([t,*pool.map(ask,('www.baidu.com','www.google.com','www.youtube.com'))]),flush=True)
            time.sleep(max(0,start+n+1-time.monotonic()))
