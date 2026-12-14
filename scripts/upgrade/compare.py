"""On the LAN Pi, compare two existing loopback SOCKS forwards with identical destinations."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import ipaddress
import socket
import subprocess
import sys
import time


def probe(host, address, port):
    opts = ['curl', '-q', '-4', '-IsS', '--max-time', '12',
            '--resolve', f'{host}:443:{address}', '--noproxy', '',
            '--proxy', f'socks5://127.0.0.1:{port}',
            '-o', '/dev/null', '-w', '%{http_code} %{ssl_verify_result} %{time_appconnect}',
            'https://'+host+'/']
    result = subprocess.run(opts, capture_output=True, text=True)
    code, verify, tls = result.stdout.split()
    if result.returncode:
        return 'curl%d_%s' % (result.returncode, 'after_tls' if float(tls) else 'before_tls')
    return code if verify == '0' else 'verify_error'


if __name__ == '__main__':
    route = subprocess.check_output(['ip','-4','route','show','default'], text=True)
    if route.split()[:3] != ['default','via',sys.argv[1]]:
        raise SystemExit('Gateway mismatch')
    ports = [int(p) for p in sys.argv[2:]]
    assert len(ports) == 2
    with ThreadPoolExecutor(2) as pool:
        for host in ['www.google.com','www.youtube.com']:
            addresses = list(dict.fromkeys(
                a[4][0] for a in socket.getaddrinfo(host,443,socket.AF_INET,socket.SOCK_STREAM)
                if ipaddress.ip_address(a[4][0]).is_global))
            if not addresses:
                raise SystemExit('No public A address')
            outcomes = Counter()
            for i in range(16):
                addr = addresses[i%len(addresses)]
                pair = tuple(pool.map(lambda p: probe(host,addr,p), ports))
                outcomes[pair] += 1
                time.sleep(1)
            print(host,len(addresses),dict(outcomes),flush=True)
