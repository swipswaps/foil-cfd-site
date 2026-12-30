#!/usr/bin/env bash
# record-flow-viewer.sh — Chrome walkthrough of the solved GCI flow field.
#
# Usage:
#   bash scripts/record-flow-viewer.sh [JOB_ID]
#
# Starts/reuses the same-origin preview, runs tests/e2e/foil-flow-viewer.spec.ts
# in real Chrome with video recording, copies screenshots, and encodes the
# WebM capture to public/media/foil-cfd-3dbenchy-flow-viewer.mp4.
set -o pipefail

main() {
    local repo_root job_id base api port tmp out shots server_pid server_log
    repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)" || return 3
    job_id="${1:-20a4ac9b-e12c-438c-baad-a8283e62dc71}"
    base="${PLAYWRIGHT_BASE_URL:-http://127.0.0.1:${FLOW_VIEWER_PORT:-4175}/foil-cfd-site}"
    api="${FOIL_API:-http://127.0.0.1:8002}"
    tmp="$(mktemp -d /tmp/foil-flow-viewer.XXXXXX)" || return 1
    out="$repo_root/public/media"
    shots="$repo_root/docs/evidence/screenshots"
    server_pid=""
    server_log="$tmp/serve.log"

    cleanup() {
        if [ -n "$server_pid" ]; then
            printf 'stopping preview pid=%s\n' "$server_pid"
            kill -TERM "$server_pid" 2>&1 || true
            wait "$server_pid" 2>&1 || true
            server_pid=""
        fi
        printf 'artifacts: %s\n' "$tmp"
    }
    trap cleanup EXIT INT TERM

    for tool in ffmpeg ffprobe python3 curl; do
        if [ -z "$(command -v "$tool")" ]; then
            printf 'FAIL: required tool missing: %s\n' "$tool" >&2
            return 2
        fi
    done
    if ! curl -fsS -m 5 "$api/api/health" -o "$tmp/health.json"; then
        printf 'FAIL: backend not reachable at %s/api/health\n' "$api" >&2
        return 2
    fi
    printf 'backend health: '
    cat "$tmp/health.json"
    printf '\njob_id=%s\nbase=%s\n' "$job_id" "$base"

    if ! curl -fsS -m 5 "$base/?job=$job_id" -o "$tmp/page.html"; then
        printf '== building same-origin app ==\n'
        if ! (cd "$repo_root" && env -u VITE_BACKEND_URL npm run build); then
            printf 'FAIL: npm run build failed\n' >&2
            return 1
        fi
        port="$(python3 -c 'import sys,urllib.parse; u=urllib.parse.urlparse(sys.argv[1]); print(u.port or 80)' "$base")"
        python3 "$repo_root/scripts/serve_local.py" \
            --dist "$repo_root/dist" --base /foil-cfd-site/ \
            --api "$api" --listen "127.0.0.1:$port" >"$server_log" 2>&1 &
        server_pid=$!
        local ready i
        ready=0
        i=0
        while [ "$i" -lt 40 ]; do
            if curl -fsS -m 2 "$base/" -o "$tmp/page.html"; then
                ready=1
                break
            fi
            i=$((i + 1))
            sleep 0.5
        done
        if [ "$ready" -ne 1 ]; then
            printf 'FAIL: preview not ready at %s\n' "$base" >&2
            cat "$server_log" >&2
            return 2
        fi
    else
        printf 'using existing preview at %s\n' "$base"
    fi

    mkdir -p "$out" "$shots"
    FLOW_VIEWER_E2E=1 FLOW_JOB_ID="$job_id" PLAYWRIGHT_BASE_URL="$base" FOIL_API="$api" \
        npx playwright test "$repo_root/tests/e2e/foil-flow-viewer.spec.ts" \
        --project=desktop-chrome --retries=0 --workers=1 --reporter=list --output "$tmp" || return 1

    local shot_dir
    shot_dir="$(find "$tmp" -type d -name flow-viewer | head -1)"
    if [ -z "$shot_dir" ]; then
        printf '%s\n' 'no flow-viewer screenshots produced' >&2
        return 1
    fi
    local shot
    for shot in "$shot_dir"/*.png; do
        cp "$shot" "$shots/benchy-flow-viewer-$(basename "$shot")" || return 1
    done

    local webm
    webm="$(find "$tmp" -name 'video*.webm' -printf '%s %p\n' | sort -nr | head -1 | cut -d' ' -f2-)"
    if [ -z "$webm" ]; then
        printf '%s\n' 'no browser video produced' >&2
        return 1
    fi
    local mp4="$out/foil-cfd-3dbenchy-flow-viewer.mp4"
    local tmp_mp4="/tmp/foil-cfd-3dbenchy-flow-viewer.mp4"
    ffmpeg -loglevel error -y -i "$webm" -vf "fps=10,scale=1280:-2" \
        -c:v libopenh264 -preset medium -crf 23 -pix_fmt yuv420p -movflags +faststart "$tmp_mp4" || return 1
    mv "$tmp_mp4" "$mp4" || return 1
    cp "$shots/benchy-flow-viewer-03-flow-lab-vectors.png" "$out/foil-cfd-3dbenchy-flow-viewer.png" || return 1

    printf '== output ==\n'
    ls -l "$mp4" "$out/foil-cfd-3dbenchy-flow-viewer.png" "$shots"/benchy-flow-viewer-*.png
    ffprobe -v error -show_entries format=duration,size -show_entries stream=codec_name,profile,width,height,r_frame_rate,nb_frames -of default=noprint_wrappers=1 "$mp4"
    ffmpeg -v error -i "$mp4" -f null -
    printf 'ffmpeg decode rc=%s\n' "$?"
    printf 'status=PASS record-flow-viewer\n'
    return 0
}

main "$@"
