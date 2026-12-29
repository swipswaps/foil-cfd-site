#!/usr/bin/env bash
# Record the 3DBenchy end-to-end browser walkthrough (screenshots + MP4).
#
# One command: if PLAYWRIGHT_BASE_URL is not already serving, this builds the
# same-origin app, starts scripts/serve_local.py against FOIL_API, waits for
# readiness, runs the real Chrome walkthrough, and always stops the preview.
set -o pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BASE="${PLAYWRIGHT_BASE_URL:-http://127.0.0.1:${BENCHY_E2E_PORT:-4173}/foil-cfd-site}"
API="${FOIL_API:-http://127.0.0.1:8002}"
TMP="$(mktemp -d /tmp/foil-benchy-e2e.XXXXXX)"
OUT="$REPO_ROOT/public/media"
SHOTS="$REPO_ROOT/docs/evidence/screenshots"
SERVER_PID=""
SERVER_LOG="$TMP/serve.log"

cleanup() {
  if [ -n "$SERVER_PID" ]; then
    printf 'stopping preview pid=%s\n' "$SERVER_PID"
    kill -TERM "$SERVER_PID" 2>&1 || true
    wait "$SERVER_PID" 2>&1 || true
    SERVER_PID=""
  fi
  printf 'serve log: %s\n' "$SERVER_LOG"
}
trap cleanup EXIT INT TERM

for tool in ffmpeg python3 curl; do
  if [ -z "$(command -v "$tool")" ]; then
    printf 'FAIL: required tool missing: %s\n' "$tool" >&2
    exit 2
  fi
done

if ! curl -fsS -m 3 "$API/api/health" -o "$TMP/health.json"; then
  printf 'FAIL: backend not reachable at %s/api/health\n' "$API" >&2
  printf 'Start it with: bash scripts/start-local.sh --check  # or docker compose -f docker-compose.openfoam.yml up -d --build backend\n' >&2
  exit 2
fi
printf 'backend health: '
cat "$TMP/health.json"
printf '\n'

if ! curl -fsS -m 3 "$BASE/hydro.html" -o "$TMP/page.html"; then
  printf '== building same-origin app ==\n'
  if ! (cd "$REPO_ROOT" && env -u VITE_BACKEND_URL npm run build); then
    printf 'FAIL: npm run build failed\n' >&2
    exit 1
  fi
  if [ ! -f "$REPO_ROOT/dist/hydro.html" ]; then
    printf 'FAIL: dist/hydro.html missing after build\n' >&2
    exit 1
  fi
  port="$(python3 -c 'import sys,urllib.parse; u=urllib.parse.urlparse(sys.argv[1]); print(u.port or (443 if u.scheme == "https" else 80))' "$BASE")"
  printf '== starting same-origin preview at %s -> %s (port %s) ==\n' "$BASE" "$API" "$port"
  python3 "$REPO_ROOT/scripts/serve_local.py" \
    --dist "$REPO_ROOT/dist" --base /foil-cfd-site/ \
    --api "$API" --listen "127.0.0.1:$port" >"$SERVER_LOG" 2>&1 &
  SERVER_PID=$!
  ready=0
  i=0
  while [ "$i" -lt 40 ]; do
    if curl -fsS -m 2 "$BASE/hydro.html" -o "$TMP/page.html"; then
      ready=1
      break
    fi
    i=$((i + 1))
    printf 'waiting for preview %s/%s at %s\n' "$i" 40 "$BASE"
    sleep 0.5
  done
  if [ "$ready" -ne 1 ]; then
    printf 'FAIL: preview did not become ready at %s\n' "$BASE" >&2
    cat "$SERVER_LOG" >&2
    exit 2
  fi
  printf 'preview ready on %s (pid %s)\n' "$BASE" "$SERVER_PID"
else
  printf 'using existing server at %s\n' "$BASE"
fi

mkdir -p "$OUT" "$SHOTS"
BENCHY_E2E=1 PLAYWRIGHT_BASE_URL="$BASE" FOIL_API="$API" \
  npx playwright test "$REPO_ROOT/tests/e2e/foil-benchy-walkthrough.spec.ts" \
  --project=desktop-chrome --retries=0 --workers=1 --reporter=list --output "$TMP" || exit 1
SHOT_DIR="$(find "$TMP" -type d -name benchy-e2e | head -1)"
if [ -z "$SHOT_DIR" ]; then
  printf '%s\n' "no benchy-e2e screenshots produced" >&2
  exit 1
fi
for shot in "$SHOT_DIR"/*.png; do
  cp "$shot" "$SHOTS/benchy-e2e-$(basename "$shot")" || exit 1
done
WEBM="$(find "$TMP" -name 'video*.webm' -printf '%s %p\n' | sort -nr | head -1 | cut -d' ' -f2-)"
if [ -z "$WEBM" ]; then
  printf '%s\n' "no video produced" >&2
  exit 1
fi
MP4="$OUT/foil-cfd-3dbenchy-e2e.mp4"
TMP_MP4="$TMP/foil-cfd-3dbenchy-e2e.mp4"
# 5 fps + H.264 Baseline (libopenh264): Chrome cannot demux MPEG-4 Part 2
# (DEMUXER_ERROR_NO_SUPPORTED_STREAMS), so the in-page player needs H.264.
# Write to a temp file so an interrupted encode never truncates the published
# MP4.
ffmpeg -loglevel error -y -i "$WEBM" -vf "fps=5,scale=1280:-2" \
  -c:v libopenh264 -preset medium -crf 23 -pix_fmt yuv420p -movflags +faststart "$TMP_MP4" || exit 1
[ "$(stat -c%s "$TMP_MP4")" -gt 100000 ] || { printf '%s\n' "encoded MP4 is unexpectedly small" >&2; exit 1; }
mv "$TMP_MP4" "$MP4" || exit 1
cp "$SHOTS/benchy-e2e-03-3dbenchy-config.png" "${OUT}/foil-cfd-3dbenchy-e2e.png" || exit 1
printf '%s\n' "wrote $MP4 ($(stat -c%s "$MP4") bytes) and $(ls "$SHOTS"/benchy-e2e-*.png | wc -l) screenshots"
