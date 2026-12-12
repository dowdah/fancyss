"""Run on the LAN Pi with paired SSH loopback forwards to the isolated resolvers."""
import concurrent.futures
import os,socket,struct,time

def recv(sock,size):
    buf=b''
    while len(buf)<size:
        part=sock.recv(size-len(buf))
        if not part:
            raise ConnectionError
        buf+=part
    return buf

def check(arg):
    port,name=arg
    q=os.urandom(2)+bytes.fromhex('01000001000000000000')+b''.join(bytes([len(s)])+s.encode() for s in name.split('.'))+bytes.fromhex('0000010001')
    try:
        with socket.create_connection(('127.0.0.1',port),timeout=2.5) as sock:
            sock.sendall(struct.pack('!H',len(q))+q)
            a=recv(sock,int.from_bytes(recv(sock,2),'big'))
            return f'{a[3]&15}/{int.from_bytes(a[6:8],"big")}' if a[:2]==q[:2] else 'invalid'
    except OSError as exc:
        return type(exc).__name__

with concurrent.futures.ThreadPoolExecutor(4) as pool:
    start=time.monotonic()
    for i in range(10):
        print(int(time.time()),*pool.map(check,[(port,h) for port in (39061,39062)
                                                 for h in ('www.baidu.com','www.google.com')]),flush=True)
        time.sleep(max(0,start+(i+1)*4-time.monotonic()))
