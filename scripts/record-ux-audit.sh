#!/usr/bin/env bash
set -o pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BASE="${PLAYWRIGHT_BASE_URL:-http://127.0.0.1:4174/foil-cfd-site}"
CHROME="${PLAYWRIGHT_CHROME_PATH:-/home/owner/.local/opt/chrome-for-testing-159.0.8154.112/chrome-linux64/chrome}"
TMP="$(mktemp -d /tmp/foil-ux-audit.XXXXXX)"
OUT="$REPO_ROOT/public/media"
SHOTS="$REPO_ROOT/docs/evidence/screenshots"

command -v ffmpeg >/dev/null || { printf '%s\n' "ffmpeg is required" >&2; exit 2; }
if ! curl -fsS -m 3 "$BASE/hydro.html" >/dev/null; then
  printf '%s\n' "No app at $BASE/hydro.html; start scripts/serve-local.sh first" >&2
  exit 2
fi
mkdir -p "$OUT" "$SHOTS"
PLAYWRIGHT_CHROME_PATH="$CHROME" PLAYWRIGHT_BASE_URL="$BASE" \
  npx playwright test "$REPO_ROOT/tests/e2e/foil-ux-audit.spec.ts" \
  --project=desktop-chrome --retries=0 --workers=1 --reporter=list --output "$TMP" || exit 1
SHOT_DIR="$(find "$TMP" -type d -name ux-audit | head -1)"
if [ -z "$SHOT_DIR" ]; then
  printf '%s\n' "no ux-audit screenshots produced" >&2
  exit 1
fi
for shot in "$SHOT_DIR"/*.png; do
  cp "$shot" "$SHOTS/ux-audit-$(basename "$shot")" || exit 1
done
WEBM="$(find "$TMP" -name 'video*.webm' -printf '%s %p\n' | sort -nr | head -1 | cut -d' ' -f2-)"
if [ -z "$WEBM" ]; then
  printf '%s\n' "no video produced" >&2
  exit 1
fi
MP4="$OUT/foil-cfd-ux-audit.mp4"
ffmpeg -loglevel error -y -i "$WEBM" -c:v libopenh264 -preset medium -crf 23 -pix_fmt yuv420p -movflags +faststart "$MP4" || exit 1
ffmpeg -loglevel error -y -ss 1 -i "$WEBM" -frames:v 1 -q:v 2 "${MP4%.mp4}.png" || exit 1
printf '%s\n' "wrote $MP4 ($(stat -c%s "$MP4") bytes) and $(ls "$SHOTS"/ux-audit-*.png 2>/dev/null | wc -l) renamed screenshots"
