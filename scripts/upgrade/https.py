"""Supplement the original 7 s status probes with full TLS HEAD transactions on the Pi."""
import concurrent.futures
import json
from pathlib import Path
import subprocess
import sys
import time

HOSTS = ['www.baidu.com', 'www.cloudflare.com', 'www.google.com', 'www.youtube.com']


def request(host):
    result = subprocess.run([
        'curl','-q','--noproxy','*','-4','-IsS','--max-time','13',
        '-o','/dev/null','-w','%{http_code} %{ssl_verify_result} %{time_namelookup} '
        '%{time_appconnect} %{time_total}', 'https://'+host+'/'
    ], capture_output=True, text=True)
    return [result.returncode, *result.stdout.split()]


def sample(gateway):
    route = subprocess.check_output(['ip','-4','route','show','default'],text=True)
    if route.split()[:3] != ['default','via',gateway]:
        raise SystemExit('Route mismatch')
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        for i in range(480):
            if Path('end').exists():
                break
            start = time.monotonic()
            print(json.dumps(dict(at=int(time.time()),**dict(zip(HOSTS,pool.map(request,HOSTS))))),flush=True)
            time.sleep(max(0,15-time.monotonic()+start))


if __name__ == '__main__':
    sample(sys.argv[1])
