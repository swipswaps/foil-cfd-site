#!/usr/bin/env bash
# watch-job.sh — live OpenFOAM job: API status, tool logs, and force files.
#
# Usage (second terminal):
#   bash scripts/watch-job.sh                 # newest job under backend/jobs
#   bash scripts/watch-job.sh <job-id>
#
# Other useful panes:
#   docker compose -f docker-compose.openfoam.yml logs -f --tail=100 backend
#   docker stats --no-stream
#   watch -n 5 'ls -lt backend/jobs/<job-id> | head'
set -o pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
API="${FOIL_API:-http://127.0.0.1:8002}"
JOB="${1:-}"
if [ -n "$JOB" ] && [ ! -d "$JOB" ]; then
    # Accept a bare job id as well as a path.
    JOB="$REPO_ROOT/backend/jobs/$JOB"
fi

if [ -z "$JOB" ]; then
    JOB="$(python3 - "$REPO_ROOT/backend/jobs" <<'PY'
import os
import sys

root = sys.argv[1]
try:
    dirs = [d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d))]
except OSError:
    dirs = []
print(max((os.path.join(root, d) for d in dirs), key=os.path.getmtime) if dirs else "")
PY
)"
fi
if [ -z "$JOB" ]; then
    printf 'no job dirs under %s/backend/jobs\n' "$REPO_ROOT"
    exit 2
fi
ID="$(basename "$JOB")"

printf 'job=%s\ndir=%s\n' "$ID" "$JOB"
printf 'status: '
curl -m 5 -fsS "$API/api/jobs/$ID" || printf 'status unavailable\n'
printf '\n--- files ---\n'
ls -la "$JOB"
printf '\n--- following (Ctrl-C to stop) ---\n'
exec tail -n 40 -F \
    "$JOB/log.blockMesh" \
    "$JOB/log.snappyHexMesh" \
    "$JOB/log.checkMesh" \
    "$JOB/log.simpleFoam" \
    "$JOB/solver.log" \
    "$JOB/postProcessing/forces/0/force.dat" \
    "$JOB/postProcessing/forceCoeffs/0/coefficient.dat"
