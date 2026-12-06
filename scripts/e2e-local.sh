#!/usr/bin/env bash
# e2e-local.sh — run Playwright against a fresh local preview, safely.
#
# Why this exists: hand-started `vite preview` servers on a fixed port caused a
# stopped/zombie listener on 4175, so Playwright waited 60 s for a page that
# never loaded. This script:
#   1. picks a free port (never assumes 4175),
#   2. optionally rebuilds,
#   3. starts the preview directly with node (no npx/setsid wrapper),
#   4. waits for HTTP 200 before running Playwright,
#   5. always kills the preview on exit (Ctrl-C included).
#
# Usage:
#   bash scripts/e2e-local.sh tests/e2e/advanced.spec.ts:33
#   bash scripts/e2e-local.sh --build tests/e2e/advanced.spec.ts:33
#   bash scripts/e2e-local.sh tests/e2e/foil-static.spec.ts tests/e2e/foil-ux.spec.ts
#
# Env: E2E_PORT (fixed port), E2E_WORKERS (default 1), E2E_RETRIES (default 0).
# Offline: stop the backend and unset VITE_BACKEND_URL.
# Online:  VITE_BACKEND_URL=http://127.0.0.1:8002 bash scripts/e2e-local.sh --build ...
set -o pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT" || exit 3
BUILD=0
ARGS=()
while [ $# -gt 0 ]; do
    case "$1" in
        --build) BUILD=1; shift ;;
        -h|--help)
            printf '%s\n' "usage: bash scripts/e2e-local.sh [--build] [playwright args...]"
            exit 0
            ;;
        *) ARGS+=("$1"); shift ;;
    esac
done

PORT="${E2E_PORT:-$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1]); s.close()')}"
BASE="http://127.0.0.1:$PORT/foil-cfd-site"
LOG="$(mktemp -t foil-e2e-preview.XXXXXX.log)"
PID=""

cleanup() {
    if [ -n "$PID" ]; then
        kill -TERM "$PID" 2>&1 || true
        wait "$PID" 2>&1 || true
    fi
    rm -f "$LOG"
}
trap cleanup EXIT INT TERM

if [ "$BUILD" -eq 1 ]; then
    if ! npm run build; then
        printf 'FAIL: build failed\n'
        exit 2
    fi
fi
if [ ! -f dist/index.html ]; then
    printf 'FAIL: dist/index.html missing; run npm run build or pass --build\n'
    exit 2
fi

node ./node_modules/vite/bin/vite.js preview --port "$PORT" --strictPort \
    --host 127.0.0.1 >"$LOG" 2>&1 &
PID=$!

ready=0
i=0
while [ "$i" -lt 60 ]; do
    if curl -m 2 -fsS -o /dev/null "$BASE/" 2>>"$LOG"; then
        ready=1
        break
    fi
    i=$((i + 1))
    sleep 0.5
done
if [ "$ready" -ne 1 ]; then
    printf 'FAIL: preview did not answer on %s within 30s\n' "$BASE"
    tail -30 "$LOG"
    exit 2
fi
printf 'preview ready: %s (pid %s)\n' "$BASE" "$PID"

PLAYWRIGHT_BASE_URL="$BASE" npx playwright test "${ARGS[@]}" \
    --project=desktop-chrome \
    --workers="${E2E_WORKERS:-1}" \
    --retries="${E2E_RETRIES:-0}"
rc=$?
printf 'playwright rc=%s\n' "$rc"
exit "$rc"
