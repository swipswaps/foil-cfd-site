#!/usr/bin/env bash
# serve-local.sh — serve the built app and proxy /api on one origin.
#
# This is the recommended way to use the solver locally. The page and /api share
# scheme+host+port, so the browser does not block the solver with mixed-content
# or Private Network Access rules, and there is no CORS to configure.
#
# Usage:
#   bash scripts/serve-local.sh                 # build if needed, free port
#   bash scripts/serve-local.sh --build         # rebuild first
#   bash scripts/serve-local.sh --port 4399
#   bash scripts/serve-local.sh --api http://127.0.0.1:8000
#   bash scripts/serve-local.sh --listen 100.x.y.z:4399   # tailnet only
#
# Env: FOIL_API (backend origin, default http://127.0.0.1:8002)
set -o pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT" || exit 3

BUILD=0
PORT=""
LISTEN_HOST="127.0.0.1"
API="${FOIL_API:-http://127.0.0.1:8002}"
DIST="dist"

while [ $# -gt 0 ]; do
    case "$1" in
        --build) BUILD=1; shift ;;
        --port) PORT="$2"; shift 2 ;;
        --api) API="$2"; shift 2 ;;
        --listen) LISTEN_HOST="${2%:*}"; PORT="${2##*:}"; shift 2 ;;
        --dist) DIST="$2"; shift 2 ;;
        -h|--help)
            printf '%s\n' "usage: bash scripts/serve-local.sh [--build] [--port N] [--api URL] [--listen HOST:PORT] [--dist DIR]"
            exit 0
            ;;
        *) printf '%s\n' "unknown argument: $1" >&2; exit 2 ;;
    esac
done

if [ "$BUILD" = "1" ] || [ ! -f "$DIST/index.html" ]; then
    printf '%s\n' "[serve-local] building the site…"
    if ! npm run build; then
        printf '%s\n' "[serve-local] build failed; fix it and retry" >&2
        exit 2
    fi
fi

if curl -fsS -m 3 "$API/api/health" > /dev/null; then
    printf '%s\n' "[serve-local] backend OK: $API/api/health"
else
    printf '%s\n' "[serve-local] backend NOT reachable at $API (the app will open in static mode)." >&2
    printf '%s\n' "              Start it: docker compose -f docker-compose.openfoam.yml up -d --build" >&2
    printf '%s\n' "              Or point elsewhere: bash scripts/serve-local.sh --api http://HOST:PORT" >&2
fi

if [ -z "$PORT" ]; then
    PORT="$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1]); s.close()')"
fi

printf '%s\n' "[serve-local] open: http://$LISTEN_HOST:$PORT/foil-cfd-site/"
exec python3 scripts/serve_local.py \
    --dist "$DIST" \
    --base /foil-cfd-site/ \
    --api "$API" \
    --listen "$LISTEN_HOST:$PORT"
