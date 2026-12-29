# GCI verification plan and failure audit

Measured 2026-12-26 on `foil-cfd-site` `main` `4bfaa67` and host probes below.
Updated after implementing and passing the structured 2D section verification.
Deterministic finite-span 3D structured-wing implementation handoff:
[`docs/HANDOFF-2026-12-26-finite-span-3d-structured-gci.md`](HANDOFF-2026-12-26-finite-span-3d-structured-gci.md).

## Answer audit

The previous answer's claims were rechecked against host evidence:

- 99.6–99.9% body-face prism coverage, 123,696 / 178,646 / 250,033 cells,
  all `Mesh OK`, body-average y+ 269.5 / 263.7 / 276.7: **true**.
- Local max y+ 1815–2050 on <0.4% unlayered faces: **true and disclosed**.
- GCI inconclusive, not asymptotic: **true**; no fabricated order.
- Typo in the previous chat answer ("ailing to keep") meant **"Failing to keep"**;
  no repository file contained the typo.

## Current status (GCI v6)

| Level | Blocks | Cells | Coverage | y+ avg / max | Cd | Cl |
|---|---|---|---|---|---|---|
| 1 | 54/36/36 | 123,696 | 99.89% | 269 / 1815 | 0.0468 | 0.3400 |
| 2 | 62/42/42 | 178,646 | 99.69% | 264 / 2050 | 0.0513 | 0.3301 |
| 3 | 70/48/48 | 250,033 | 99.64% | 277 / 2044 | 0.0374 | 0.3509 |

All three meshes pass `checkMesh`; both Cd and Cl oscillate, so the endpoint
returns `inconclusive`.

## Root-cause probes (40 iterations, 1.3 mm first layer, kEpsilon)

| Blocks | Cells | Coverage | y+ avg | Cd | Cl |
|---|---|---|---|---|---|
| 58/39/39 | 150,085 | 99.69% | 288 | 0.0388 | 0.3594 |
| 60/40/40 | 162,423 | 99.88% | 268 | 0.0427 | 0.3306 |
| 62/42/42 | 178,646 | 99.69% | 264 | 0.0513 | 0.3301 |
| 64/43/43 | 193,562 | 99.67% | 288 | 0.0367 | 0.3476 |
| 70/48/48 | 250,033 | 99.64% | 277 | 0.0374 | 0.3509 |

- The jump is **not** caused by wall y+ (all averages 264–288) or coverage (all ≥99.6%).
- Trailing-edge geometry from snapped body vertices differs per mesh: at 95% chord
  thickness ranges 0.0010–0.0021 m and TE x-location ranges 0.1359–0.1391 m on a
  0.14 m chord. The STL has a zero-thickness sharp trailing edge, smaller than
  one surface cell (~0.005 m), so snappy snapping invents a different effective TE
  per grid and pressure drag becomes topology-dependent (pressure Cd 0.030–0.045).
- `surfaceFeatureExtract` (includedAngle 150, features level 2) was tested on the
  54-block case: mesh became 120,065 cells, coverage dropped to 95.3%, max
  skewness 4.0177 (2 faces) failed `checkMesh`, and layer addition took >5 min
  before aborting. Explicit feature snapping is not viable with this layer stack.

## Finite-span 3D structured path: graded, M3 run inconclusive (2026-12-28/29)

`backend/gci_finite_wing.py` emits a conformal half-wing H-grid with a wall
normal wall strip: 14 wing-region and 15 tip-region blocks per span interval
(8/9 base + split upper/lower strips), standard NACA 0012 thickness (`5 * t`),
half-span `3.2857` chord lengths, small blunt LE/TE closure faces, and all 11
field/far-field patches populated. Wall-normal grading uses the pre-selected
`R=1.2`, `4` base layers (scales to 5/7 with level), target `y+≈200` from
Schlichting flat-plate `Cf = 0.058 Re^-0.2`; tip-farfield stations cluster
toward `wingTip`, and streamwise cells cluster toward the LE/TE closure faces.

The full 1200-iteration M3 host pipeline completed level 1-3 on 2026-12-28/29
(`fwgci-20261228T200404Z-369970`, 4509.7 s), standard `checkMesh` **Mesh OK**,
one connected region, no `defaultFaces`:

| Level | Cells | Max non-ortho | Max skew | `wing` y+ avg/max | `wingTip` y+ max | Cd | Cl |
|---|---|---|---|---|---|---|---|
| 1 | 27,216 | 29.35° | 0.347 | 111.90 / 203.29 | 119.98 | -0.030933 | -0.355273 |
| 2 | 59,742 | 32.00° | 0.350 | 109.67 / 196.06 | 120.01 | -0.031498 | -0.354705 |
| 3 | 129,700 | 34.48° | 0.424 | 107.77 / 185.23 | 123.18 | -0.030693 | -0.356621 |

h ratios **1.2949 / 1.2996** pass; residual reduction and last-20 drift gates
pass; y+ gate (<300) passes. Cd and Cl are non-monotonic/oscillatory, so both
GCI gates return **inconclusive** and the run status is `inconclusive`. Primary
`docs/evidence/hydrofoil-gci-finite-wing.json` remains absent honestly; the
labelled attempt is `docs/evidence/hydrofoil-gci-finite-wing-attempt.json`.

**Strict `checkMesh -allGeometry -allTopology` is advisory-red**: the
wall-resolved high-aspect cells fail the determinant/interpolation-weight/
volume-ratio checks (`Failed 3 mesh checks`, 0 concave cells). This is the
documented wall-grading vs determinant trade-off at the current tangential
resolution; primary gate is standard `checkMesh`, matching the arbitrary STL
path. The strict advisory is recorded as `CHECKMESH_STRICT_FAILED` warning
records in the pipeline's `errors.json` / `evaluation.json`, never hidden.

Reusable scripts (no paste-only commands):
- `bash scripts/gci-finite-wing-e2e.sh --mesh-only` — mesh-only matrix +
  `events.jsonl` / `errors.json` / `evaluation.json`.
- `bash scripts/gci-finite-wing-e2e.sh --levels 1 2 3 --iterations 1200 --resume`
  — full host pipeline; writes `docs/evidence/hydrofoil-gci-finite-wing.json`
  only on a real gate pass, otherwise the labelled attempt file.
- `bash scripts/verify-finite-wing-gci.sh [--require-pass] [--ui] [root]` —
  verifies events/errors hashes and counts, writes `evaluation-summary.json`,
  `gci_errors.json`, `telemetry-once.jsonl`, prints verbatim
  EVENT/ERROR/SYSTEM/APP records, and never overwrites `evaluation.json`.
- `bash scripts/record-finite-wing-evidence.sh` — Playwright built-in WebM UI
  walkthrough, H.264 MP4 conversion, screenshot-frame fallback and ffprobe
  verification.

Real UI evidence: `docs/evidence/screenshots/gci-finite-wing-ui.mp4`,
`gci-finite-wing-real-ui.png` and `gci-finite-wing-ui-evaluation.json`
(30-iteration live host demonstration; GCI inconclusive, table shows three
Mesh OK levels and wing y+ under 300). Verified 2026-12-29 with
`verify-finite-wing-gci.sh --ui` against the current `openfoam-fwui` image:
UI status `pass`, 5 screenshots, H.264 1440x900 374 s MP4, 0 errors; the
older running 8002 image lacks `structuredX3d` and returns HTTP 422.
This is separate from the passing arbitrary STL/OBJ path.

## Implemented and passed: arbitrary STL/OBJ snappy path

The geometry-driven path from
[`docs/HANDOFF-2026-12-27-arbitrary-stl-obj-gci.md`](HANDOFF-2026-12-27-arbitrary-stl-obj-gci.md)
now passes its named benchmark on the OpenFOAM 2312 host
(`docs/evidence/gci-stl-benchmark.json`, fixture `gci-ellipsoid.stl`, laminar
Re≈97, 250 iterations):

| Level | Cells | h (m) | Cd | Cl | y+ max | Mesh |
|---|---|---|---|---|---|---|
| 1 | 11,769 | 0.4203 | 3.7391 | 0.1753 | 1.45 | OK |
| 2 | 34,473 | 0.2938 | 3.9433 | 0.2007 | 1.07 | OK |
| 3 | 90,352 | 0.2131 | 4.0456 | 0.2080 | 0.80 | OK |

h ratios **1.379 / 1.431**, Cd GCI **ok** (p=1.71, fine GCI 4.33%, asym 1.026),
Cl GCI **ok** (p=3.29, fine GCI 2.35%, asym 1.037), all standard `checkMesh`
Mesh OK, residuals >3 orders, last-20 drift <0.5%, all wall y+ ≤300.

Fixes applied from official docs, forum guidance and GitHub code:

1. **Sharp features:** `surfaceFeatureExtract` (includedAngle 150) +
   `features ("body.eMesh")` preserves sharp edges (fixed box/wedge volume and
   force consistency); official OpenFOAM user guide and OpenFOAM-dev
   `surfaceFeatureExtractDict.cfg`, matching a public snappyHexMesh example
   (links in `backend/fixtures/README.md`). Smooth profiles disable it via
   `surface_features: false`.
2. **Refinement policy:** body-box `refinementRegions` level 4 with 0.15 L
   margin resolves curved geometry without local surface refinement; counts
   scale geometrically (r=1.4, integer-safe) so actual h ratios exceed 1.3.
3. **Laminar low-Re verification fixture:** smooth closed 5:1 prolate spheroid
   (`gci-ellipsoid.stl`), laminar, Re≈97, y+ ≤1.5 without wall layers, so the
   verification target is discretization convergence (not turbulence-model
   validation). Mixture of mild `checkMesh -allGeometry` concave cells is
   advisory per CFD-Online guidance; standard `checkMesh` Mesh OK is the gate.
4. **Adapter/builder:** deterministic refinement box + feature dict, laminar
   field/turbulence manifests, `surfaceFeatureExtract` step in runner/API,
   evidence regression test `test_gci_stl_evidence_recomputes`.

UI evidence: `docs/evidence/screenshots/gci-stl-synthetic-ui.png` / `.mp4`
(light synthetic path) and `docs/evidence/screenshots/gci-stl-host-ui.png` /
`.mp4` (real OpenFOAM host run in Chrome, three solved levels and provenance).

## Implemented: structured 2D section verification (passed)

- Added `backend/gci_structured.py` and `backend/cases/naca0012-2d/` using the
  standard body-fitted C-grid topology (projected NACA 0012 STL, one empty
  extrusion layer), scaled to chord 1 m, matched Reynolds number 1.404e6 and
  4.5° incidence.
- `POST /api/hydrofoil/gci` with `mode: "structured2d"` runs three grids
  (4,000 / 10,240 / 25,200 cells, 1200 iterations) and the UI has **Run
  structured 2D GCI**. Real host result
  (`docs/evidence/hydrofoil-gci-structured-2d.json`, 955 s):
  - All three meshes **Mesh OK**, y+ avg **124 / 86 / 58** (max 175 / 120 / 84).
  - Cd GCI: **ok**, p=4.25, GCI fine **0.94%**, asymptotic ratio **0.981**.
  - Cl GCI: **ok**, p=3.19, GCI fine **0.29%**, asymptotic ratio **1.004**.
  - Chrome UI verified: `docs/evidence/screenshots/gci-structured-2d-real-ui.png`.
- Boundary: 2D infinite span at matched Re/alpha (no wing-tip effects); it
  verifies the section discretization, not the finite-span 3D source term.

## Next-step attempt: 3D symmetry-span structured mode (not shipped)

The same structured C-grid was extended experimentally to a 3D symmetry-span
wing (`front`/`back` symmetry planes, span thickness 0.92 m) with the same
4k/10k/25k cells. The level-1 and level-2 cases completed 1200 iterations
(log time 249 s / 673 s) but level-3 simpleFoam exceeded the 1800 s solver
timeout at ~800/1200 iterations (rc=124), so the experimental patch was reverted
and not shipped. A future
3D structured wing needs a cheaper level set or parallel solver / longer
timeout; the verified 2D section result remains the accepted numerical
benchmark for now.

## Fix plan

1. **Body-fitted GCI mesh path — done for the 2D section** (structured C-grid,
   matched Re/alpha, GCI ok for Cd and Cl). Still to do: finite-span 3D
   structured/periodic wing path with the same nested-ratio discipline; the
   concrete half-wing topology, determinism contract, milestones and test gates
   are in [`HANDOFF-2026-12-26-finite-span-3d-structured-gci.md`](HANDOFF-2026-12-26-finite-span-3d-structured-gci.md);
   keep the snappy case for parametric 3D solves. The arbitrary STL/OBJ source
   path (validation via `inspect_mesh_bytes`, source SHA-256, snappy family,
   async progress) is implemented per
   [`HANDOFF-2026-12-27-arbitrary-stl-obj-gci.md`](HANDOFF-2026-12-27-arbitrary-stl-obj-gci.md)
   and its named laminar low-Re benchmark now passes
   (`docs/evidence/gci-stl-benchmark.json`).
2. **If snappy is retained:** use a finite, mesh-resolved trailing-edge thickness
   (truncated/closed blunt TE with base ≥2 local cells) and a uniform surface
   refinement policy; screen candidate block counts mesh-only (`checkMesh`,
   coverage, TE thickness) before spending solve time.
3. **Convergence gate:** only mark GCI `ok` when Cd and Cl are both monotonic,
   `0.5 <= p <= 8`, asymptotic ratio `0.9–1.1`, all meshes `Mesh OK`, and
   coefficient drift over the last 20 iterations is <0.5%. Otherwise return
   `inconclusive` with the reason.
4. **Wall target gate:** require body-average y+ <=300 and either all-face max y+
   <=300 or an explicit list of unlayered faces; close remaining 6–34 faces via
   the structured path or local refinement before another GCI claim.
5. **Next test commands (scripted):**
   - Mesh-only matrix: `surfaceCheck`, `checkMesh`, coverage, TE thickness.
   - Solve 80 iterations per grid; compare `forceCoeffs` pressure/viscous split.
   - Persist `docs/evidence/hydrofoil-gci-<version>.json` and verify UI in Chrome.

## Out of scope

Full multiphase cavitation/free-surface CFD, FEA/class certification,
transition-resolved AUV solver and URANS racing dynamics remain screening
indicators only, as documented in README.
