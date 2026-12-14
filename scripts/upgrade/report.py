"""Aggregate Pi evidence with explicit sampling windows and no addresses."""
import argparse
from collections import Counter
import json
from pathlib import Path
import statistics


def rows(path, start, end):
    for line in Path(path).read_text().splitlines(keepends=True):
        if line.endswith('\n'):
            data=json.loads(line)
            if start <= data['at'] <= end:
                yield data


def stats(samples, head):
    if not samples:
        return {}
    hosts={}
    elapsed=samples[-1]['at']-samples[0]['at']
    gap=max((b['at']-a['at'] for a,b in zip(samples,samples[1:])),default=0)
    for host in sorted(set(samples[0])-{'at'}):
        values=[r[host] for r in samples]
        failures=Counter()
        times=[]
        streak=longest=0
        for v in values:
            success = (v[0]==0 and v[1].startswith(('2','3')) and v[2]=='0'
                       if head else v[0].startswith(('2','3')))
            if success:
                times.append(float(v[-1]))
                streak=0
            else:
                streak+=1
                longest=max(longest,streak)
                failures[str(v[0])]+=1
        hosts[host]=dict(ok=len(times),streak=longest,errors=dict(failures),
                         median=round(statistics.median(times),3) if times else None)
    return dict(n=len(samples),elapsed=elapsed,gap=gap,hosts=hosts)


if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('start',type=int)
    parser.add_argument('end',type=int,nargs='?',default=2**62)
    args=parser.parse_args()
    for filename in ['during.jsonl','head.jsonl']:
        data=list(rows(filename,args.start,args.end))
        print(filename,json.dumps(stats(data,filename=='head.jsonl')))
    for filename in ['dns.log','udp.log']:
        counts=Counter()
        stamp=0
        for line in Path(filename).read_text().splitlines():
            if line.isdigit():
                stamp=int(line)
            elif args.start<=stamp<=args.end:
                parts=line.split()
                if len(parts)>=6 and parts[1]=='rcode':
                    counts[(parts[0],parts[2],int(parts[4])>0)]+=1
                elif len(parts)==2:
                    counts[(parts[0],parts[1])]+=1
        print(filename,dict(counts))
