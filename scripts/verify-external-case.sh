#!/usr/bin/env bash
# verify-external-case.sh — build the OpenFOAM backend and prove the external
# building case produces forces. Prints measured state before and after.
#
# Usage:
#   bash scripts/verify-external-case.sh            # full API solve + analysis
#   bash scripts/verify-external-case.sh --smoke    # 2-iteration function-object check
#   FOIL_API=http://127.0.0.1:8002 FOIL_CASE=hydrofoil bash scripts/verify-external-case.sh
#   FOIL_CASE=building bash scripts/verify-external-case.sh
#
# This is the host step. It cannot run in a sandbox without Docker/OpenFOAM; it
# exits 2 when a prerequisite is missing and says which binary is absent.
set -o pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BASE="${FOIL_API:-http://127.0.0.1:8002}"
CASE_ID="${FOIL_CASE:-hydrofoil}"
MAX_WAIT="${FOIL_MAX_WAIT:-900}"
TMP_DIR="$(mktemp -d)"

cleanup() {
    rm -f "$TMP_DIR/health.json" "$TMP_DIR/cases.json" "$TMP_DIR/solve.json" \
        "$TMP_DIR/job.json" "$TMP_DIR/analysis.json"
    rmdir "$TMP_DIR"
}

log() {
    printf '[%s] %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*"
}

require() {
    if ! command -v "$1" >/dev/null; then
        log "SKIP: required binary '$1' is not on PATH (run this on the host)"
        return 2
    fi
    return 0
}

json_field() {
    # json_field <file> <key>
    python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get(sys.argv[2], ""))' "$1" "$2"
}

# Fast check: copy the case, set endTime=2, run the mesh + two solver steps, and
# prove the function objects loaded. This catches the "Unknown function type
# forces" failure in about a minute instead of after the full 300-step solve.
run_smoke() {
    log "SMOKE: running a 2-iteration copy inside the backend container"
    docker compose -f "$REPO_ROOT/docker-compose.openfoam.yml" exec -T \
        -e CASE_ID="$CASE_ID" backend bash -s <<'SMOKE'
set -o pipefail
. /openfoam/profile.rc ""
SMOKE_DIR="$(mktemp -d /tmp/foil-smoke.XXXXXX)"
cp -r "/app/cases/${CASE_ID:-hydrofoil}/." "$SMOKE_DIR/"
cd "$SMOKE_DIR"
foamDictionary -entry endTime -set 2 system/controlDict
blockMesh > log.smoke.blockMesh
snappyHexMesh -overwrite > log.smoke.snappyHexMesh
simpleFoam > log.smoke.simpleFoam
rc=$?
if grep -q "Unknown function type" log.smoke.simpleFoam; then
    printf 'SMOKE FAIL: function object did not load: '
    grep -m1 "Unknown function type" log.smoke.simpleFoam
    exit 1
fi
forces_file="$(find postProcessing -type f -iname '*force*.dat' | head -1)"
coeff_file="$(find postProcessing -type f -iname '*coeff*.dat' | head -1)"
printf 'SMOKE postProcessing files:\n'
find postProcessing -type f | sort
if [ -z "$forces_file" ] && [ -z "$coeff_file" ]; then
    printf 'SMOKE FAIL: simpleFoam rc=%s but no forces.dat or coefficient.dat\n' "$rc"
    tail -20 log.smoke.simpleFoam
    exit 1
fi
if [ -n "$forces_file" ]; then
    printf 'SMOKE PASS forces: %s\n' "$forces_file"
    grep -v '^#' "$forces_file" | tail -1
fi
if [ -n "$coeff_file" ]; then
    printf 'SMOKE PASS coefficients: %s\n' "$coeff_file"
    grep -v '^#' "$coeff_file" | tail -1
fi
SMOKE
}

main() {
    local smoke=0
    case "${1:-}" in
        --smoke) smoke=1 ;;
        -h|--help)
            printf '%s\n' "usage: bash scripts/verify-external-case.sh [--smoke]"
            return 0
            ;;
    esac

    require docker; local rc=$?
    [ "$rc" -eq 0 ] || return "$rc"
    require curl; rc=$?
    [ "$rc" -eq 0 ] || return "$rc"
    require python3; rc=$?
    [ "$rc" -eq 0 ] || return "$rc"

    log "repo=$REPO_ROOT case=$CASE_ID api=$BASE"
    log "building the OpenFOAM backend image (this can take minutes on a cold cache)"
    if ! docker compose -f "$REPO_ROOT/docker-compose.openfoam.yml" up -d --build backend; then
        log "FAIL: docker compose up failed; read the build output above"
        cleanup
        return 1
    fi

    if [ "$smoke" -eq 1 ]; then
        run_smoke
        local smoke_rc=$?
        cleanup
        return "$smoke_rc"
    fi

    log "waiting for /api/health"
    local health=""
    local i=0
    while [ "$i" -lt 60 ]; do
        if curl -fsS -m 5 "$BASE/api/health" -o "$TMP_DIR/health.json"; then
            health="$(cat "$TMP_DIR/health.json")"
            break
        fi
        i=$((i + 1))
        sleep 2
    done
    if [ -z "$health" ]; then
        log "FAIL: backend did not answer /api/health after 120s"
        cleanup
        return 1
    fi
    log "health=$health"
    log "snappyHexMesh_available=$(json_field "$TMP_DIR/health.json" snappyHexMesh_available)"

    if ! curl -fsS -m 10 "$BASE/api/cases" -o "$TMP_DIR/cases.json"; then
        log "FAIL: /api/cases did not answer"
        cleanup
        return 1
    fi
    log "cases=$(cat "$TMP_DIR/cases.json")"

    log "submitting case_id=$CASE_ID"
    if ! curl -fsS -m 15 -X POST -H 'Content-Type: application/json' \
        -d "{\"case_id\":\"$CASE_ID\"}" "$BASE/api/solve" -o "$TMP_DIR/solve.json"; then
        log "FAIL: POST /api/solve failed"
        cleanup
        return 1
    fi
    local job
    job="$(json_field "$TMP_DIR/solve.json" job_id)"
    if [ -z "$job" ]; then
        log "FAIL: no job_id in solve response: $(cat "$TMP_DIR/solve.json")"
        cleanup
        return 1
    fi
    log "job=$job"

    log "polling for a terminal state (max ${MAX_WAIT}s)"
    local start="$SECONDS"
    local status=""
    local job_dir="$REPO_ROOT/backend/jobs/$job"
    while [ $((SECONDS - start)) -lt "$MAX_WAIT" ]; do
        if [ -f "$job_dir/log.simpleFoam" ] && grep -q "Unknown function type" "$job_dir/log.simpleFoam"; then
            log "FAIL: function object did not load; stopping instead of waiting for the full solve."
            log "      (neither forces nor forceCoeffs will write output without libforces.so)"
            grep -m1 "Unknown function type" "$job_dir/log.simpleFoam"
            log "      Fix: add libs (\"libforces.so\") to each function object in system/controlDict."
            cleanup
            return 1
        fi
        if curl -fsS -m 10 "$BASE/api/jobs/$job" -o "$TMP_DIR/job.json"; then
            status="$(json_field "$TMP_DIR/job.json" status)"
            log "status=$status elapsed=$((SECONDS - start))s"
            if [ "$status" = "completed" ] || [ "$status" = "failed" ]; then
                break
            fi
        else
            log "poll transport error; retrying"
        fi
        sleep 5
    done
    if [ "$status" != "completed" ]; then
        log "FAIL: job ended as '${status:-unknown}'. Read backend/jobs/$job/log.* on the host."
        cleanup
        return 1
    fi

    log "fetching analysis"
    if ! curl -fsS -m 60 "$BASE/api/jobs/$job/analysis" -o "$TMP_DIR/analysis.json"; then
        log "FAIL: /analysis did not answer"
        cleanup
        return 1
    fi

    python3 - "$TMP_DIR/analysis.json" "$job" <<'PY'
import json
import sys

data = json.load(open(sys.argv[1], encoding="utf-8"))
job = sys.argv[2]
forces = data.get("forces")
coefs = data.get("force_coefficients")
print(f"analysis.source={data.get('source')} points={data.get('n_points')}")
if not forces and not coefs:
    print("FAIL: neither postProcessing/forces nor postProcessing/forceCoeffs produced output.")
    print("      Read postProcessing/ and log.simpleFoam in the job dir.")
    raise SystemExit(1)
if forces:
    print("forces:", json.dumps(forces, indent=2))
if coefs:
    print("force_coefficients:", json.dumps(coefs, indent=2))
cd = forces.get("drag_coefficient") if forces else None
cl = forces.get("lift_coefficient") if forces else None
if cd is None and coefs:
    cd = coefs.get("Cd")
if cl is None and coefs:
    cl = coefs.get("Cl")
if cd is None:
    print("FAIL: force output parsed but no Cd. Add reference_area_m2 + free-stream")
    print("      values to case_catalog.py for this case.")
    raise SystemExit(1)
print(f"PASS: job {job} produced force output (Cd={cd}, Cl={cl})")
print("Next: review these numbers, then set verified=True in backend/case_catalog.py")
print("      only if the run is sound. Until then the UI calls it screening.")
PY
    rc=$?
    cleanup
    return "$rc"
}

main "$@"
