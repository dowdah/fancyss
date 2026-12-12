"""Address the router directly from a LAN probe, bypassing OS resolver fallback."""
import concurrent.futures
import os
import socket
import sys
import time

def query(host):
    tx=os.urandom(2)
    name=b''.join(bytes([len(s)])+s.encode() for s in host.split('.'))
    data=tx+bytes.fromhex('01000001000000000000')+name+bytes.fromhex('0000010001')
    start=time.monotonic()
    try:
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
            sock.settimeout(3)
            sock.connect((sys.argv[1],53))
            sock.send(data)
            resp=sock.recv(4096)
            if len(resp)<12 or tx!=resp[:2] or not resp[2]&128:
                raise ValueError('bad reply')
            print(host,'rcode',resp[3]&15,'answers',int.from_bytes(resp[6:8],'big'),
                  'ms',int((time.monotonic()-start)*1000))
    except (ValueError,OSError) as exc:
        print(host,type(exc).__name__)

if __name__=='__main__':
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        list(pool.map(query,['www.baidu.com','www.google.com','graph.microsoft.com',
                             'docker.io','www.youtube.com','files.1drv.com']))
