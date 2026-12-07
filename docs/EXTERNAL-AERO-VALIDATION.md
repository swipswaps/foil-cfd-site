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
| Cylinder | D = 1 m, infinite span (y-axis, symmetryPlane ends), smooth | frontal D·span = 10 m² | Cd ~ 1.2 at Re ~ 1e5 | standard circular-cylinder data (document edition) |
| Building box | 1 x 1 x 2 m | frontal 2 m² | measured 1.148 (job e607a317) | `docs/evidence/external-case-building.json` |

Record the exact source and edition before using a target. The building value is
the current regression baseline.

The benchmark cases run at **1.5 m/s** (`scripts/make_bench_cases.py`), i.e.
Re = U·L/ν = 1.5 × 1 / 1.5e-5 = **1e5**, to match the published targets. Running
at 10 m/s puts the cylinder at Re ≈ 6.7e5 (drag crisis, Cd ≈ 0.34–0.42), so the
1.2 target does not apply there.

### Cylinder model: infinite span (2026-12-07)

The benchmark cylinder is now a **y-axis infinite-span model**: it crosses the
spanwise `symmetryPlane` ends (`wallYmin`/`wallYmax`), so the spanwise-uniform
flow reproduces the 2D cylinder. Frontal area `Aref = D·span = 10 m²`, `lRef =
D = 1 m`. This removes the free-end confound of the earlier finite H/D = 2 case.

### Measured at Re 1e5

Cube from the full run (`docs/evidence/external-bench-20261206T224032Z.json`);
cylinder from the infinite-span run (`docs/evidence/external-bench-20261207T020506Z.json`).

| Case | Cd coarse | Cd medium | Cd fine | Verdict |
|---|---:|---:|---:|---|
| Cube (target 1.05) | 0.947 | 0.979 | 1.007 | pass — within 15%, mesh change ≤3.4% |
| Cylinder, infinite span (target 1.2) | 0.604 | 0.347 | timed out (>1500 s) | **fail** — −71% at medium; not mesh-converged |

**Deduction.** The geometry fix is necessary but not sufficient. Steady RANS
(`simpleFoam`, k-epsilon) converges to a symmetric steady wake (`Cl ≈ 0`) whose
Cd is strongly mesh-dependent (0.60 → 0.35) and far below the experimental
time-averaged subcritical value (~1.2). That is the known limitation of *steady*
RANS: it suppresses the vortex shedding that produces the base suction at
Re ≈ 1e5, so no steady model can validate this target.

**Best modeling decision (next).** Run **unsteady URANS** (`pimpleFoam`) with
k-omega SST on the same infinite-span mesh and time-average Cd over several
shedding cycles. Required changes: choose the solver from the `application`
entry in `controlDict`, add transient `ddtSchemes`/`PIMPLE` settings, and
time-average `coefficient.dat` over the last cycles. Until that run exists, the
cylinder is a **steady baseline, not a 1.2 pass**, and generic STL stays gated.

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
