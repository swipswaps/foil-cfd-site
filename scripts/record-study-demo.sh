#!/usr/bin/env bash
set -o pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BASE="${FOIL_DEMO_BASE:-http://127.0.0.1:4174/foil-cfd-site}"
CHROME="${PLAYWRIGHT_CHROME_PATH:-/home/owner/.local/opt/chrome-for-testing-159.0.8154.112/chrome-linux64/chrome}"
TMP="$(mktemp -d /tmp/foil-study-demo.XXXXXX)"
OUT="$REPO_ROOT/public/media"
SHOTS="$REPO_ROOT/docs/evidence/screenshots"

command -v ffmpeg >/dev/null || { printf '%s\n' "ffmpeg is required" >&2; exit 2; }
if ! curl -fsS -m 3 "$BASE/hydro.html" >/dev/null; then
  printf '%s\n' "No app at $BASE/hydro.html; start scripts/serve-local.sh first" >&2
  exit 2
fi
mkdir -p "$OUT" "$SHOTS"
node "$REPO_ROOT/scripts/record-study-demo.mjs" "$BASE" "$CHROME" "$TMP" "$SHOTS" || exit 1
WEBM="$(cat "$TMP/video-path.txt")"
MP4="$OUT/foil-cfd-study-walkthrough.mp4"
ffmpeg -loglevel error -y -i "$WEBM" -c:v libopenh264 -preset medium -crf 23 -pix_fmt yuv420p -movflags +faststart "$MP4" || exit 1
ffmpeg -loglevel error -y -ss 1 -i "$WEBM" -frames:v 1 -q:v 2 "${MP4%.mp4}.png" || exit 1
printf '%s\n' "wrote $MP4 ($(stat -c%s "$MP4") bytes) and $SHOTS/report-preview.png"
