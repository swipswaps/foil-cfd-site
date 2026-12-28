#!/usr/bin/env bash
# Record the 3DBenchy end-to-end browser walkthrough (screenshots + MP4).
set -o pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BASE="${PLAYWRIGHT_BASE_URL:-http://127.0.0.1:4173/foil-cfd-site}"
TMP="$(mktemp -d /tmp/foil-benchy-e2e.XXXXXX)"
OUT="$REPO_ROOT/public/media"
SHOTS="$REPO_ROOT/docs/evidence/screenshots"

command -v ffmpeg >/dev/null || { printf '%s\n' "ffmpeg is required" >&2; exit 2; }
if ! curl -fsS -m 3 "$BASE/hydro.html" >/dev/null; then
  printf '%s\n' "No app at $BASE/hydro.html; start the app and backend first" >&2
  exit 2
fi
mkdir -p "$OUT" "$SHOTS"
BENCHY_E2E=1 PLAYWRIGHT_BASE_URL="$BASE" \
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
ffmpeg -loglevel error -y -i "$WEBM" -vf scale=1280:-2 -c:v libopenh264 -preset medium -crf 28 -pix_fmt yuv420p -movflags +faststart "$MP4" || exit 1
cp "$SHOTS/benchy-e2e-03-3dbenchy-config.png" "${OUT}/foil-cfd-3dbenchy-e2e.png" || exit 1
printf '%s\n' "wrote $MP4 ($(stat -c%s "$MP4") bytes) and $(ls "$SHOTS"/benchy-e2e-*.png | wc -l) screenshots"
