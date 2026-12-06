#!/usr/bin/env bash
# watch-job.sh — live status/progress/event/system/application for one job.
#
# Usage (a fallback; the app and bench print the same stream):
#   bash scripts/watch-job.sh                 # newest job under backend/jobs
#   bash scripts/watch-job.sh <job-id|path>
#
# Env: FOIL_API (default http://127.0.0.1:8002), FOIL_WATCH_INTERVAL (5)
set -o pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
API="${FOIL_API:-http://127.0.0.1:8002}"
INTERVAL="${FOIL_WATCH_INTERVAL:-5}"
JOB="${1:-}"
if [ -n "$JOB" ] && [ ! -d "$JOB" ]; then
    # Accept a bare job id as well as a path.
    JOB="$REPO_ROOT/backend/jobs/$JOB"
fi

if [ -z "$JOB" ]; then
    JOB="$(python3 - "$REPO_ROOT/backend/jobs" <<'PYV'
import os
import sys

root = sys.argv[1]
try:
    dirs = [d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d))]
except OSError:
    dirs = []
print(max((os.path.join(root, d) for d in dirs), key=os.path.getmtime) if dirs else "")
PYV
    )"
fi
if [ -z "$JOB" ]; then
    printf 'no job dirs under %s/backend/jobs\n' "$REPO_ROOT"
    exit 2
fi

exec python3 - "$API" "$INTERVAL" "$JOB" <<'PY'
import json
import sys
import time
import urllib.request
from pathlib import Path

api, interval, job = sys.argv[1], float(sys.argv[2]), Path(sys.argv[3]).resolve()
job_id = job.name
seen = set()


def fetch():
    with urllib.request.urlopen(f"{api}/api/jobs/{job_id}", timeout=5) as res:
        return json.load(res)


def number(value, digits=4):
    return f"{value:.{digits}f}" if isinstance(value, (int, float)) else "—"


def sci(value):
    return f"{value:.1e}" if isinstance(value, (int, float)) else "—"


def show(status):
    progress = status.get("progress") or {}
    system = status.get("system") or {}
    tool = status.get("tool") or ""
    print(f"status={status.get('status')} tool={tool} case={status.get('case_id') or job_id}")
    parts = [tool]
    if progress.get("time") is not None:
        parts.append(f"Time {progress['time']:g}")
    if progress.get("cd") is not None:
        parts.append(f"Cd {number(progress['cd'])}")
    if progress.get("cl") is not None:
        parts.append(f"Cl {number(progress['cl'])}")
    for field, data in list((progress.get("residuals") or {}).items())[:4]:
        parts.append(f"{field} {sci((data or {}).get('initial'))}")
    continuity = (progress.get("continuity") or {}).get("cumulative")
    if isinstance(continuity, (int, float)):
        parts.append(f"continuity {sci(continuity)}")
    if progress.get("execution_time") is not None:
        parts.append(f"exec {progress['execution_time']:.0f}s")
    print("progress " + " · ".join(parts))
    if system:
        sysparts = []
        if system.get("elapsed_s") is not None:
            sysparts.append(f"elapsed {system['elapsed_s']}s")
        if system.get("timeout_remaining_s") is not None:
            sysparts.append(f"timeout {system['timeout_remaining_s']}s left")
        if system.get("log_age_s") is not None:
            sysparts.append(f"log age {system['log_age_s']}s")
        if system.get("load1") is not None:
            sysparts.append(f"load {system['load1']}")
        if system.get("mem_available_kb") and system.get("mem_total_kb"):
            sysparts.append(
                f"mem {system['mem_available_kb'] / 1e6:.1f}/{system['mem_total_kb'] / 1e6:.1f} GB"
            )
        if system.get("disk_free_gb") is not None:
            sysparts.append(f"disk {system['disk_free_gb']} GB")
        if system.get("pid"):
            sysparts.append(f"pid {system['pid']} ({system.get('proc_state')})")
        print("system " + " · ".join(sysparts))
    for event in status.get("events") or []:
        if event.get("kind") == "progress":
            continue
        key = (event.get("at"), event.get("kind"), event.get("message"))
        if key in seen:
            continue
        seen.add(key)
        level = event.get("level") or "info"
        print(f"[{level}] {event.get('kind')}: {event.get('message') or event.get('error') or ''}")
        for line in (event.get("application") or [])[-4:]:
            print(f"    {line}")
    if status.get("stalled"):
        print(f"STALL {status.get('stall_seconds')}s in {tool}")
        tail = status.get("log_tail") or ""
        if tail:
            print(tail[-1500:])


print(f"job={job_id}\ndir={job}\n(Ctrl-C to stop)")
while True:
    try:
        show(fetch())
    except Exception as exc:
        print(f"api {api} unavailable ({exc}); retrying in {interval:g}s")
    time.sleep(interval)
PY
