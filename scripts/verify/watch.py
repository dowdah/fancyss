"""Follow a running LAN sampling job until the stability window ends or it stalls."""
import argparse
import json
import time
from pathlib import Path
from accept import healthy
from summarize import summarize

def monitor(path,start,seconds):
    while True:
        lines=path.read_text().splitlines(keepends=True)
        series=[json.loads(line) for line in lines if line.endswith('\n')]
        series=[row for row in series if row['at']>=start]
        if not series or time.time()-series[-1]['at']>50:
            raise SystemExit('Probe stalled or no samples in window')
        if len(series)>=3 and not any(map(healthy,series[-3:])):
            raise SystemExit('Three consecutive unhealthy LAN samples')
        if series[-1]['at']-start>=seconds:
            print(json.dumps(summarize(series)))
            return
        time.sleep(12)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('file',type=Path)
    p.add_argument('start',type=int)
    p.add_argument('--seconds',type=int,default=1800)
    args=p.parse_args()
    monitor(args.file,args.start,args.seconds)
