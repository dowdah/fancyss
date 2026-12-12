#!/bin/sh
for unit in camera-uploader camera-viewing-uploader camera-recorder mediamtx camera-live-relay; do
    echo "$unit"
    systemctl show "$unit" -p MainPID -p NRestarts -p ActiveState
done
curl -fsS --max-time 8 http://127.0.0.1:8080/healthz | python3 -c 'import json,sys
x=json.load(sys.stdin)["end_to_end"];p=x["pipeline_metrics"]; print(x["status"],x["updated_at"],p["queues_updated_at"])
for name,q in p["queues"].items():print(name,q["last_verified_at"],q["pending"])'
