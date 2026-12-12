"""Require a recent series of good LAN samples, including one domestic destination."""
import json
from pathlib import Path
import time

def healthy(row):
    foreign=['www.google.com','www.youtube.com','www.cloudflare.com']
    return (row['www.baidu.com'][0].startswith(('2','3')) and
            sum(row[k][0].startswith(('2','3')) for k in foreign)>=2)

def ready(rows,now):
    rows=rows[-3:]
    if len(rows)!=3 or not 0<=now-rows[-1]['at']<=35:
        return False
    for prev,cur in zip(rows,rows[1:]):
        if not 0<cur['at']-prev['at']<=25:
            return False
    return all(map(healthy,rows))

if __name__=='__main__':
    records=[json.loads(line) for line in Path('during.jsonl').read_text().splitlines()]
    if not ready(records,time.time()):
        raise SystemExit('LAN not healthy or observations stale')
    print('fresh_lan_samples_ok',records[-1]['at'])
