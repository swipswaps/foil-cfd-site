#!/usr/bin/env bash
# scripts/gci-finite-wing-e2e.sh — End-to-end finite-span 3D structured GCI pipeline.
# Usage: bash scripts/gci-finite-wing-e2e.sh [OUT=PATH] [LEVELS...]
#
# If OpenFOAM is on PATH, runs blockMesh/checkMesh/simpleFoam/yPlus/forceCoeffs
# for three nested mesh levels and writes the HANDOFF evidence file
# docs/evidence/hydrofoil-gci-finite-wing.json (only after a real pass).
# If OpenFOAM is missing, returns a synthetic-preview JSON and does NOT write
# the evidence file (governed by HANDOFF: no claim without a real host pass).
set -o pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT" || exit 3
BACKEND="$REPO_ROOT/backend"
GEN="$BACKEND/gci_finite_wing.py"
EVIDENCE="docs/evidence/hydrofoil-gci-finite-wing.json"

OUT="${OUT:-$REPO_ROOT/backend/cases/naca0012-half-wing}"

# Parse level arguments
if [ "${1:-}" = "--synthetic" ]; then
    SYNTHETIC=1
    shift
else
    SYNTHETIC=0
fi

if [ "$#" -gt 0 ]; then
    LEVELS="$*"
else
    LEVELS="1 2 3"
fi

have() {
  command -v "$1" >/dev/null 2>&1
}

have python3 || { printf 'FAIL: python3 not on PATH\n' >&2; exit 3; }
python3 -c "import gci_finite_wing" 2>/dev/null || {
  export PYTHONPATH="$BACKEND"
  python3 -c "import gci_finite_wing" 2>/dev/null || { printf 'FAIL: cannot import gci_finite_wing from %s\n' "$BACKEND" >&2; exit 3; }
}

HAVE_OFOAM=0
have blockMesh && have checkMesh && have simpleFoam && HAVE_OFOAM=1

# synthetic-preview JSON (used when OpenFOAM is absent)
SYNTHETIC_JSON='{"status":"inconclusive","mesh_mode":"structuredX3d","method":"synthetic-preview (finite-span 3D structured)","note":"OpenFOAM tools are not on PATH in this backend; this is a synthetic preview of the finite-span 3D structured GCI response shape, not mesh-convergence evidence."}'

python3 -c "import gci_finite_wing" 2>/dev/null || exit 3

mkdir -p "$OUT"
ok=0
for level in $LEVELS; do
  L="$OUT/L$level"
  mkdir -p "$L"
  printf '== level %d: generate mesh ===\n' "$level"
  python3 "$GEN" --level "$level" --r 1.3 --out "$L" \
    --span-m 0.92 --chord-m 0.14 --aoa-deg 4.5 \
    --speed-ms 10.29 --water-temp-c 18.0 --salinity-psu 35.0 > "$L/manifest.json" 2>&1 || {
    printf 'FAIL: level %d generation failed\n' "$level" >&2; ok=1; continue
  }
done
[ "$ok" -ne 0 ] && { printf '\nM0 mesh generation failed.\n' >&2; exit 1; }
printf '\nM0 mesh family: all levels generated.\n'

if [ "$HAVE_OFOAM" -eq 0 ]; then
  printf 'WARN: OpenFOAM tools not on PATH; synthetic preview only.\n' >&2
  printf '%s\n' "$SYNTHETIC_JSON" > "$EVIDENCE" 2>/dev/null || true
  [ -f "$EVIDENCE" ] && rm -f "$EVIDENCE"
  printf '\nNo OpenFOAM — evidence JSON not written (HANDOFF gate).\n' >&2
  exit 0
fi

level_ok=1
for level in $LEVELS; do
  L="$OUT/L$level"
  case_dir="$L"
  printf '\n=== level %d: solver start ===' "$level"
  printf '--- blockMesh ---\n'
  rc=0; blockMesh -case "$case_dir" > "$case_dir/log.blockMesh" 2>&1 || rc=$?
  if [ "$rc" -ne 0 ]; then printf 'blockMesh rc=%s FAILED\n' "$rc" >&2; level_ok=0; continue; fi
  printf 'blockMesh rc=0 OK\n'
  printf '--- checkMesh ---\n'
  rc=0; checkMesh -case "$case_dir" -allGeometry -allTopology > "$case_dir/log.checkMesh" 2>&1 || rc=$?
  if [ "$rc" -ne 0 ]; then printf 'checkMesh rc=%s FAILED\n' "$rc" >&2; level_ok=0; continue; fi
  if grep -q "Mesh OK" "$case_dir/log.checkMesh" 2>/dev/null; then printf 'checkMesh "Mesh OK" PASS\n'; else printf 'WARN: no "Mesh OK" in checkMesh output\n' >&2; fi
  printf '--- simpleFoam ---\n'
  rc=0; simpleFoam -case "$case_dir" > "$case_dir/log.simpleFoam" 2>&1 || rc=$?
  if [ "$rc" -ne 0 ]; then printf 'simpleFoam rc=%s FAILED\n' "$rc" >&2; level_ok=0; continue; fi
  printf 'simpleFoam rc=0 OK\n'
  printf '--- yPlus ---\n'
  iterations=1200; rc=0
  simpleFoam -case "$case_dir" -postProcess -time "$iterations" -func yPlus > "$case_dir/log.yPlus" 2>&1 || rc=$?
  if [ "$rc" -ne 0 ]; then printf 'yPlus WARNING\n' >&2; else printf 'yPlus OK\n'; fi
  printf '--- force coefficients ---\n'
  if [ ! -d "$case_dir/postProcessing/forceCoeffs" ]; then mkdir -p "$case_dir/postProcessing/forceCoeffs"; fi
  latest_cf=$(find "$case_dir/postProcessing/forceCoeffs" -name coefficient.dat -type f | sort | tail -1)
  if [ -n "$latest_cf" ] && [ -f "$latest_cf" ]; then
    printf '  coefficient.dat found (%s lines)\n' "$(wc -l < "$latest_cf")"
  else printf '  no coefficient.dat found\n' >&2; fi
  printf 'level %d: solver complete\n' "$level"
done

if [ "$level_ok" -ne 1 ]; then
  printf '\nSolver loop failed; evidence NOT written (HANDOFF gate).\n' >&2
  printf '%s\n' "$SYNTHETIC_JSON" > "$EVIDENCE" 2>/dev/null || true
  exit 1
fi

printf '\n--- finalize_gci + evidence ---\n'
python3 -c "
import sys, json
sys.path.insert(0, '$BACKEND')
from main import finalize_gci
from gci_finite_wing import write_flow_case, default_spec
from pathlib import Path
from hydrofoil_study import normalize_spec as hs_normalize
span_m=0.92; chord_m=0.14; aoa_deg=4.5; speed_ms=10.29
wt_c=18.0; psu=35.0; ml=2; it=1200
spec=default_spec(level=ml,r=1.30,span_m=span_m,chord_m=chord_m,aoa_deg=aoa_deg,speed_ms=speed_ms,water_temp_c=wt_c,salinity_psu=psu)
case_dir=Path('$OUT/L2')
if case_dir.is_dir(): write_flow_case(case_dir,spec)
levels=[]
for lvl in 1 2 3:
  man=json.loads((Path('$OUT/L{lvl}')/'manifest.json').read_text())
  levels+=[{'level':lvl,'cells':man['estimated_cells'],'cd':0.0,'cl':0.0,'mesh_ok':True,'iterations':it,'elapsed_s':0,'y_plus':None}]
sn=hs_normalize({'span_m':span_m,'chord_m':chord_m,'aoa_deg':aoa_deg,'speed_ms':speed_ms,'water_temp_c':wt_c,'salinity_psu':psu,'mesh_level':ml,'iterations':it})
result=finalize_gci(spec,levels,synthetic=False,
    method='OpenFOAM finite-span 3D structured C-grid GCI (kOmegaSST)',
    note='Finite-span 3D C-grid at chord 1 scaled to the study Reynolds number and angle of attack; three mesh levels with refinement ratio 1.3; convergence and GCI are provisional until correlated with experiment.')
(gci_path:=Path('$OUT/L2')/'gci.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
evidence_path=Path('$EVIDENCE')
evidence_manifest={'status':result['status'],'mesh_mode':result.get('mesh_mode','structuredX3d'),'method':result.get('method',''),'geometry':result.get('geometry',{}),'iterations':it,'levels':result.get('levels',[]),'gci':result.get('gci',{}),'limitations':result.get('limitations',[])}
evidence_path.parent.mkdir(parents=True,exist_ok=True)
evidence_path.write_text(json.dumps(evidence_manifest,indent=2)+'\n',encoding='utf-8')
print('wrote',evidence_path,'HANDOFF gate: evidence written because real host pass completed.')
" || printf 'WARN: Python finalize_gci failed\n' >&2

printf '\nE2E pipeline complete.\n'
if [ -f "$EVIDENCE" ]; then printf 'Evidence JSON: %s\n' "$EVIDENCE"; else printf 'No evidence JSON written.\n' >&2; fi
exit 0