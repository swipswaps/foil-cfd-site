# FOIL.CFD — browser CFD/3D workbench + local OpenFOAM backend

Live: https://swipswaps.github.io/foil-cfd-site/ — a React + Vite site (three.js +
VTK.js + an inline SVG Cp chart) that renders a 3D body, a Cp distribution and a
hydro workbench in the browser, and can optionally talk to a **local** FastAPI +
OpenFOAM backend for real solves. It runs as a static site with no backend, and
upgrades itself to a live solver when one is reachable. The viewer accepts
uploaded meshes, so the same screening surface is intended for foils, hydrofoils,
buildings, solar arrays, tents, and vegetation, not only aerofoils.

## How we got here

The site was a static GitHub Pages demo (bundled sample dataset, charts only). The
work to make it a real solver-backed tool, in the order it happened:

1. **Local Network Access (LNA).** A public HTTPS page may not silently fetch a
   loopback backend. Added `targetAddressSpace` on backend fetches, an explicit
   **Connect local backend** action, and a consent timeout, so a public page can
   (with permission) reach `127.0.0.1:8002`.
2. **Backend route order + analysis fallback.** Registered
   `/api/jobs/default/surface.vtp` before `/api/jobs/{job_id}`, and made
   `/analysis` never 500.
3. **Solver enablement.** The OpenFOAM image came up but the solver path was
   broken; four independent root causes were found from the job logs and fixed:
   - the image was missing `job_retention.py` (import crash) and used a pip flag
     apt's pip rejects -> `COPY job_retention.py` and `python3 -m pip`;
   - the base image's `ENTRYPOINT ["/openfoam/run"]` died **before uvicorn**
     (`/openfoam/run: 2: /usr/bin/python3: Syntax error ...`) -> `ENTRYPOINT []`
     and `CMD ["/bin/bash","-c","if [ -f /openfoam/profile.rc ]; then .
     /openfoam/profile.rc ''; fi; exec /usr/bin/python3 -m uvicorn ..."]`
     (clearing the wrapper; `--app-dir` alone could never help);
   - the bundled `system/blockMeshDict` was v1012 syntax -> `convertToMeters` ->
     `scale`, and removed the stray `;` after the `blocks` `hex ... grading`
     entry (list entries are newline-separated);
   - `system/fvSchemes/divSchemes` lacked the kEpsilon stress term
     `div((nuEff*dev2(T(grad(U))))) Gauss linear;`.
   Result: `/api/health` reports `solver_available=true` and `/api/solve` runs a
   real `simpleFoam` solve (job -> completed -> analysis `source=openfoam` -> VTP).
4. **Stale-chunk self-heal.** Hashed lazy chunks change every deploy while
   GitHub Pages serves `index.html` with `cache-control: max-age=600`, so a
   client holding an old `index`/`main` could lazy-import a chunk a newer deploy
   removed ("Failed to fetch dynamically imported module"). Added an inline
   `vite:preloadError` + `unhandledrejection` handler that reloads once,
   cache-busted (`?v=<ts>`), loop-guarded by `sessionStorage`.
5. **E2E coverage.** Static, offline, advanced (online) and a per-component suite,
   wired into CI (advanced step runs online with a backend; static step runs
   offline without one).

## Where we are now

- **Static mode (default).** Works with no backend: an explicit "Static demo ·
  sample wing" pill, the bundled demo dataset drives the charts, the 3D lab
  renders, and a **Connect local backend** action is offered. The operator
  command to self-host lives in a collapsed "Self-host the solver" disclosure,
  not in the primary status.
- **Online mode.** With a local backend the pill becomes "Live solver ready" (or
  "Live solver connected · preview mode" when the CFD solver is absent) and the
  lab header shows "Solver ready". The sidebar exposes the solve control with an
  honest note ("Bundled 2D channel case · simpleFoam · about 30 seconds"), a
  three-step progress indicator, elapsed seconds, a copyable job ID, a
  "Stop watching" action that leaves the host job alone, and retry. A job goes to
  `/api/solve`, is polled with bounded retries, and its analysis plus
  `surface.vtp` are shown. The Field menu is discovered from the dataset (so a
  solved case offers `k`, `epsilon`, and `nut`, and drops `T` when it is absent),
  and a completed job drives the Cp chart and `Cn` from the solved surface
  pressure instead of the synthetic preview curve. The lab view (field, NACA
  code, speed, flow toggle, rotations, and job id) is mirrored into the URL, and
  **Copy link** reproduces it in another tab.
- **Bundled case is a 2D channel placeholder** (`backend/cases/naca0012/`), named
  for API compatibility but not a NACA airfoil mesh. It exists so the image can
  run a real, fast `simpleFoam` solve end to end.
- **CI.** `build` (npm ci, audit, lint, typecheck, build, JS budget check) -> `e2e`
  (starts the docker backend, runs advanced online + static offline + component
  specs) -> `deploy` (GitHub Pages, main only). The JS budget
  (`scripts/check-bundle-budget.mjs`, limits in `scripts/bundle-budget.json`)
  fails the build if the largest chunk, the lab's initial JavaScript, or total
  JavaScript grows past the recorded transfer budget.
- **Known limits.** Branch protection requires two status checks, so a direct
  push to `main` is rejected with `GH006`; land changes through a pull request.
  The backend runs on the host and is not deployed by Pages; the live site is
  the static build.

## What it can screen, and the standards boundary

The viewer and the solver are not limited to aerofoils. The static viewer accepts
uploaded meshes (STL/OBJ/GLTF/GLB/PLY/FBX/DAE/3MF/WRL), and the lab now includes
a **Screening forces** card so a planning team can get a first lift/drag estimate
for a foil, hydrofoil, building or facade, solar array, tent/awning, or tree
canopy. The card computes dynamic pressure and force from the NASA form:

- Lift: "The lift equation states that lift L is equal to the lift coefficient Cl
  times the density rho (ρ) times half of the velocity V squared times the wing
  area A." [NASA Glenn, Lift Equation](https://www1.grc.nasa.gov/beginners-guide-to-aeronautics/lift-equation/)
- Drag: "The drag equation states that drag D is equal to the drag coefficient Cd
  times the density rho (ρ) times half of the velocity V squared times the
  reference area A." [NASA Glenn, Drag Equation](https://www1.grc.nasa.gov/beginners-guide-to-aeronautics/drag-equation/)
- Reference area is not universal: "In practice, drag coefficients are reported
  based on a wide variety of object areas." (same NASA drag page)

The card is a **screening estimate**, not a design deliverable. For buildings and
rooftop solar, ASCE/SEI 7-22 (ISBN 978-0-7844-1578-8) is the US design-load
standard: "ASCE 7 is the nationally adopted loading standard for general
structural design. This standard prescribes design loads for all hazards
including dead, live, soil, flood, tsunami, snow, rain, atmospheric ice, seismic,
wind, and fire, as well as how to evaluate load combinations."
([ASCE 7-22](https://www.asce.org/publications-and-news/codes-and-standards/asce-sei-7-22)).
Building and solar results therefore carry a "code review required" badge and
must be reviewed by a licensed engineer.

Vegetation is empirical and species-specific, not a building-code case. Cullen
(2002), "Trees and Wind: Wind Scales and Speeds", *Arboriculture & Urban
Forestry* 28(5), states: "Wind load is a function of wind speed."
([DOI 10.48044/jauf.2002.036](https://doi.org/10.48044/jauf.2002.036)). Use a
measured crown sail area and porosity; do not read the tree result as code
compliance. The aerofoil geometry and section-data assumptions behind the current
Cp chart come from Abbott & von Doenhoff, *Theory of Wing Sections* (Dover,
1959), ISBN 978-0-486-60586-9.

### Flat roofs, walls, and Japanese curved roofs

The **Surface pressure** card exists because the sign of the pressure is the
planning decision. A flat roof is usually dominated by suction/uplift near its
edges and corners; a windward wall carries positive/inward pressure, while a
leeward wall carries suction/outward pressure. A steep or curved Japanese
windward roof surface can turn that suction into inward pressure. The primary
source is Yoshio Taniguchi, “Wind Pressures on Sloped Roofs”, *Transactions of
the Institute of Japanese Architects* 26 (1942): 73–79,
[DOI 10.3130/aijsaxxxx.26.0_73](https://doi.org/10.3130/aijsaxxxx.26.0_73).
Verbatim, old orthography retained:

> 「陸屋根に於ては −0.7 の負壓、10°勾配の風上側屋根面に於ては、−0.4 の
> 負壓、30°勾配に於ては −0.1 の小さなる負壓となり、45°に於ては +0.2 の
> 正壓となり、60°となれば +0.4 の正壓となってゐる」

Translation: “For a flat roof [the coefficient] is −0.7 negative pressure; for a
10° windward roof surface, −0.4; for 30°, a small negative pressure of −0.1; at
45° it becomes +0.2 positive pressure; at 60° it becomes +0.4 positive
pressure.”

Do not turn that into “curves are always better.” Ishizaki and Yoshikawa
(1972), “A Wind Tunnel Model Experiment of Wind Loading on Curved Roofs”,
*Bulletin of the Disaster Prevention Research Institute, Kyoto University*
21(4): 247–263, found:

> “The maximum suction coefficients are —1.48 for Model-B type and —1.53 for
> Model-C type, which are smaller than —1.83 for Model-A type. The mean
> coefficients over the whole roof are rather larger for the curved roofs than
> for the flat roofs.”

([Kyoto University repository](https://repository.kulib.kyoto-u.ac.jp/bitstreams/27f6e894-7fef-401c-aa28-2e9204797edd/download)).
Curvature alone is not a guarantee; slope, sag, wall height, edge zones, and
wind angle matter. The card therefore shows the sign, the source, and a caveat,
and it remains a screening estimate: use ASCE/SEI 7-22 (ISBN
978-0-7844-1578-8) and a wind-tunnel or validated CFD study for design.

## Exactly how to use

### A. Just view the site (static, no backend)
Open <https://swipswaps.github.io/foil-cfd-site/>. If you loaded it during a
deploy and see "App failed to load", hard reload once (Ctrl+Shift+R); after the
self-heal fix this is handled automatically.

### B. Run the local backend (with the real solver)
```bash
docker compose -f docker-compose.openfoam.yml up -d --build backend
curl -sS http://127.0.0.1:8002/api/health
# -> {"status":"online","solver_available":true,...}
```
Then reload the site and click **Connect local backend** (grant the local-network
prompt). Light backend without the solver: `docker compose up -d --build backend`
(health online, `solver_available:false`).

### C. Frontend dev
```bash
npm ci
npm run dev                       # http://localhost:5173/
# production preview:
VITE_BACKEND_URL=http://127.0.0.1:8002 npm run build
npx vite preview --port 4173 --strictPort --host 127.0.0.1
```

### D. Tests (Playwright)

Offline / static + components (no backend needed):
```bash
npm ci && npm run build
npx vite preview --port 4175 --strictPort --host 127.0.0.1 &
PLAYWRIGHT_BASE_URL=http://127.0.0.1:4175/foil-cfd-site \
  npx playwright test tests/e2e/foil-static.spec.ts tests/e2e/foil-ux.spec.ts \
    tests/e2e/foil-offline.spec.ts tests/e2e/foil-components.spec.ts
```

Online (needs a running backend + a build that points at it):
```bash
docker compose -f docker-compose.openfoam.yml up -d --build backend
VITE_BACKEND_URL=http://127.0.0.1:8002 npm run build
npx vite preview --port 4173 --strictPort --host 127.0.0.1 &
PLAYWRIGHT_BASE_URL=http://127.0.0.1:4173/foil-cfd-site FOIL_API=http://127.0.0.1:8002 \
  npx playwright test tests/e2e/foil-advanced.spec.ts tests/e2e/foil-components.spec.ts
```
The online specs **skip** (not fail) when the page reports "Backend offline".

### E. Deploy
Push to `main`; CI builds, runs e2e, and deploys Pages.

## Troubleshooting (the exact failures we hit)

| Symptom | Cause | Fix |
|---|---|---|
| `/openfoam/run: 2: /usr/bin/python3: Syntax error ...` | base image ENTRYPOINT wrapper | `ENTRYPOINT []` + `bash -c` sourcing `/openfoam/profile.rc` |
| `Wrong token type - expected word ... ';'` at `blockMeshDict/blocks` | v1012 list syntax | `scale 1;`, remove `;` after the `hex ... grading` entry |
| `Entry 'div((nuEff*dev2(T(grad(U)))))' not found` | missing kEpsilon term | add `div((nuEff*dev2(T(grad(U))))) Gauss linear;` |
| `App failed to load: Failed to fetch dynamically imported module` | stale cached `index`/`main` | self-heals (reload once); otherwise hard reload |
| solve fails | case/solver output | read `backend/jobs/<job-id>/log.blockMesh` and `log.simpleFoam` |

## Repo layout
- `src/sections/` — Hero, CfdLab, HydroLab, ProjectShowcase, ReadmeSection
- `src/components/` — NavBar, Sidebar, BackendBadge, CpDistributionChart, CfdVtkViewer, ...
- `src/hooks/useBackendProbe.ts` — online/offline detection (reads `VITE_BACKEND_URL`)
- `src/lib/backendFetch.ts` — LNA `targetAddressSpace` helper
- `backend/` — FastAPI app, `cfd_analysis.py`, `job_retention.py`, `cases/naca0012/`
- `docker-compose.openfoam.yml` — solver image (OpenFOAM 2312 + uvicorn)
- `tests/e2e/` — static, offline, advanced (online), components
