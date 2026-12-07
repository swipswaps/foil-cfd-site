#!/usr/bin/env bash
# record-demo.sh — record the Playwright walkthroughs and write docs/media/*.mp4.
#
# Prerequisites:
#   bash scripts/serve-local.sh --port 4399     # same-origin app + /api
#   # (the OpenFOAM backend on 8002 for the live-solve clip)
#
# Usage:
#   bash scripts/record-demo.sh
#   FOIL_DEMO_BASE=http://127.0.0.1:4399/foil-cfd-site bash scripts/record-demo.sh
set -o pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT" || exit 3

BASE="${FOIL_DEMO_BASE:-http://127.0.0.1:4399/foil-cfd-site}"
OUT_DIR="$REPO_ROOT/public/media"
TMP="${FOIL_DEMO_TMP:-/tmp/opencode/foil-demo-$(date +%Y%m%dT%H%M%S)}"

command -v ffmpeg >/dev/null || { printf '%s\n' "ffmpeg is required" >&2; exit 2; }

if ! curl -fsS -m 3 "$BASE/" > /dev/null; then
    printf '%s\n' "No app at $BASE/." >&2
    printf '%s\n' "Start it: bash scripts/serve-local.sh --port 4399" >&2
    exit 2
fi

mkdir -p "$OUT_DIR" "$TMP/guide" "$TMP/live"

record() {
    local label="$1" pattern="$2" workdir="$3" out="$4"
    printf '%s\n' "[record-demo] recording: $label"
    if ! PLAYWRIGHT_BASE_URL="$BASE" npx playwright test tests/e2e/demo-use-case.spec.ts \
        --project=desktop-chrome --workers=1 --grep "$pattern" --output "$workdir"; then
        printf '%s\n' "[record-demo] test failed: $label" >&2
        return 1
    fi
    local webm
    webm="$(find "$workdir" -name video.webm | head -1)"
    if [ -z "$webm" ]; then
        printf '%s\n' "[record-demo] no video produced for $label" >&2
        return 1
    fi
    ffmpeg -loglevel error -y -i "$webm" \
        -c:v libx264 -preset veryfast -crf 23 -pix_fmt yuv420p -movflags +faststart "$out" || return 1
    ffmpeg -loglevel error -y -ss 1 -i "$webm" -frames:v 1 -q:v 2 "${out%.mp4}.png" || true
    printf '%s\n' "[record-demo] wrote $out"
}

record "guide walkthrough" "guide walkthrough" "$TMP/guide" "$OUT_DIR/foil-cfd-demo-guide.mp4" || exit 1
record "live solve walkthrough" "live solve walkthrough" "$TMP/live" "$OUT_DIR/foil-cfd-demo-live-solve.mp4" || exit 1

printf '%s\n' "[record-demo] done; clips are in public/media/"
