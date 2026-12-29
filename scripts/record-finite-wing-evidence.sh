#!/usr/bin/env bash
# scripts/record-finite-wing-evidence.sh — end-to-end finite-wing UI evidence.
#
# Starts the same-origin local static/API proxy when needed, drives Chrome
# through the Hydro "Run finite-span 3D GCI" flow with Playwright's built-in
# video recorder, converts the video to MP4 (with a screenshot-frame fallback
# if the built-in WebM is missing), and verifies screenshots + MP4 with ffprobe.
#
# Requirements: node/npm, ffmpeg, ffprobe, curl, python3, built dist/, and a
# running OpenFOAM backend at FOIL_API (default http://127.0.0.1:8002).
#
# Environment:
#   FOIL_API=http://127.0.0.1:8002
#   UI_PORT=4399
#   UI_ITERATIONS=30       # demo API override; 0/empty keeps UI 200
#   UI_REQUIRE_COMPLETE=0  # 1 fails on GCI INCONCLUSIVE
#   PLAYWRIGHT_CHROME_PATH=/path/to/chrome
set -o pipefail

SERVER_PID=""
SERVE_LOG=""

main() {
    local repo_root tmp log port base api chrome
    repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)" || return 3
    tmp="$(mktemp -d /tmp/foil-fw-ui.XXXXXX)" || return 3
    log="$tmp/serve.log"
    SERVE_LOG="$log"
    port="${UI_PORT:-4399}"
    base="${UI_BASE_URL:-http://127.0.0.1:${port}/foil-cfd-site}"
    api="${FOIL_API:-http://127.0.0.1:8002}"
    chrome="${PLAYWRIGHT_CHROME_PATH:-}"

    for tool in node npm ffmpeg ffprobe curl python3; do
        if [ -z "$(command -v "$tool")" ]; then
            printf 'FAIL: required tool missing: %s\n' "$tool" >&2
            return 3
        fi
    done

    if [ ! -f "$repo_root/dist/hydro.html" ]; then
        printf '== building dist (missing dist/hydro.html) ==\n'
        if ! (cd "$repo_root" && npm run build); then
            printf 'FAIL: npm run build failed\n' >&2
            return 1
        fi
    fi

    if ! curl -fsS -m 3 "$api/api/health" -o "$tmp/health.json"; then
        printf 'FAIL: backend not reachable at %s/api/health\n' "$api" >&2
        printf 'Start the OpenFOAM backend first (for example docker compose -f docker-compose.openfoam.yml up -d).\n' >&2
        return 2
    fi
    printf '== backend health ==\n'
    cat "$tmp/health.json"
    printf '\n'

    cleanup() {
        local kill_rc=0 wait_rc=0
        if [ -n "$SERVER_PID" ]; then
            kill -TERM "$SERVER_PID"
            kill_rc=$?
            if [ "$kill_rc" -ne 0 ]; then
                printf 'note: proxy kill returned rc=%s\n' "$kill_rc" >&2
            fi
            wait "$SERVER_PID"
            wait_rc=$?
            if [ "$wait_rc" -ne 0 ]; then
                printf 'note: proxy wait returned rc=%s\n' "$wait_rc" >&2
            fi
            SERVER_PID=""
        fi
        printf 'log: %s\n' "$SERVE_LOG"
    }
    trap cleanup EXIT

    if ! curl -fsS -m 3 "$base/hydro.html" -o "$tmp/page.html"; then
        printf '== starting same-origin proxy on %s ==\n' "$base"
        python3 "$repo_root/scripts/serve_local.py" \
            --dist "$repo_root/dist" --base /foil-cfd-site/ \
            --api "$api" --listen "127.0.0.1:${port}" >"$log" 2>&1 &
        SERVER_PID=$!
        local ready=0
        local i=0
        while [ "$i" -lt 40 ]; do
            if curl -fsS -m 2 "$base/hydro.html" -o "$tmp/page.html"; then
                ready=1
                break
            fi
            i=$((i + 1))
            sleep 0.25
        done
        if [ "$ready" -ne 1 ]; then
            printf 'FAIL: local proxy did not become ready at %s\n' "$base" >&2
            cat "$log" >&2
            return 1
        fi
    else
        printf '== using existing server at %s ==\n' "$base"
    fi

    export UI_BASE_URL="$base"
    export UI_ITERATIONS="${UI_ITERATIONS:-30}"
    export UI_VIDEO_DIR="${UI_VIDEO_DIR:-$tmp/video}"
    export UI_SCREENSHOT_DIR="${UI_SCREENSHOT_DIR:-$repo_root/docs/evidence/screenshots}"
    export UI_MP4_PATH="${UI_MP4_PATH:-$UI_SCREENSHOT_DIR/gci-finite-wing-ui.mp4}"
    export UI_META_PATH="${UI_META_PATH:-$UI_SCREENSHOT_DIR/gci-finite-wing-ui-evaluation.json}"
    if [ -n "$chrome" ]; then
        export PLAYWRIGHT_CHROME_PATH="$chrome"
    elif [ -z "${PLAYWRIGHT_CHROME_PATH:-}" ]; then
        if [ -x "/home/owner/.local/opt/chrome-for-testing-159.0.8154.112/chrome-linux64/chrome" ]; then
            export PLAYWRIGHT_CHROME_PATH="/home/owner/.local/opt/chrome-for-testing-159.0.8154.112/chrome-linux64/chrome"
        fi
    fi

    printf '== recording finite-wing UI evidence ==\n'
    local rc=0
    node "$repo_root/scripts/finite_wing_ui_evidence.mjs" || rc=$?
    printf 'recording rc=%s\n' "$rc"
    return "$rc"
}

main "$@"
# END record-finite-wing-evidence
