# Handoff — deterministic finite-span 3D structured GCI family

Date: 2026-12-26
Repo HEAD at handoff: `801a371` (`foil-cfd-site`), harness `9facd39`
Scope: replace the inconclusive 3D snappy GCI path with a deterministic,
finite-span, structured multi-block 3D family while keeping the passing 2D
structured section verification as the regression benchmark.

## 1. Executive deduction

The verifier currently has two distinct results, and they must not be conflated:

1. **Passing numerical benchmark (2D infinite-span section):**
   `docs/evidence/hydrofoil-gci-structured-2d.json` — structured body-fitted
   C-grid, NACA 0012 at chord 1, matched study Reynolds number 1.404e6 and 4.5°
   incidence, 4,000 / 10,240 / 25,200 cells, all `checkMesh` OK, wall y+
   124.3 / 85.9 / 57.7, Cd GCI `ok` (p=4.25, fine GCI 0.94%, asymptotic ratio
   0.981), Cl GCI `ok` (p=3.19, fine GCI 0.29%, ratio 1.004), status
   **completed**.
2. **Unresolved finite-span 3D path:** six 3D snappy attempts are honestly
   inconclusive (latest v6: 123,696 / 178,646 / 250,033 cells, 99.6–99.9%
   prism coverage, body-average y+ 264–277, local max 1815–2050, Cd/Cl
   oscillatory). A 3D symmetry-span prototype was reverted: it is not a
   finite-span wing (no free-tip topology), and 3D level 3 timed out at 1800 s
   around 802/1200 iterations (`rc=124`).

**Deduction:** the blocker is topological, not a missing turbulence model or
wall-layer y+. A finite-span structured hexahedral mesh must be built with an
explicit **wing-tip block cage** and a fixed block graph so that refinement is
geometrically similar and deterministic. Community code (`pyaeromesh`,
`mshGen`) and CFD-Online blocking practice already provide the verified topology
pattern: half-wing, symmetry root, free tip, tip blocks, farfield beyond the
tip. Implement that topology with a pure-Python `blockMeshDict` generator and
strict determinism gates.

## 2. Answer audit (`check answer(s)`)

| Prior claim | Evidence recheck | Verdict / correction |
|---|---|---|
| Structured 2D GCI passed both fields | `hydrofoil-gci-structured-2d.json`; recompute test `test_evidence_file_recomputes_passing_gcis` passes | True; scope is 2D infinite-span at matched Re/AoA, **not finite-span 3D** |
| Six 3D snappy GCI attempts were inconclusive | `hydrofoil-gci-real.json` … `-v6.json` | True; these are 3D snappy attempts only. An incidental 200-iteration coarse run (`gci-f4ac...`, p=11.8 for Cd, Cl oscillatory) is not evidence and must not be cited as a pass |
| Latest v6 body y+ 264–277 under 300 | v6 evidence; coverage 99.89/99.69/99.64 | True for **body average**; local max 1815–2050 remains on the <0.4% unlayered faces |
| Structured 2D y+ is matched to study Re/AoA | evidence: Re 1,404,399, α=4.5°, U=1.4406 m/s at chord 1; body min/max y+ 35.6–175.2 / 23.5–120.0 / 12.4–83.9 | True; **body-patch** y+ is ≤175 (evidence field is `y_plus.body_min/body_max`) |
| 3D symmetry-span prototype timed out | job `gci2d-33d7e2c2-...`: levels 1/2 completed 1200 iter (249/673 s); level 3 rc=124 at 1800 s (~802 iter) | True; patch reverted and **not shipped**; it was not a finite-span tip model |
| Full multiphase/FEA/transition/URANS out of scope | README / plan | True; screened only |

**Answer audit result:** no fabricated convergence claim remains; ambiguities
between the 2D section benchmark and 3D finite-span status were corrected in
PR #51. The handoff below supplies the missing finite-span topology and
determinism contract rather than another blind snappy retry.

### 2.1 Work completed so far

- **3D snappy GCI v1–v6 (`hydrofoil-gci-real*.json`):** six real host runs
  tested 25k/47k/93k, 72k/109k/166k, 33k/58k/97k, 42k/73k/120k, 44k/73k/124k
  and 123k/179k/250k cell triplets; wall functions, six prism layers and
  finer grids improved y+ and coverage but never produced monotonic Cd/Cl.
- **Root-cause evidence (`docs/GCI-VERIFICATION-PLAN.md`):** B58–B70 40-iteration
  probes, TE geometry measurements (0.0010–0.0021 m at 95% chord), explicit
  feature-snap test (checkMesh skewness 4.0177, coverage 95.3%) and pressure vs
  viscous drag split showed the failure is snappy TE/topology noise, not y+.
- **2D structured verification (PR #50, `b120285`):** added
  `backend/gci_structured.py`, `backend/cases/naca0012-2d/`, API
  `mode=structured2d`, UI **Run structured 2D GCI**; real host run passed
  Cd/Cl GCI (`hydrofoil-gci-structured-2d.json`, 955 s) and Chrome screenshot
  `docs/evidence/screenshots/gci-structured-2d-real-ui.png` verified.
- **Honesty/guidance/regression (PR #51, `801a371`):** UI now states structured
  2D completed vs finite-span 3D outstanding, recomputes evidence GCI in
  `test_evidence_file_recomputes_passing_gcis` (74 backend tests), and documents
  that the reverted 3D symmetry-span prototype timed out at level 3 (1800 s,
  rc=124) and is not shipped.
- **This handoff:** adds the deterministic finite-span topology, determinism
  and quality gates, implementation milestones, sources, and computer-use test
  protocol. No new solver claim is made here; all M0–M4 items below remain to
  implement and verify.

## 3. Theory: GCI conditions and why each mesh family behaves as observed

### 3.1 GCI requirements (Celik et al., ASME J. Fluids Eng. 2008; ASME V&V 20)

For scalar quantity φ and representative cell size h (3D: h = [(1/N) Σ ΔV_i]^(1/3);
2D: h = [(1/N) Σ ΔA_i]^(1/2)):

- Use three significantly distinct grids, ideally geometric refinement ratio
  r = h_coarse / h_fine > 1.3; the refinement must be systematic; geometrically
  similar cells are preferable.
- With h1 < h2 < h3, r21 = h2/h1, r32 = h3/h2, ε21 = φ2 − φ1,
  ε32 = φ3 − φ2, the observed order p is solved from
  p = (1/ln r21) | ln |ε32/ε21| + q(p) |,
  q(p) = ln((r21^p − s)/(r32^p − s)), s = sign(ε32/ε21).
- The convergence ratio R = ε21/ε32 must be in (0, 1) for monotonic
  convergence. −1 < R < 0 is oscillatory; R < −1 oscillatory divergence.
- Extrapolation: φ_ext21 = (r21^p φ1 − φ2)/(r21^p − 1).
- Fine-grid index: GCI_fine21 = 1.25 |(φ1 − φ2)/φ1| / (r21^p − 1).
- Asymptotic-range check: GCI_32 / (r21^p GCI_21) ≈ 1 (gate 0.9–1.1 here).
- If scatter/non-monotonicity occurs, Eça & Hoekstra (J. Comput. Phys. 2014)
  replace the 3-grid triplet with a least-squares fit requiring **four or more
  grids**, use observed order p, or report uncertainty via U = 3 ΔM with
  ΔM = max |φi − φj| when monotonicity fails. Do not invent p.

### 3.2 Why the 2D structured result is credible

- Topology is fixed by `blockMesh`: six projected blocks around the NACA 0012
  profile plus one empty extrusion layer; no snapping moves vertices between
  levels. All grids use the same connectivity, axis, boundary IDs and formula;
  cell counts are 4k / 10.24k / 25.2k. Using the code's representative cell
  spacing h=(V/N)^(1/3), the refinement ratios are r21≈1.35 and r32≈1.37 (both
  >1.3).
- All grids pass `checkMesh` (structured near-orthogonal mesh), body-patch y+
  spans 12.4–175.2 (all below the 300 wall target), coefficients converge by
  1200 iterations, and both Cd and Cl are monotonic with p=4.25/3.19 and
  asymptotic ratios 0.981 / 1.004.
- This is a **verification benchmark**, not a finite-wing predictor: it has no
  wing-tip vortex, tip separation, spanwise pressure relief, or tip blockage.

### 3.3 Why the 3D snappy family failed

- Snappy generates a split-hex mesh by iterative cell splitting, surface
  snapping and quality-driven undoing; its minimum-quality guarantees are
  enforced by reducing/removing displacement and layers (official snappy docs).
  The result is not a nested, geometrically similar cell hierarchy, even when
  the background blockMesh counts are scaled.
- The STL has a zero-thickness sharp trailing edge. On the 0.14 m study chord,
  the nominal NACA 0012 thickness at 95% chord is only ≈2.3 mm, comparable to
  or below the local surface cell size (~5 mm). Snappy invents a different
  effective trailing-edge shape per grid; measured TE thickness at 95% chord
  varied 0.0010–0.0021 m across B58–B70. Pressure drag dominated the scatter
  (pressure Cd 0.030–0.045 vs viscous Cd ~0.006–0.007), and B58/B60/B62/B64/B70
  40-iteration probes gave Cd 0.0388/0.0427/0.0513/0.0367/0.0374 and Cl
  0.3594/0.3306/0.3301/0.3476/0.3509 — non-monotonic regardless of y+.
- Snappy layer trials confirmed the failure mode: strict quality controls gave
  0 added layers or skewness failures; relaxed controls reached ~99% coverage
  but 3D Cd/Cl still oscillated. CFD-Online reports the same sharp-TE layer
  failure and recommends blockMesh/structured or Gmsh for sharp-TE airfoils and
  an O/C-grid for wing tips.
- Therefore another snappy parameter search has no falsifiable route to GCI
  order; the next implementation must change mesh topology, not solver knobs.

### 3.4 Why the 3D symmetry-span prototype is not the finite-span fix

The symmetry-span extrusion (front/back symmetry planes, chord 1, span
thickness 0.92, same cell counts) is a 3D mesh and solver path, but:
- it models an **infinite straight wing** (no free tip, no tip vortex);
- 1-layer spanwise cells do not resolve a spanwise GCI direction;
- 3D solve cost tripled per cell (level 3 reached ~802/1200 iterations in
  1800 s, `rc=124`).

It was reverted. Its only valid use would be an intermediate 3D solver check,
not the finite-span deliverable.

## 4. Reference-informed topology for a deterministic finite-span wing

### 4.1 External evidence

- **OpenFOAM docs:** `blockMesh` is the structured hex generator; consistent
  block connectivity and point ordering are mandatory; large block counts are
  bookkeeping-heavy, so generate dictionaries programmatically
  (<https://doc.openfoam.com/2312/tools/pre-processing/mesh/generation/blockMesh/blockmesh/>).
  `snappyHexMesh` explicitly morphs/undoes surface displacement and layers under
  mesh-quality controls
  (<https://www.openfoam.com/documentation/user-guide/4-mesh-generation-and-conversion/4.4-mesh-generation-with-the-snappyhexmesh-utility>).
  `extrudeMesh` merges close points and is a single extrusion, not a tip-capping
  tool (<https://api.openfoam.com/2312/extrudeMesh_8C_source.html>).
- **OpenFOAM official NACA0012 example:** 2D extruded C-grid, plot3dToFoam mesh
  with 2×897×257 points, 1 cell spanwise; independent validation anchor for
  section results (<https://doc.openfoam.com/2312/examples/verification-validation/turbulent/naca0012/>).
- **CFD-Online blocking practice:** finite-wing O/C-grid with a distinct tip
  block; the tip topology can be extended past the wingtip into the far field
  (<https://www.cfd-online.com/Forums/ansys-meshing/64192-icem-3d-wing-tip.html>,
  <https://www.cfd-online.com/Forums/ansys-meshing/98390-structured-hexa-mesh-wing-2.html>).
  OpenFOAM users on sharp-TE layers report snappy failure and recommend
  blockMesh/Gmsh structured grids
  (<https://www.cfd-online.com/Forums/openfoam-meshing/132567-meshing-layers-over-aerofoil.html>,
  <https://www.cfd-online.com/Forums/openfoam-meshing/94307-mesh-airfoil-naca0012.html>).
  Construct2D/O-grid + `plot3dToFoam` is another established route
  (<https://www.cfd-online.com/Forums/openfoam-meshing/179970-structured-mesh-around-airfoil.html>).
- **Community code:**
  - `fruitynoodles/pyaeromesh` `write_blockmesh(...)` generates deterministic
    3D wing `blockMeshDict`s from a Python script: 16 vertices per spanwise
    slice, 8 core blocks A–H around the section, 8 additional wingtip blocks
    Q–X, spanwise layers `grid_s`, root `symmetryPlane` patch, `wall` patch
    including the blade-tip faces, inlet/outlet patches, and sweep/dihedral/
    stack support (<https://github.com/fruitynoodles/pyaeromesh>,
    `aerofoilmesher.py`).
  - `pyfsi/mshGen` generates structured C-grids for (half) lifting surfaces in
    2D and 3D: per-slice `BMLists` vertices/blocks/edges, `blockMeshDict.3D`
    with slices 0–5 and layers 0–4, named `wing`, `wingTip`, `symRoot`,
    `symTip`, `leftInterface`/`rightInterface` merged by `mergePatchPairs`,
    and scripted `slice_locations` / `layer_resolution` / `layer_grading`
    (<https://github.com/pyfsi/mshGen>, `openFoamMesh/system/blockMeshDict.3D`,
    `examples/generate_mesh_MegAWES_WING.py`).
  - `damogranlabs/classy_blocks` is a mature 240-star Python blockMesh builder
    with deterministic point/block/edge/projection helpers
    (<https://github.com/damogranlabs/classy_blocks>).
  - `ajariwala611/naca4-gmsh-mesher` demonstrates `3d-extrude` and
    `3d-nested` spanwise structured Gmsh families
    (<https://github.com/ajariwala611/naca4-gmsh-mesher>); Gmsh transfinite
    volumes are an alternative deterministic route but require `gmshToFoam`
    and a pinned Gmsh binary (<https://gmsh.info/doc/texinfo/gmsh.html>).
  - `tokito-99/afoil_gen` shows deterministic C-grid generation and exports
    (<https://github.com/tokito-99/afoil_gen>); recent finite-wing examples such
    as `Prithvi1352/OpenFOAM-simple-wing-case` and
    `Kunj-jajal/naca0012-wingtip-cfd` use snappy and therefore do **not** meet
    this determinism contract (cite as counter-evidence, not blueprint).
  - **License check before reuse:** `pyaeromesh` and `mshGen` are GPL-3.0;
    `classy_blocks` is MIT. Reimplement the topology in our own code from the
    documented layout rather than copying GPL source into this repository;
    pin/attribute any MIT helper if adopted.

### 4.2 Recommended topology: half-wing, symmetry root, free tip, tip cage

Use a **half-span wing** with a symmetry plane at the root (standard wind-tunnel
half-model / NASA wingtip-vortex setup). It halves cells, removes the root-tip
block, and leaves one free tip with tip blocks and farfield beyond it.

Reference layout (schematic; the concrete point order must match the generated
block list): 16 vertices per spanwise slice, arranged as an 8-block ring around
the section with an outer ring connecting to farfield. `pyaeromesh` numbers the
ring 0–5 around the surface, 6–9/0/5 on the wake side, and 10–15 on the
downstream/farfield side, then adds 8 tip-cage blocks. Exact ordering is not
optional: OpenFOAM's `hex` vertex convention fixes block orientation and right-
handedness.
- 8 core blocks A–H form the C/O section grid; 8 additional tip blocks Q–X
  close the wing tip and connect to farfield beyond the tip.
- Spanwise slices: i = 0 root (y=0), internal slices, tip slice (y=b/2), then
  farfield slices beyond the tip (at least 4–6 chord lengths) so the wing is
  **inside** the domain, not attached to a boundary. The final spanwise station
  is the tip cage (`range(len(chords)-2)` then an `i+3` slice in pyaeromesh);
  name the tip faces `wingTip` (wall) as in mshGen, or include them in `wing`
  as pyaeromesh does. Root is `root`/`symRoot` symmetryPlane; freestream faces
  are `inlet`/`outlet`/farfield.
- Use analytic NACA 0012 section points generated deterministically at each
  slice (no STL snapping), arcs/polylines on section and farfield; fixed point
  ordering; no merged non-conformal interfaces if possible (mshGen's
  `mergePatchPairs` is a fallback, not first choice).

**Why half-wing:** it is physically the standard wall-mounted half-span
configuration used in wingtip-vortex experiments (Chow/Zilliac/Bradshaw; see
`Kunj-jajal/naca0012-wingtip-cfd`), halves unknown count, and gives a true free
tip with `wingTip` wall and farfield cells outside the tip.

**Why not Gmsh first:** Gmsh transfinite volumes can be deterministic, but add a
second external binary/format and `gmshToFoam` conversion. OpenFOAM-native
`blockMesh` keeps the pipeline inside the pinned v2312 container; keep Gmsh as
contingency if blockMesh quality gates fail.

### 4.3 Refinement family and cell sizing

Use a single generator `build_finite_wing_case(spec, level, r)` with:
- fixed block graph and vertex/edge topology at all levels;
- spanwise slice fractions fixed (root, 25%, 50%, 75%, tip, farfield extensions);
- base counts `[n_norm, n_chord, n_LE, n_wake, n_span, n_tip_norm, n_tip_span]`;
- level scaling `count_i = round(base_i * r^level)` with `r = 1.30` (or
  `1.333`) and a consistency rule if rounding breaks a ratio; never change
  grading exponents or block splits between levels;
- fixed geometric scaling: chord 1, half-span = 0.5 * span_m / chord_m (=3.2857
  for the study 0.92/0.14), matching Re via `U2d = U_study * chord_study`;
  angle 4.5° (same sign convention as the 2D model);
- one `blockMesh` layer per span slice (wing span has several layers), grading
  toward wall/LE/TE/tip; expected representative h from `checkMesh` cell
  volume mean, not nominal block size;
- wall-normal spacing target: y+ 30–300 (aim ≤300 all wall faces; 2D achieved
  12–175 with the same grading); first-cell height scaled only by the global
  count factor, never clipped per-level.

Passing cells/non-orthogonality/skewness targets from `checkMesh`: Mesh OK,
max non-orthogonality ≤ 70° (ideally < 60), max skewness < 4 (ideally < 2),
no negative volumes, and the same patch names/face counts scaling monotonically.

## 5. Determinism contract (non-negotiable)

**Tooling**
- Pin OpenFOAM v2312 Docker image digest; pin Python; invoke `blockMesh` from a
  single `OpenFOAM-v2312` profile; no `snappyHexMesh`, no `surfaceFeatureExtract`
  in the GCI generator path.
- Generate all floats with fixed precision (`format(value, '.12g')`/`%.12g`)
  and sorted deterministic lists; no hash-order iteration, no `time`, no
  locale-dependent formatting, no random numbers, no wall-clock timestamps in
  mesh dictionaries.
- One topology generator source; commit generated `blockMeshDict` checksums in
  the evidence manifest.
- `checkMesh` and `blockMesh` run serially on the GCI meshes; if parallel
  solver is needed for cost, use a fixed decomposition (`decomposePar` with a
  fixed method/nProcs) and record that strict byte determinism is checked for
  mesh files while solver convergence is checked to a tolerance. For the
  official GCI benchmark prefer serial `simpleFoam` so reductions are
  deterministic.

**Two-run reproducibility gate (must pass before a solve)**
1. Generate level L twice into two temp directories.
2. `sha256sum` of `constant/polyMesh/points`, `faces`, `owner`, `neighbour`,
   `boundary` and `system/blockMeshDict` must match exactly.
3. `checkMesh` logs must report identical cell/point/face counts and `Mesh OK`.
4. Save `manifest.json` with: git commit, OpenFOAM version/image digest, spec,
   level, r, block counts, patch face counts, `h` (mean cell volume^(1/3)),
   mesh hashes, `checkMesh` summary, solver command, endTime, residuals, force
   history hash, GCI metrics.
5. Test on a deliberately changed input: changing one count must produce a
   different mesh hash (non-vacuous determinism test).

**Solver/force determinism**
- Same initial/boundary conditions, schemes, relaxation, endTime and write
  interval for all levels; ASCII output; fixed linear solvers; no `random`
  source terms.
- Iterative convergence gate: normalized residuals decrease by ≥3 orders
  (ASME/Celik), and last-20-iteration drift in Cd/Cl <0.5% before evaluating GCI.
  Record histories; if not converged, do not compute GCI.
- Force coefficient extraction uses the documented `forceCoeffs` file and the
  same averaging window for every level; use the final converged window, not a
  fresh transient.
- Use monotonic R and asymptotic-ratio gate; if any field fails, do not declare
  pass; add a 4th level and apply Eça–Hoekstra least-squares GCI / ΔM uncertainty.

## 6. Implementation plan (ordered, autonomous milestones)

### M0 — Generator + mesh-only deterministic gate

Files:
- `backend/gci_finite_wing.py` (pure Python, no OpenFOAM import): NACA 0012
  points, half-wing block topology (8 core + 8 tip blocks per slice), vertices,
  arcs/polylines, blocks, patches, `write_block_mesh_dict(level, r)`.
- `backend/test_gci_finite_wing.py`: geometry/ordering/hash/schema tests.
- `backend/cases/naca0012-half-wing/README.md` + fixtures (no STL needed).
- CLI: `python -m backend.gci_finite_wing --spec ... --level N --out DIR`.

Acceptance:
- `blockMesh` + `checkMesh -allGeometry -allTopology` PASS for coarse/medium/fine.
- Two-run mesh byte hashes identical; changed-count hash differs.
- Patch inventory: `wing`, `wingTip`, `root`, `inlet`, `outlet`; no empty
  direction; wing is fully inside domain with cells beyond tip.
- Report cell counts and h ratios; h2/h1 and h3/h2 within 1–2% of r (≥1.3).

### M1 — Mesh family + scale calibration (no solve yet)

- Choose base counts for target cell counts roughly 25k–100k coarse, each level
  ~r³≈2.2× cells; half-wing with chord 1 / half-span 3.2857 must resolve AR and
  tip.
- `scripts/gci-finite-wing-mesh.sh` runs all levels, emits `manifest.json` and
  ASCII hashes. Acceptance: all levels `Mesh OK`, y+ wall spacing target
  estimated from boundary-layer scaling or one cheap first-cell solve; no
  solver claim yet.

### M2 — Single-level flow sanity (half-wing)

- Convert generated mesh to incompressible case using the same field/solver
  settings as the 2D structured benchmark (`kOmegaSST`, `simpleFoam`, water
  `nu`, chord-scaled velocity for Re, alpha 4.5°, `Aref = chord * half-span`,
  lift/drag axes as 2D).
- Run 1200 iterations serial; require residuals and force histories converge;
  y+ all faces ≤300; inspect pressure/velocity fields for asymmetry/tip
  artifacts; verify `wingTip` and `root` patches are active and no detached
  fragments.

### M3 — Three-grid GCI (+ 4th grid fallback)

- Run levels 1–3 serial at fixed 1200 iterations (or convergence-gated).
- Compute Cd/Cl GCI with the code already in `hydrofoil_study.compute_gci`;
  require both monotonic, `0.5 ≤ p ≤ 8`, asymptotic ratio 0.9–1.1 and fine GCI
  reported with units. If oscillatory or non-monotonic, run a fourth level and
  switch to least-squares GCI / ΔM uncertainty (Eça–Hoekstra); label as
  verification uncertainty, not a fabricated order.
- Save `docs/evidence/hydrofoil-gci-finite-wing.json` with manifest/hashes and
  a raw log directory; no UI/synthetic mode is added until a real host pass is
  recorded.

### M4 — Product integration and exhaustive computer-use verification

- Add API `POST /api/hydrofoil/gci` `mode: "structuredX3d"` (name it only after
  M3 passes; keep `structured2d` unchanged); host-only real result; light
  backend returns clearly labelled synthetic response shape (never claim pass).
- Update GCI panel: mode selector, finite-span span/chord, `wingTip`/`root`
  metadata, attribution of verification vs finite-span, and next-step text.
- Chrome/Playwright evidence:
  - `tests/e2e/foil-ux-audit.spec.ts` + dedicated `foil-gci-3d.spec.ts`:
    click host mode on local server; screenshot the completed 3D GCI panel,
    y+ avg/max, order/GCI cards; assert no console errors; capture MP4
    `public/media/foil-cfd-gci-finite-wing.mp4` via `scripts/record-*.sh`
    using real Chrome and the real saved API payload.
  - Test light/CI branch for synthetic shape and a11y, not as evidence of
    convergence.
- Update README, `docs/UX-AUDIT-TEST-CASE.md`, `docs/GCI-VERIFICATION-PLAN.md`,
  harness handoff; commit, PR, CI, deploy; verify live asset strings.
- Re-run the full gates after each milestone: `npm run typecheck`, `lint`,
  `build`, `node scripts/check-bundle-budget.mjs`, Python unittest, source
  guard, evidence regression test.

## 7. Failure gates and kill criteria (falsifiable)

- Do not claim GCI if any of: mesh hashes not reproducible; `checkMesh` not OK;
  h ratios <1.3 or non-constant (unless documented LS-GCI with ≥4 grids);
  residuals not ≥3 orders/force drift >0.5%; Cd or Cl non-monotonic with 3
  grids and no 4-grid uncertainty; y+ >300 on any wall face; root/tip patch
  missing; wing attached to farfield boundary instead of enclosed with tip cage.
- If p is far outside formal order (e.g., >8), treat as outside asymptotic
  range and refine; do not relax the gate or edit evidence after the fact.
- If 3D solve exceeds timeout, do not lower iteration count arbitrarily; use
  fixed decomposition/parallel with repeatability check, or use Eça–Hoekstra
  four-grid LS on converged histories, or reduce cell counts only through a
  uniform r-preserving family and record the decision.
- Treat 2D structured result as an accepted numerical benchmark for section
  discretisation only; never label it finite-span 3D validation.

## 8. Both senses of “outstanding”

**Residual technical debt (must resolve):**
1. finite-span 3D structured topology + deterministic mesh hashes (M0–M1);
2. 3D half-wing solve convergence + y+ + GCI gate (M2–M3);
3. host-only UI/API integration + Chrome evidence (M4);
4. full multiphase/free-surface/FEA/transition/URANS physics remains out of
   scope as screening only.

**Quality bar (must remain excellent):**
- No synthetic preview presented as evidence; no fabricated order/GCI; no
  unverified mode shipped; every claim linked to `docs/evidence/*.json` and a
  reproducible command/hash; keep the 2D passing benchmark as a regression
  test (`test_evidence_file_recomputes_passing_gcis`); keep UI warnings and
  next-step prompts accurate; verify every UI change in real Chrome with
  screenshots/MP4 and zero non-benign console errors.

## 9. Reproducible commands (templates to implement in M0–M4)

```bash
# Mesh generation (once backend/gci_finite_wing.py exists)
python3 -m backend.gci_finite_wing --spec docs/evidence/study-spec.json \
  --level 2 --r 1.3 --out /tmp/gci-wing/L2
blockMesh -case /tmp/gci-wing/L2 > /tmp/gci-wing/L2/log.blockMesh
checkMesh -case /tmp/gci-wing/L2 -allGeometry -allTopology > /tmp/gci-wing/L2/log.checkMesh
sha256sum /tmp/gci-wing/L2/constant/polyMesh/{points,faces,owner,neighbour,boundary} \
  /tmp/gci-wing/L2/system/blockMeshDict

# Solve (after case fields are generated)
simpleFoam -case /tmp/gci-wing/L2 > /tmp/gci-wing/L2/log.simpleFoam
simpleFoam -case /tmp/gci-wing/L2 -postProcess -latestTime -func yPlus

# Existing regression/evidence gates
npm run typecheck && npm run lint && npm run build && node scripts/check-bundle-budget.mjs
python3 -m unittest discover -s backend -p 'test_*.py'
bash scripts/audit-source.sh .
```

## 10. Evidence and references

Local evidence:
- `docs/evidence/hydrofoil-gci-structured-2d.json` — completed 2D structured GCI.
- `docs/evidence/hydrofoil-gci-real.json` … `-v6.json` — inconclusive 3D snappy
  attempts and root-cause traces.
- `docs/evidence/screenshots/gci-structured-2d-real-ui.png` — Chrome UI check.
- `docs/GCI-VERIFICATION-PLAN.md` — prior probes and reverted 3D symmetry-span
  experiment.

External references (accessed 2026-12-26):
- OpenFOAM blockMesh docs: https://doc.openfoam.com/2312/tools/pre-processing/mesh/generation/blockMesh/blockmesh/
- OpenFOAM snappyHexMesh user guide: https://www.openfoam.com/documentation/user-guide/4-mesh-generation-and-conversion/4.4-mesh-generation-with-the-snappyhexmesh-utility
- OpenFOAM extrudeMesh source: https://api.openfoam.com/2312/extrudeMesh_8C_source.html
- OpenFOAM NACA0012 2D verification example: https://doc.openfoam.com/2312/examples/verification-validation/turbulent/naca0012/
- pyfsi/mshGen: https://github.com/pyfsi/mshGen (openFoamMesh/system/blockMeshDict.3D; examples/generate_mesh_MegAWES_WING.py)
- fruitynoodles/pyaeromesh: https://github.com/fruitynoodles/pyaeromesh (aerofoilmesher.py: write_blockmesh, wingtip blocks)
- damogranlabs/classy_blocks: https://github.com/damogranlabs/classy_blocks
- ajariwala611/naca4-gmsh-mesher: https://github.com/ajariwala611/naca4-gmsh-mesher
- tokito-99/afoil_gen: https://github.com/tokito-99/afoil_gen
- CFD-Online wing-tip topology: https://www.cfd-online.com/Forums/ansys-meshing/64192-icem-3d-wing-tip.html
- CFD-Online structured hexa wing: https://www.cfd-online.com/Forums/ansys-meshing/98390-structured-hexa-mesh-wing-2.html
- CFD-Online sharp-TE snappy layers: https://www.cfd-online.com/Forums/openfoam-meshing/132567-meshing-layers-over-aerofoil.html
- CFD-Online NACA0012 blockMesh/Gmsh: https://www.cfd-online.com/Forums/openfoam-meshing/94307-mesh-airfoil-naca0012.html
- CFD-Online Construct2D O-grid: https://www.cfd-online.com/Forums/openfoam-meshing/179970-structured-mesh-around-airfoil.html
- CFD-Online Gmsh wing: https://www.cfd-online.com/Forums/openfoam-meshing/112330-wing-mesh-gmsh.html
- Gmsh manual (transfinite volumes): https://gmsh.info/doc/texinfo/gmsh.html
- Celik, Ghia, Roache, Freitas, Coleman, Raad (2008), Procedure for Estimation and Reporting of Uncertainty Due to Discretization in CFD Applications, ASME J. Fluids Eng. 130(7), doi:10.1115/1.2960953
- Eça & Hoekstra (2014), A procedure for the estimation of the numerical uncertainty of CFD calculations based on grid refinement studies, J. Comput. Phys. 262, doi:10.1016/j.jcp.2014.01.006
- Roache (1994), Perspective: A Method for Uniform Reporting of Grid Refinement Studies, ASME J. Fluids Eng. doi:10.1115/1.2910291
- ASME V&V 20-2009: https://www.asme.org/getmedia/692ee706-d396-49fd-b62c-d8e3de655a27/21356.pdf
