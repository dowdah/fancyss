"""Summarize redacted LAN evidence, retaining failures in the denominator."""
import argparse, json, statistics
from pathlib import Path

def summarize(rows):
    if not rows:
        return {'rounds':0}
    summary={'rounds':len(rows),'start':rows[0]['at'],'last':rows[-1]['at']}
    for host in sorted(set(rows[0])-{'at'}):
        ok=[float(row[host][2]) for row in rows if row[host][0].startswith(('2','3'))]
        failures=[row['at'] for row in rows if not row[host][0].startswith(('2','3'))]
        summary[host]=dict(ok=len(ok),median_s=round(statistics.median(ok),3) if ok else None,
                           errors=len(failures),last_error=failures[-1] if failures else None)
    return summary

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('file',type=Path)
    p.add_argument('--since',type=int,default=0)
    args=p.parse_args()
    rows=[json.loads(line) for line in args.file.read_text().splitlines() if line]
    print(json.dumps(summarize([row for row in rows if row['at']>=args.since])))
