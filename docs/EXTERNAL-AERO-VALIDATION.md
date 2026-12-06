# External-aero validation — cube, cylinder, mesh independence

Status: **plan + first UI slice**. The app now exposes a selectable external case
(`building`) and the force card; the benchmark cases and the mesh study below are
the next host unit. No claim of general external-aero validation is made yet.

## Why

"Real 3D external aero is not optional." The verified building box is one geometry
at one speed. Before broadening to arbitrary STL or claiming general bluff-body
accuracy, compare against published drag and show the result is not mesh-dependent.

## Benchmarks

| Shape | Geometry | Reference area | Published target | Source |
|---|---|---|---|---|
| Cube | 1 x 1 x 1 m, sharp edges | frontal 1 m² | Cd ~ 1.05 at Re ~ 1e5 | standard bluff-body data (document edition) |
| Cylinder | D = 1 m, H = 2 m, smooth | frontal D·H = 2 m² | Cd ~ 1.2 at Re ~ 1e5 | standard circular-cylinder data (document edition) |
| Building box | 1 x 1 x 2 m | frontal 2 m² | measured 1.148 (job e607a317) | `docs/evidence/external-case-building.json` |

Record the exact source and edition before using a target. The building value is
the current regression baseline.

The benchmark cases run at **1.5 m/s** (`scripts/make_bench_cases.py`), i.e.
Re = U·L/ν = 1.5 × 1 / 1.5e-5 = **1e5**, to match the published targets. Running
at 10 m/s puts the cylinder at Re ≈ 6.7e5 (drag crisis, Cd ≈ 0.34–0.42), so the
1.2 target does not apply there.

## Mesh independence

Run each shape at three refinement levels (snappy `level (1 2)`, `(2 3)`, `(3 4)`)
with the same domain and endTime. Record cell count, `checkMesh` result, and Cd/Cl.

Acceptance for screening evidence:
- Cd within **15%** of the published target at the medium mesh;
- Cd change **≤10%** between medium and fine;
- the fine mesh passes `checkMesh`; no negative-volume or non-orthogonality failure;
- the reference area and axes are recorded with the coefficient.

## Cases and script (next)

- Add `backend/cases/cube/` and `backend/cases/cylinder/` by cloning the building
  template and replacing `constant/triSurface/body.stl` + reference area in the
  catalog.
- Generate the STLs with a deterministic script (like `scripts/make_building_stl.py`).
- Add `scripts/bench-external-aero.sh`: run each case at the three mesh levels on
  the OpenFOAM host, parse `postProcessing/forces`/`forceCoeffs`, compare, and write
  `docs/evidence/external-case-<shape>.json`.
- Keep `verified=False` in `backend/case_catalog.py` until the run is reviewed; the
  evidence gate already fails a verified external case without its JSON.

## What will fail

- Presenting a single mesh/speed as general validation.
- Comparing Cd without the reference area (NASA: coefficients use many areas).
- Reusing the chordwise Cp chart for a bluff body (the app now shows a note and the
  force card for an external job).
- Marking a benchmark verified before the evidence JSON exists.
