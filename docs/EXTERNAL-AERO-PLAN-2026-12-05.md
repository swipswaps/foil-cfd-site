# External-aero case — plan and first increment (2026-12-05)

This is the plan and the first code increment for the gap the handoff names:
the live solver only runs a two-dimensional (2D) channel, so buildings, solar
arrays, tents, and vegetation are screening cards, not solved external-aero
cases.

## In plain terms

The app can already inspect a mesh and run a real OpenFOAM solve, but that solve
is flow through a box, not flow over a body. This increment adds the pieces that
turn a solved body into a force number: an external case template, the OpenFOAM
`forces`/`forceCoeffs` function objects, a parser for their output, a case
catalog that says "screening" until the case is verified, and a lab card that
shows Cd/Cl with the reference area. The building template **is now verified**
on a host (2026-12-05: Cd 1.148, Cl -0.0187), and the evidence is recorded in
`docs/evidence/external-case-building.json`. It remains screening evidence, not
ASCE/SEI 7-22 compliance.

## What landed in this increment

| Piece | File | Test |
|---|---|---|
| Newton-valued force parser | `backend/forces_reader.py` | `backend/test_forces_reader.py` (12 tests) |
| `forceCoeffs` coefficient reader | `backend/forces_reader.py` | same |
| Case catalog with `external_aero` + `verified` | `backend/case_catalog.py` | `backend/test_case_catalog.py` (5 tests) |
| Binary body STL generator | `scripts/make_building_stl.py` | watertight check in geometry adapter |
| External case template | `backend/cases/building/` | `backend/test_building_case.py` (structure + evidence gate) |
| Verification evidence gate | `backend/case_catalog.py` | `backend/test_building_case.py` (false-claim test) |
| Host verification result | `docs/evidence/external-case-building.json` | `verify-external-case.sh` PASS 2026-12-05 |
| `/api/cases`, external solve pipeline, health flags | `backend/main.py` | CI `Assert case catalog…` |
| Force summary in job analysis | `backend/cfd_analysis.py` | parser tests + CI |
| Solver forces card | `src/components/SolverForcesCard.tsx` | typecheck, build, bundle budget |
| Case metadata client | `src/lib/cases.ts` | typecheck |
| Host verifier | `scripts/verify-external-case.sh` | `bash -n`; run on host |

Measured in this sandbox (2026-12-05):

- `python3 -m unittest discover -s backend -p 'test_*.py' -v` → **39 passed**.
- `npm run lint` → clean; `npm run typecheck` → clean.
- `npm run build` → built; bundle budget **PASS** (total JS gzip 880626 B /
  960000 B).
- `bash -n scripts/verify-external-case.sh` → clean.
- Body STL: `watertight=true`, 12 triangles, volume 2.0 m³, dimensions
  `[1, 1, 2]`, orientation positive.

Host run (2026-12-05, job `e607a317`, endTime 300):

- `force.dat`: drag 140.63 N, lift -2.295 N; 96,102 surface points.
- `Cd 1.147972`, `Cl -0.018732`; `coefficient.dat` agrees to 6 decimals.
- `blockMesh`, `snappyHexMesh`, `checkMesh`, and `simpleFoam` completed with no
  `Unknown function type` warning.

## The contract this enforces

1. A coefficient is only shown with its reference area and free-stream values.
   A bare Cd is not comparable across sources (NASA: drag coefficients are
   reported against many different areas).
2. A case is not `solver` provenance until `verified=True`. An unverified
   external template is `screening`; the UI must say so.
3. Buildings and rooftop solar remain screening even after verification. The
   governing standard is ASCE/SEI 7-22 and a licensed engineer.
4. The chordwise Cp chart is never relabelled as a bluff-body wind load.

## Phases

### Phase 1 — force plumbing (this increment)

- Parse `postProcessing/forces/*/force.dat` (OpenFOAM v2312 columns: total,
  pressure, viscous; older combined `forces.dat` is also accepted, and
  `moment.dat` is never read as a force) and
  `postProcessing/forceCoeffs/*/coefficient.dat`.
- Return raw newtons always; return Cd/Cl only when the case supplies
  `reference_area_m2`, `free_stream_speed_ms`, and `fluid_density_kg_m3`.
- Show a Solver forces card and a one-line analysis summary with the area.

### Phase 2 — verify the building template on a host (done 2026-12-05)

- Run `bash scripts/verify-external-case.sh`.
- Read `backend/jobs/<job>/log.snappyHexMesh`, `log.checkMesh`,
  `log.simpleFoam`, and `postProcessing/forces/`.
- Confirm the mesh is not inverted, the body patch exists, and Cd is plausible
  for a 1 × 1 × 2 m box (order 1, not 0 or 1e9).
- Only then set `verified=True` in `backend/case_catalog.py`, commit
  `docs/evidence/external-case-building.json` with the measured run
  (`case_id`, `measured_at`, `forces_present: true`, `drag_coefficient`, and
  the mesh counts), and update this document. A test fails if an external case
  is marked verified without that evidence file.

### Phase 3 — UI case selection and provenance

- Add a case selector fed by `/api/cases` (replace the hardcoded
  `case_id: 'naca0012'` in `src/App.tsx`).
- Pass the selected case's `kind`, `reference_area_basis`, and `verified` flag
  into the lab so the header badge reads "Solver · external aero" only for a
  verified external case.
- Keep the existing Screening card for planning inputs; the Solver forces card
  is the solved counterpart.

### Phase 4 — physics coverage

- Add tests/benches against published bluff-body Cd (for example a cube) and
  document the turbulence model, mesh independence, and domain size.
- Add solar-array and tent templates with their own reference-area basis.
- Keep vegetation empirical (sail area + porosity), not a building-code case.
- Do not reuse the chordwise Cp chart for these bodies; use forces plus a
  surface integral.

## What will fail

- Claiming the single verified box generalizes to every building or solar array
  will fail: it is one geometry, one speed, one mesh. Broader cases need their
  own evidence. A new external case without `docs/evidence/external-case-<id>.json`
  is rejected as unverified by the test.
- Claiming code compliance for buildings or solar will fail: the case is
  screening evidence, not an ASCE/SEI 7-22 load case.
- Running the external case without `snappyHexMesh` will fail honestly: the
  solve thread reports "external-aero case needs snappyHexMesh, which is not on
  PATH" instead of silently running the channel.
- Omitting `libs ("libforces.so")` will fail silently (the solve completes with
  `Unknown function type forces` and writes no `postProcessing/`). A unit test
  now requires the `libs` entry on both function objects, the verifier stops on
  the warning, and `--smoke` proves the load in about a minute.
- Treating a coefficient from a different reference area as comparable will
  fail: the parser refuses to compute Cd/Cl without an area and free-stream.

## Open gaps (both senses)

Not done: only one body at one speed; no mesh-independence study; no
experimental validation; the UI still posts `naca0012`; no ground-boundary
validation; no layers.

Not excellent yet: the `verified` flag is a static catalog edit, not a signed
result; the forces axis convention is fixed (`x` drag, `z` lift) per case rather
than inferred; the analysis summary shares space with the surface summary.

## Exact next commands

Host verification (already passed 2026-12-05; re-run after changing the body,
mesh, or numerics):

```bash
cd /audit/foil-cfd-site
bash scripts/verify-external-case.sh --smoke   # ~1 min: proves libforces loads
bash scripts/verify-external-case.sh           # full 300-step solve + analysis
```

Local, no-OpenFOAM proof that the parser and catalog are sound:

```bash
cd /audit/foil-cfd-site
python3 -m unittest discover -s backend -p 'test_forces_reader.py' -v
python3 -m unittest discover -s backend -p 'test_case_catalog.py' -v
```

Verification line: the verifier prints `PASS: job <id> produced force output
(Cd=…, Cl=…)` when either `postProcessing/forces` or
`postProcessing/forceCoeffs` parsed and Cd/Cl were available; it prints `FAIL`
and the missing piece otherwise. `--smoke` prints the `postProcessing` tree so a
filename mismatch is visible in one run.
