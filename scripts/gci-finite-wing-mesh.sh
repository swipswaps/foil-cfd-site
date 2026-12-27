#!/usr/bin/env bash
# scripts/gci-finite-wing-mesh.sh — M1 mesh-family scale calibration.
#
# Generates the deterministic half-wing blockMesh family (levels 1..3) for the
# finite-span 3D structured GCI and runs the blockMesh/checkMesh acceptance
# gate on each level. Emits a manifest.json per level.
#
# This is the M1 step of docs/HANDOFF-2026-12-26-finite-span-3d-structured-gci.md.
# It produces meshes only (no solver result, no GCI claim).
#
# Requirements: Python 3 (for the generator) and OpenFOAM v2312 (blockMesh,
# checkMesh) on PATH, or run inside the foil-cfd-site-backend:openfoam container.
#
# Usage:
#   bash scripts/gci-finite-wing-mesh.sh                 # all levels 1..3
#   bash scripts/gci-finite-wing-mesh.sh 2               # single level
#   OUT=/tmp/gci-wing bash scripts/gci-finite-wing-mesh.sh  # output root
#
set -o pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT" || exit 3
BACKEND="$REPO_ROOT/backend"
GEN="$BACKEND/gci_finite_wing.py"
OUT="${OUT:-$REPO_ROOT/backend/cases/naca0012-half-wing}"
LEVELS="${*:-1 2 3}"

have() { command -v "$1" >/dev/null 2>&1; }

if ! have python3; then
    printf 'FAIL: python3 not on PATH\n' >&2
    exit 3
fi
if ! python3 -c "import gci_finite_wing" 2>/dev/null; then
    export PYTHONPATH="$BACKEND"
fi
python3 -c "import gci_finite_wing" 2>/dev/null || {
    printf 'FAIL: cannot import gci_finite_wing from %s\n' "$BACKEND" >&2
    exit 3
}

HAVE_OFOAM=0
have blockMesh && have checkMesh && HAVE_OFOAM=1

ok=0
for level in $LEVELS; do
    L="$OUT/L$level"
    mkdir -p "$L"
    printf '== level %d: generate mesh ===\n' "$level"
    python3 "$GEN" --level "$level" --r 1.3 --out "$L" > "$L/manifest.json" 2>&1 || {
        printf 'FAIL: level %d generation failed\n' "$level" >&2
        ok=1
        continue
    }

    if [ "$HAVE_OFOAM" -eq 1 ]; then
        printf '%s\n' "--- blockMesh ---"
        blockMesh -case "$L" > "$L/log.blockMesh" 2>&1
        bm_rc=$?
        printf 'blockMesh rc=%s\n' "$bm_rc"
        printf '%s\n' "--- checkMesh ---"
        checkMesh -case "$L" -allGeometry -allTopology > "$L/log.checkMesh" 2>&1
        cm_rc=$?
        printf 'checkMesh rc=%s\n' "$cm_rc"
        if [ "$bm_rc" -ne 0 ] || [ "$cm_rc" -ne 0 ]; then
            printf 'WARN: level %d gate did not pass cleanly; see %s/log.blockMesh and %s/log.checkMesh\n' \
                "$level" "$L" "$L" >&2
            ok=1
        else
            printf 'level %d gate PASS (Mesh OK)\n' "$level"
        fi
    else
        printf 'WARN: OpenFOAM not on PATH; skipping blockMesh/checkMesh gate for level %d\n' "$level" >&2
    fi
done

if [ "$ok" -ne 0 ]; then
    printf '\nM1 mesh family: one or more levels did not pass cleanly.\n' >&2
    exit 1
fi
printf '\nM1 mesh family: all levels generated; gate passed where OpenFOAM available.\n'
exit 0
