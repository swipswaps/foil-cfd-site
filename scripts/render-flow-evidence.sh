#!/usr/bin/env bash
# render-flow-evidence.sh — render solved 3D GCI flow field to PNG + MP4.
#
# Usage:
#   bash scripts/render-flow-evidence.sh [JOB_ID]
#
# Defaults to the completed 3DBenchy GCI job recorded in the repo. Runs PyVista
# offscreen inside the OpenFOAM backend container under Xvfb, then encodes the
# frames with host ffmpeg to public/media/foil-cfd-3dbenchy-flow.mp4.
set -o pipefail

main() {
    local repo_root job_id container api render_host render_ctr media shots frames
    repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)" || return 3
    job_id="${1:-20a4ac9b-e12c-438c-baad-a8283e62dc71}"
    container="${FOIL_BACKEND_CONTAINER:-foil-cfd-site-backend}"
    api="${FOIL_API:-http://127.0.0.1:8002}"
    render_host="$repo_root/backend/jobs/_flow_render/$job_id"
    render_ctr="/app/jobs/_flow_render/$job_id"
    media="$repo_root/public/media"
    shots="$repo_root/docs/evidence/screenshots"
    frames="${FLOW_FRAMES:-120}"

    printf '== flow evidence render ==\n'
    printf 'repo=%s\njob_id=%s\ncontainer=%s\napi=%s\nframes=%s\n' \
        "$repo_root" "$job_id" "$container" "$api" "$frames"

    for tool in docker ffmpeg ffprobe curl python3; do
        if [ -z "$(command -v "$tool")" ]; then
            printf 'FAIL: required tool missing: %s\n' "$tool" >&2
            return 2
        fi
    done

    if ! docker inspect "$container" >/dev/null 2>&1; then
        printf 'FAIL: backend container %s not found\n' "$container" >&2
        return 2
    fi
    if ! curl -fsS -m 5 "$api/api/health" -o /tmp/foil-flow-health.json; then
        printf 'FAIL: backend not reachable at %s/api/health\n' "$api" >&2
        return 2
    fi
    printf 'backend health: '
    cat /tmp/foil-flow-health.json
    printf '\n'

    local tools
    tools="$(docker exec "$container" bash -lc 'command -v xvfb-run; command -v ffmpeg; command -v python3')" || {
        printf 'FAIL: backend container missing xvfb-run/ffmpeg/python3\n' >&2
        return 2
    }
    printf 'container tools:\n%s\n' "$tools"

    mkdir -p "$media" "$shots" "$render_host"
    printf '== rendering %s frames in %s under Xvfb ==\n' "$frames" "$container"
    local started elapsed
    started="$(date +%s)"
    docker exec -i -e PYTHONUNBUFFERED=1 "$container" \
        xvfb-run -a python3 - "$job_id" "$render_ctr" "$frames" \
        < "$repo_root/scripts/render-flow-frames.py"
    local rc=$?
    elapsed=$(( $(date +%s) - started ))
    printf 'render rc=%s elapsed_s=%s\n' "$rc" "$elapsed"
    if [ "$rc" -ne 0 ]; then
        printf 'FAIL: PyVista render failed\n' >&2
        return 1
    fi

    local mp4="$media/foil-cfd-3dbenchy-flow.mp4"
    local tmp_mp4="/tmp/foil-cfd-3dbenchy-flow.mp4"
    ffmpeg -loglevel error -y -framerate 12 -i "$render_host/frame_%04d.png" \
        -c:v libopenh264 -preset medium -crf 23 -pix_fmt yuv420p -movflags +faststart "$tmp_mp4" || {
        printf 'FAIL: ffmpeg encode failed\n' >&2
        return 1
    }
    mv "$tmp_mp4" "$mp4" || return 1
    cp "$render_host/benchy-flow-3d.png" "$media/foil-cfd-3dbenchy-flow.png" || return 1
    for still in benchy-flow-3d.png benchy-flow-side.png benchy-flow-pressure.png; do
        cp "$render_host/$still" "$shots/$still" || return 1
    done
    cp "$render_host/summary.json" "$repo_root/docs/evidence/flow-field-3dbenchy.json" || return 1
    cp "$render_host/streamlines.json" "$repo_root/public/demo/benchy-flow-streamlines.json" || return 1

    printf '== output ==\n'
    ls -l "$mp4" "$media/foil-cfd-3dbenchy-flow.png" "$shots"/benchy-flow-*.png "$repo_root/docs/evidence/flow-field-3dbenchy.json" "$repo_root/public/demo/benchy-flow-streamlines.json"
    ffprobe -v error -show_entries format=duration,size -show_entries stream=codec_name,profile,width,height,r_frame_rate,nb_frames -of default=noprint_wrappers=1 "$mp4"
    ffmpeg -v error -i "$mp4" -f null -
    printf 'ffmpeg decode rc=%s\n' "$?"

    python3 - "$render_host" <<'PY'
from pathlib import Path
import shutil, sys
path = Path(sys.argv[1])
if path.exists():
    shutil.rmtree(path)
print("cleaned", path)
PY

    printf 'status=PASS render-flow-evidence\n'
    return 0
}

main "$@"
