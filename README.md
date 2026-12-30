# FOIL.CFD — browser CFD screening app + local OpenFOAM backend

Live: https://swipswaps.github.io/foil-cfd-site/ — foil.cfd is a browser-first
computational fluid dynamics (CFD) screening app with a 3D surface, pressure and
force estimates, and an optional local OpenFOAM solve; the app and its `/api`
share one secure origin, so there are no Cross-Origin Resource Sharing (CORS) or
mixed-content problems and solver data stays private. The viewer accepts uploaded
meshes, so the same screening surface is intended for foils, hydrofoils,
buildings, solar arrays, tents, and vegetation, not only aerofoils.

## Start here: upload any closed 3D model and run CFD

### One command starts the whole local stack

```bash
bash scripts/start-local.sh --open
```

`start-local.sh` checks `/api/health`, starts the rebuilt OpenFOAM backend via
Docker only if it is down, builds the same-origin app, serves
`http://127.0.0.1:4174/foil-cfd-site/`, opens the browser with `--open`, and
streams `EVENT` / `ERROR` / `SYSTEM` / `APP` JSON lines while writing the same
records to `logs/local-stack-<utc>-<pid>.jsonl`. Press Ctrl-C to stop the local
server. For headless use omit `--open` and open the printed URL; run
`bash scripts/start-local.sh --check` to verify startup and exit without
staying attached, or pass `--port N` / `--no-build` / `--no-start-backend`.

### Three browser actions

1. Open **Solver & report** -> **Arbitrary STL/OBJ 3D GCI (snappyHexMesh)**.
2. Choose **Geometry units** and upload a closed `.stl` or `.obj`; wait for
   validation. The 3DBenchy fixture (`backend/fixtures/3dbenchy.stl`, units
   `mm`) must report:
   `Watertight · 225106 triangles · 1 component · orientation positive · units mm · sha256 3cde89693c5a1273...`.
3. Accept the defaults (blank reference values are derived and tagged
   `derived_from_bounds`) or set your own inputs, then press
   **Run STL/OBJ 3D GCI**. The recorded 3DBenchy screening config is:
   reference length `0.02`, turbulence `laminar (low-Re)`, speed `0.01`,
   angle of attack `4`, water `18 °C / 35 PSU`, iterations `20`, body
   refinement level `2`, wall layers off, sharp features off.

**Done means** all three levels finish and the result table, provenance,
SHA-256, y+/Cd/Cl and gate list are visible. The 20-iteration 3DBenchy case
finishes as **`GCI INCONCLUSIVE`** (short drift/residual gates; an honest
screening result, not a convergence pass). The named **`GCI COMPLETE`**
benchmark is the separate `gci-ellipsoid.stl` run below.

### Where every message appears

- **Launcher:** `EVENT` lifecycle, `ERROR` failures with remediation, `SYSTEM`
  host/PID/health snapshots plus a 2 s heartbeat, and `APP` build/Docker/server
  log lines; all lines are mirrored to `logs/local-stack-<utc>-<pid>.jsonl`.
- **Browser job:** the Hydro panel shows level/tool progress and the final
  result table; `bash scripts/watch-job.sh <job-id>` adds status, progress,
  system, event and application log lines from `backend/jobs/<job-id>/`
  (`--once` for a snapshot).
- **Evidence run:** `bash scripts/record-benchy-e2e.sh` starts the same-origin
  preview automatically if it is not already serving, builds same-origin if
  needed, prints backend health, preview readiness, Playwright/Chrome output and
  ffmpeg completion, then writes screenshots + MP4; a failed run keeps existing
  evidence untouched.
- **Finite-wing GCI:** `bash scripts/watch-finite-wing-gci.sh` prints verbatim
  `EVENT` / `ERROR` / `SYSTEM` / `APP` records;
  `bash scripts/verify-finite-wing-gci.sh` validates hashes/counts and exports
  derived summaries without overwriting `evaluation.json`.

#### Launcher message dictionary (`scripts/start-local.sh` / `scripts/local_stack.py`)

Each line is `<LABEL> <JSON>` and is mirrored to
`logs/local-stack-<utc>-<pid>.jsonl`:

| Label | Meaning | Exact messages / codes |
|---|---|---|
| `EVENT` | Lifecycle transitions and next steps | `start`, `signal`, `backend_ready`, `backend_unreachable`, `backend_start`, `backend_wait`, `build_start`, `build_done`, `build_skipped`, `server_start`, `server_ready`, `server_wait`, `stack_ready`, `check_pass`, `already_running`, `browser_open`, `server_stop`, `server_stopped`, `stop`, `subprocess_start`, `subprocess_end` |
| `ERROR` | Failures with remediation where available; fatal errors set a non-zero exit code | `solver_unavailable`, `backend_unreachable`, `backend_auto_start_unavailable`, `docker_missing`, `backend_start_failed`, `backend_timeout`, `build_missing`, `npm_missing`, `build_failed`, `build_output_missing`, `port_in_use`, `dist_missing`, `server_exited_during_start`, `server_timeout`, `server_exited`, `server_kill`, `unexpected_exception`; non-fatal: `browser_open_failed` |
| `SYSTEM` | Host/process snapshots and periodic heartbeat (default 2 s foreground) | `host_snapshot`, `heartbeat` |
| `APP` | Verbatim subprocess output from `npm run build`, `serve_local.py`, and Docker/backend status lines | `subprocess output` with `source`, `line` |

Latest computer-use proof (2026-12-29, rebuilt backend 8002): Playwright/Chrome
drove upload -> validation -> 3-level solve -> result in **27.6 min** (job
`20a4ac9b-e12c-438c-baad-a8283e62dc71`); 6 screenshots are in
`docs/evidence/screenshots/benchy-e2e-*.png` and the 770.0 s H.264 walkthrough
is `public/media/foil-cfd-3dbenchy-e2e.mp4`. The published MP4 is H.264
Baseline, 1280x800, 5 fps, 3850 frames, 1,330,399 bytes; it passed a full
`ffmpeg -v error -i ... -f null -` decode (`rc=0`) and Chrome `loadeddata`
playback (the earlier `mpeg4` encode failed with
`DEMUXER_ERROR_NO_SUPPORTED_STREAMS`). The structured run details are in
`docs/evidence/benchy-e2e-rerun-2026-12-29.json`.

## Demo

Seven recorded walkthroughs (Playwright, 1280×800 or 1280×720). Click a still to play the clip:

[![CI UX audit walkthrough](public/media/foil-cfd-ux-audit.png)](public/media/foil-cfd-ux-audit.mp4)
[![Hydrofoil study walkthrough](public/media/foil-cfd-study-walkthrough.png)](public/media/foil-cfd-study-walkthrough.mp4)
[![Live solve walkthrough](public/media/foil-cfd-demo-live-solve.png)](public/media/foil-cfd-demo-live-solve.mp4)
[![Guide tour](public/media/foil-cfd-demo-guide.png)](public/media/foil-cfd-demo-guide.mp4)
[![3DBenchy solved flow field (level 3)](public/media/foil-cfd-3dbenchy-flow.png)](public/media/foil-cfd-3dbenchy-flow.mp4)
[![In-browser 3DBenchy flow lab](public/media/foil-cfd-3dbenchy-flow-viewer.png)](public/media/foil-cfd-3dbenchy-flow-viewer.mp4)
[![3DBenchy end-to-end arbitrary STL GCI walkthrough](public/media/foil-cfd-3dbenchy-e2e.png)](public/media/foil-cfd-3dbenchy-e2e.mp4)

- **CI UX audit (294 s)** — the exact `UX-AUDIT-001` test: intent guide, mission, geometry deltas, envelope, report/manifest downloads, GCI preview, trade-study comparison and exports, physics boundary screens, axe accessibility, parametric lab handoff, and phone sidebar.
- **Hydrofoil study (70 s)** — clarify intent with the multiple-choice guide, configure an e-foil mission, review geometry deltas, export an operating envelope and screening report, then hand off to the 3D Lab.
- **Live solve (95 s)** — same-origin server, open the 3D Lab, pick the bundled
  case, run simpleFoam, then read the probe, the solved Cp chart, and the
  screening card.
- **Guide tour (14 s)** — the in-app "How to use every tool" guide and its filter.
- **3DBenchy arbitrary STL end-to-end (2026-12-29 host OpenFOAM computer-use test, 27.6 min, 770 s / 1.3 MB H.264 MP4)** —
  browser upload of the public-domain 3DBenchy model, geometry validation,
  low-Re laminar screening configuration, asynchronous 3-level snappyHexMesh +
  simpleFoam run, progress polling, and result/GCI/provenance table. The replay
  ran against the rebuilt backend on 8002 (job `20a4ac9b-e12c-438c-baad-a8283e62dc71`)
  and refreshed the screenshots and MP4 below. Full step-by-step commands are below.
- **3DBenchy solved flow field (10 s H.264 MP4)** — PyVista render under Xvfb of
  the actual level-3 solution: mid-plane `y=0` slice coloured by `|U|` around the
  solved 3DBenchy body, plus a pressure render. It is generated from
  `GET /api/jobs/{job_id}/flow.vtp` by `bash scripts/render-flow-evidence.sh`.
- **In-browser 3DBenchy flow lab (72 s H.264 MP4)** — real Chrome walkthrough that
  opens `/?job=20a4ac9b-e12c-438c-baad-a8283e62dc71#cfd`, switches from the solved
  surface to **Flow field slice**, toggles velocity vectors, rotates, zooms,
  probes `p/|U|/y+`, and switches the colour field to pressure. Recorded by
  `bash scripts/record-flow-viewer.sh`.

Recorded with `bash scripts/record-ux-audit.sh`, `bash scripts/record-study-demo.sh`, `bash scripts/record-demo.sh`, `bash scripts/record-benchy-e2e.sh`, `bash scripts/render-flow-evidence.sh`, and `bash scripts/record-flow-viewer.sh` against
`http://127.0.0.1:4174/foil-cfd-site/` (the Benchy scripts use
`http://127.0.0.1:4173/foil-cfd-site/` and `http://127.0.0.1:4175/foil-cfd-site/` by default); the clips live in `public/media/` and are
also linked from the in-app Guide and the in-page `Demos & 3D files` video players.

## 3DBenchy end-to-end arbitrary STL walkthrough (computer use)

Full MP4: [`public/media/foil-cfd-3dbenchy-e2e.mp4`](public/media/foil-cfd-3dbenchy-e2e.mp4)
(1280×800 H.264 Baseline, 5 fps, 770.0 s, 3850 frames, 1,330,399 bytes;
recorded 2026-12-29 from the 27.6 min host OpenFOAM
computer-use test against rebuilt backend 8002, job
`20a4ac9b-e12c-438c-baad-a8283e62dc71`). It was captured by the
Playwright/Chrome spec
[`tests/e2e/foil-benchy-walkthrough.spec.ts`](tests/e2e/foil-benchy-walkthrough.spec.ts)
with real Chrome, video recording on, axe-core accessibility checks (zero
serious/critical violations), and zero non-benign console errors. The original
WebM recording is retained under the Playwright output directory during a run;
the published MP4 is a complete VLC-compatible encode verified with `ffprobe`
and a full `ffmpeg` decode (`rc=0`). The 2026-12-27 recording
(695 s / 25,535,251 bytes) was replaced by this 2026-12-29 replay.

### Solved flow-field visualisation (3DBenchy level 3)

The 27.6 min walkthrough above is a **process recording** (upload → validation →
3-level mesh/solve → GCI table); it does not show the velocity field. The two
clips below are the actual **level-3 OpenFOAM `simpleFoam` fields** from job
`20a4ac9b-e12c-438c-baad-a8283e62dc71`, exported by the local backend:

- `GET /api/jobs/20a4ac9b-e12c-438c-baad-a8283e62dc71/surface.vtp` → 3DBenchy
  body patch, 3,899 points / 3,614 polys, fields `U, p, yPlus`.
- `GET /api/jobs/20a4ac9b-e12c-438c-baad-a8283e62dc71/flow.vtp` → clipped
  mid-plane `y=0` flow slice, 2,540 points / 3,857 polys, fields `U, p, yPlus`
  (mesh behind it: 92,194 points / 82,779 cells at time 20.0 s).
- Measured ranges on the slice: `|U|` 0–0.0114879 m/s, `p`
  −5.0067×10⁻⁵ … 5.0037×10⁻⁵ Pa; the wake and recirculation are visible
  downstream of the boat in the rendered slice.

**Rendered flow field MP4** — level-3 mid-plane slice, rotating view, colour =
`|U|` (0–0.0115 m/s); scalar bar and title are baked into the render:

<video controls muted playsinline preload="metadata" poster="public/media/foil-cfd-3dbenchy-flow.png" src="public/media/foil-cfd-3dbenchy-flow.mp4" title="3DBenchy solved flow field (level 3)"></video>

**In-browser 3D Lab MP4** — real Chrome: solved surface → Flow field slice →
velocity vectors → rotate/zoom → probe → colour by pressure:

<video controls muted playsinline preload="metadata" poster="public/media/foil-cfd-3dbenchy-flow-viewer.png" src="public/media/foil-cfd-3dbenchy-flow-viewer.mp4" title="In-browser 3DBenchy flow lab"></video>

![3DBenchy solved flow field, mid-plane |U|](docs/evidence/screenshots/benchy-flow-3d.png)
![3DBenchy solved surface pressure on mid-plane](docs/evidence/screenshots/benchy-flow-pressure.png)
![In-browser flow lab: flow slice with velocity vectors](docs/evidence/screenshots/benchy-flow-viewer-03-flow-lab-vectors.png)
![In-browser flow lab: probe on flow slice](docs/evidence/screenshots/benchy-flow-viewer-05-flow-lab-probe.png)

**How to use the full local CFD flow viewer**

1. Start/reuse the OpenFOAM backend: `bash scripts/start-local.sh --open` (or
   `docker compose -f docker-compose.openfoam.yml up -d --build backend`).
   The backend image now provisions `xvfb` and `ffmpeg` alongside
   PyVista/VTK/OpenFOAM so server-side rendering works with no host display.
2. Open `http://127.0.0.1:4174/foil-cfd-site/?job=20a4ac9b-e12c-438c-baad-a8283e62dc71#cfd`
   (or run a fresh GCI job and press **Inspect solved surface and flow field in 3D Lab ↗**
   in the Hydro result panel).
3. In **CFD Laboratory**, use **Solved surface** / **Flow field slice**; switch
   **Colour by** between `p`, `|U|`, and `y+`; press **Velocity vectors**; drag
   to rotate; `+`/`-` to zoom; **Reset**, **Top**, **Side**; click the slice or
   press **Probe station** to read `p`, `|U|`, and `y+`; export VTP/CSV/probe
   JSON. The chordwise Cp chart is for the surface dataset; the flow slice shows
   a flow-field note instead of a misleading chordwise curve.
4. Re-render or re-record:

```bash
# PyVista/Xvfb frames -> ffmpeg H.264 MP4 + stills (job defaults to the recorded 3DBenchy job)
bash scripts/render-flow-evidence.sh
# Real Chrome flow viewer walkthrough -> screenshots + MP4
bash scripts/record-flow-viewer.sh
```

Verification: `foil-flow-viewer.spec.ts` passed in Chrome (`1 passed (3.2 m)`,
zero non-benign console errors); both new MP4s decode with `ffmpeg -v error -i
<file> -f null -` (`rc=0`) and are H.264 Baseline. Structured measurements are in
`docs/evidence/flow-field-3dbenchy.json` and
`docs/evidence/flow-field-visualization-2026-12-30.json`; screenshots are
`docs/evidence/screenshots/benchy-flow-*.png` and
`docs/evidence/screenshots/benchy-flow-viewer-*.png`.

### Hero streamlines and STEP upload diagnostics

The hero overview no longer scatters random square particles. **3DBenchy** uses
49 streamlines / 1,626 sample points traced from the actual level-3 OpenFOAM `U`
field with PyVista's `vtkStreamTracer` (`public/demo/benchy-flow-streamlines.json`,
generated by `bash scripts/render-flow-evidence.sh`); lines are coloured by `|U|`
and soft circular particles advect along the solved paths. **Per-model solved
streamlines** are now exposed by the local backend:

- `GET /api/jobs/{job_id}/streamlines.json` traces and normalises streamlines
  from a completed job's finest solved case (level-3 for GCI jobs).
- `GET /api/flow-match?sha256=<hash>` finds the latest completed solved job whose
  source geometry SHA-256 matches.
- Uploading an STL/OBJ in the sidebar hashes it with SubtleCrypto, calls
  `/api/flow-match`, and loads those solved streamlines into the hero; the
  sidebar label becomes `On — solved streamlines · job <id>`. Unmatched uploads,
  STEP previews (OpenFOAM accepts STL/OBJ only; no reference-STL mismatch), and
  NACA/default bodies fall back to potential-flow streamlines around their
  actual bounds and are explicitly labelled illustrative, not measured CFD.

![3DBenchy hero with OpenFOAM level-3 streamlines](docs/evidence/screenshots/hero-benchy-openfoam-streamlines.png)

The sidebar **3D model** upload now reports one clear **What's really
happening** panel directly under the drop zone instead of duplicating the same
status line. The drop zone shows only `Loading <file>`, percent complete,
elapsed seconds and a size/stage-based ETA; the panel shows the current stage,
the determinate progress bar, and a visible scrollable transcript of verbatim
`[EVENT]` / `[SYSTEM]` / `[ERROR]` lines with elapsed times. Step progress maps
to stage weights with an ETA estimate (`4 + max(2, KB × 0.02) s` for STEP;
`2 + max(1, KB × 0.002) s` otherwise) so a 5.3 MB STEP shows an approximate
remaining time instead of an opaque spinner. STEP/STP files
report worker start, OpenCASCADE WebAssembly load, tessellation, mesh/triangle
count and browser timeout (120 s) verbatim; the optional SketchForge-3D CAD
editor is explicitly noted as not required for STEP preview. Measured `cube.stp`
(8,247 bytes): OpenCASCADE ready at 2.5 s, tessellation complete at 6.1 s,
model ready at 6.4 s; screenshots:

![What's really happening during STEP upload](docs/evidence/screenshots/step-upload-diagnostics-loading.png)
![What's really happening after STEP upload](docs/evidence/screenshots/step-upload-diagnostics.png)

Verification: `foil-media.spec.ts` passed **4 tests (3.5 m)**, including
`sidebar STEP upload streams diagnostics and 3DBenchy uses solved streamlines`
and `matched solved job loads per-model hero streamlines`; combined
`foil-media` + `foil-readme` **5 passed (5.2 m)**. Measurements:
`docs/evidence/hero-flow-upload-diagnostics-2026-12-30.json`.

### Model provenance and preparation

- Source: **CreativeTools/3DBenchy**, public domain (CC0 1.0),
  <https://github.com/CreativeTools/3DBenchy> (single-part STL and 3MF).
- The raw STL has a binary header starting with `solid` (so some readers treat it
  as ASCII) and contains zero-area sliver triangles/boundary loops. The committed
  fixture [`backend/fixtures/3dbenchy.stl`](backend/fixtures/3dbenchy.stl) is the
  same model repaired for CFD ingestion: zero-area triangles removed, 9
  zero-area boundary loops collapsed, watertight/outward/single-component
  preserved. Original SHA-256 `6ab57f1c...d42e97e`; repaired SHA-256
  `3cde8969...4bcc218a16`; 225,106 triangles; 112,545 vertices;
  60.0 × 31.0 × 48.0 mm; 1.555 cm³.
- [`backend/fixtures/3dbenchy.manifest.json`](backend/fixtures/3dbenchy.manifest.json)
  records both hashes, source URLs, license, dimensions and the exact screening
  inputs used in this walkthrough.
- The builder now scales non-metre STL/OBJ sources to metres in the OpenFOAM
  case (`binary_stl_unit_scale_to_m_v1`) while preserving the exact uploaded
  bytes and original SHA-256 under `source/`, and records both hashes.

### Step-by-step reproduction

**Step 0 — start the real OpenFOAM backend and browser app** (run from repo root):

```bash
docker compose -f docker-compose.openfoam.yml up -d --build backend
curl -fsS http://127.0.0.1:8002/api/health
VITE_BACKEND_URL=http://127.0.0.1:8002 npm run build
npx vite preview --port 4173 --strictPort --host 127.0.0.1 --bypass-lock &
# wait for http://127.0.0.1:4173/foil-cfd-site/hydro.html
```

For normal same-origin use run `bash scripts/start-local.sh --open` (it starts
the backend if needed, builds, serves and opens the browser) and open
`http://127.0.0.1:4174/foil-cfd-site/hydro.html`; both paths require
`/api/health` to report `solver_available=true`. The lower-level alternative is
`bash scripts/serve-local.sh --build --port 4174`.

**Step 1 — open the Hydro workbench at step Solver & report.** The existing
GCI panel stays visible and the new **Arbitrary STL/OBJ 3D GCI (snappyHexMesh)**
panel sits below it with file/units/turbulence/refinement controls.

![Step 1: open Hydro Solver & report panel](docs/evidence/screenshots/benchy-e2e-01-lab-solver-report.png)

**Step 2 — select units `mm`, upload `backend/fixtures/3dbenchy.stl`, and wait
for validation.** The status line must report `Watertight · 225106 triangles ·
1 component · orientation positive · units mm · sha256 3cde89693c5a1273...`.
If validation rejects the mesh, stop and fix the source; do not run.

![Step 2: 3DBenchy uploaded and validated watertight](docs/evidence/screenshots/benchy-e2e-02-3dbenchy-validated.png)

**Step 3 — set the screening configuration.** In the panel set:

| Field | Value |
|---|---|
| Units | `mm` |
| Reference length (m) | `0.02` (tightens the 12 L domain so the 60 mm boat spans several cells) |
| Turbulence model | `laminar (low-Re)` |
| Speed (m/s) | `0.01` |
| Angle of attack (deg) | `4` |
| Water temp (°C) / Salinity (PSU) | `18` / `35` (study defaults) |
| Iterations | `20` |
| Body refinement box level | `2` |
| Wall layers | off |
| Extract sharp surface features | off |

Leave Reference area, Moment center, Lift/Drag/Pitch directions blank: the
panel shows the yellow warning that those values are derived from geometry
bounds / documented defaults and tagged `derived_from_bounds`. This keeps the
run clearly labelled as screening.

![Step 3: 3DBenchy configuration before run](docs/evidence/screenshots/benchy-e2e-03-3dbenchy-config.png)

**Step 4 — press `Run STL/OBJ 3D GCI`.** The UI queues the job and polls
`GET /api/jobs/{job_id}` every second. The progress line shows the current
level/tool (`level 1 blockMesh`, `snappyHexMesh`, `checkMesh`, `simpleFoam`,
`yPlus`, then levels 2 and 3). Do not close the tab while it polls.

![Step 4: 3DBenchy job running and polling progress](docs/evidence/screenshots/benchy-e2e-04-3dbenchy-running.png)

**Step 5 — read the final result/provenance.** For this 20-iteration screening
run the result is **GCI INCONCLUSIVE** (expected: iteration/drift gates are
short of convergence), with provenance **screening / unverified geometry** and
the exact source SHA-256. The 2026-12-29 20-iteration host run (job
`20a4ac9b-e12c-438c-baad-a8283e62dc71`) produced:

| Level | Cells | h (m) | Cd | Cl | y+ max | Mesh | Elapsed |
|---|---|---|---|---|---|---|---|
| 1 | 10,913 | 0.0103 | 0.30650 | -0.08048 | 5.05 | OK | 43.0 s |
| 2 | 28,917 | 0.0074 | 0.32448 | -0.08288 | 4.72 | OK | 72.4 s |
| 3 | 82,779 | 0.0052 | 0.34669 | -0.07950 | 3.62 | OK | 191.3 s |

h ratios were 1.42 / 1.38; Mesh OK on all levels; gate failures show the
short 20-iteration drift/residual gates. This walkthrough proves the arbitrary
3DBenchy pipeline completes end to end; it is **not** a convergence pass (the
named passing benchmark is the separate `gci-ellipsoid.stl` evidence above).

![Step 5: 3DBenchy result status and provenance](docs/evidence/screenshots/benchy-e2e-05-3dbenchy-result-top.png)

**Step 6 — inspect the level table, y+/Cd/Cl, GCI cards and gate failures.**
The source SHA-256, units, watertight flag and derived-reference warnings stay
visible above the table; `Limits and what this does not prove` is available
under the result.

![Step 6: 3DBenchy level table, GCI cards and gate failures](docs/evidence/screenshots/benchy-e2e-06-3dbenchy-result-table.png)

### Re-record the walkthrough (screenshots + MP4)

```bash
# backend healthy on 8002 (start-local.sh --check starts it if needed);
# the recorder builds/starts its own same-origin preview at 4173 and stops it:
bash scripts/record-benchy-e2e.sh
```

The script checks `FOIL_API/api/health`, builds the same-origin app if the
preview is not already serving, starts `scripts/serve_local.py`, waits with
readiness lines, runs `tests/e2e/foil-benchy-walkthrough.spec.ts` with
`BENCHY_E2E=1` in real Chrome, copies the six `benchy-e2e-*.png` screenshots
into `docs/evidence/screenshots/`, converts the WebM recording to
`public/media/foil-cfd-3dbenchy-e2e.mp4` plus the poster
`public/media/foil-cfd-3dbenchy-e2e.png`, and always stops its preview. A
failed run leaves existing evidence untouched. The run uses real OpenFOAM when
`solver_available=true` and still labels the light-backend path as a synthetic
preview when OpenFOAM is absent. Override with `FOIL_API`,
`PLAYWRIGHT_BASE_URL` or `BENCHY_E2E_PORT` if needed.

Re-verified end to end on 2026-12-29 with the rebuilt backend:
`1 passed (27.9 m)` (test 27.6 m), 6 screenshots, zero non-benign console
errors, zero serious/critical axe-core violations, 770.0 s MP4, full decode
`rc=0`, job `20a4ac9b-e12c-438c-baad-a8283e62dc71` completed all three levels.
The MP4 is H.264 Baseline, 1280x800, 5 fps, 3850 frames, 1,330,399 bytes.

## How it works

- **Browser.** A static React/Vite app renders the 3D body and charts
  (`src/App.tsx`, `src/sections/CfdLab.tsx`).
- **Secure origin.** For local use, `scripts/start-local.sh` (and its lower-level
  `scripts/serve-local.sh`) serves the app and proxies `/api` on one http origin
  (no CORS, mixed content, or local-network prompt), while streaming labeled
  `EVENT` / `ERROR` / `SYSTEM` / `APP` telemetry. For remote use, a local proxy
  plus Tailscale Serve provides one HTTPS origin (`src/hooks/useBackendProbe.ts`).
- **Local backend.** FastAPI receives a job, copies the case, runs OpenFOAM
  `blockMesh` and `simpleFoam`, and exports the solved surface, mid-plane flow
  slice, and summary (`backend/main.py`, `backend/cfd_analysis.py`,
  `docker-compose.openfoam.yml`). Geometry-GCI jobs resolve to their finest
  (`level-3`) case, return the body wall patch at `/surface.vtp`, and expose a
  clipped `y=0` velocity/pressure slice at `/flow.vtp`.
- **Tools on the user’s computer.** Docker, OpenFOAM, Python/FastAPI,
  PyVista/VTK, `xvfb`, `ffmpeg`, the case files, and the job output. The browser
  only renders and orchestrates; the 3D Lab rotates/zooms/probes the backend VTP
  data with VTK.js.
- **Why local, not cloud.** CFD jobs are bursty and can be large. Local compute
  keeps marginal cost near zero, keeps geometry private, and avoids paying for
  idle cloud machines. A managed cloud option can come later.

## Definitions and sources

The letter links here as `#definitions-and-sources`. Each entry uses the primary
source’s own words.

- **CFD (computational fluid dynamics).** “This area of study is called
  Computational Fluid Dynamics or CFD.” — [NASA Glenn, Euler Equations](https://www1.grc.nasa.gov/beginners-guide-to-aeronautics/euler-equations-2/)
- **OpenFOAM.** “OpenFOAM is the free, open source CFD software developed
  primarily by OpenCFD Ltd since 2004.” — [openfoam.com](https://www.openfoam.com/)
- **CORS (Cross-Origin Resource Sharing).** “Cross-Origin Resource Sharing
  (CORS) is an HTTP-header based mechanism that allows a server to indicate any
  origins (domain, scheme, or port) other than its own from which a browser
  should permit loading resources.” — [MDN](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/CORS)
- **Secure context.** “A secure context is an environment such as a Window or
  Worker which meets a defined standard of authentication and confidentiality.”
  — [MDN](https://developer.mozilla.org/en-US/docs/Web/Security/Defenses/Secure_Contexts)
- **PV/T (photovoltaic/thermal).** “Photovoltaic–thermal (PV-T) technology
  consists of a typical solar PV panel, coupled with a solar thermal collector
  installed on the back of the PV panel to pre-heat domestic hot water (DHW) or
  ventilation air.” — [NREL, PV-T demonstration](https://docs.nlr.gov/docs/fy15osti/63474.pdf)
- **VTK (Visualization Toolkit) and PyVista.** “The Visualization Toolkit (VTK)
  is open source software for manipulating and displaying scientific data.” —
  [vtk.org](https://vtk.org/). PyVista is the Python interface used by the
  backend: [PyVista docs](https://docs.pyvista.org/).
- **RPM (revolutions per minute).** Angular speed converted to rotations per
  minute: `RPM = 60 × Ω / (2π)`, where Ω is in radians per second.
- **API (application programming interface).** The `/api` path is the local
  FastAPI service’s programmatic interface, separate from the static page.
- **JEF (Jev Engineering Framework).** The `/workspace` harness that owns the
  guard, gates, skills, and handoff docs; see the
  [JEF repository](https://github.com/swipswaps/opencode-deepseek-jev).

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
6. **Verified external building case (2026-12-05, PR #19).** A closed STL,
   `blockMesh` + `snappyHexMesh` + `simpleFoam`, `forces`/`forceCoeffs` with
   `libs ("libforces.so")`, and an evidence gate that refuses `verified=True`
   without a committed JSON measurement (Cd 1.148, Cl -0.0187, job `e607a317`).
7. **Live audit fixes (2026-12-25, PR #36 / `7dae2da`).** Concurrency cap with
   `429` when busy, upload body limit, 3D default wing surface, lab scroll and
   camera/rotation/accessibility repairs, bundle budget, same-origin root serving,
   and loopback probe ordering.
8. **Verified 3D hydrofoil default (2026-12-25, PR #37 / `1b0d18a`).** Added
   `backend/cases/hydrofoil/` (NACA 0012, 1 m chord × 2 m span, 4° pitch, seawater)
   and deterministic STL generator `scripts/make_hydrofoil_stl.py`. Host run
   `3c9e1382` produced 56,463 cells, `checkMesh` OK, Cd 0.04054, Cl 0.22561 at
   300 iterations; evidence in `docs/evidence/external-case-hydrofoil.json`. The
   full backend now defaults to this 3D case; the fast 2D channel remains for the
   light backend and short checks.
9. **Guided study deliverable (2026-12-25, current change).** Added a four-step
   design-study workbench on `hydro.html` (mission, geometry, envelope,
   solver/report), assumptions ledger, water density/viscosity/reynolds/cavitation
   derived values, envelope CSV, self-contained HTML report and JSON manifest,
   local draft save/resume, a study handoff banner and preflight in the 3D Lab,
   task playbooks in the guide, and recorded screenshots/video.
10. **Dependency refresh and CI UX audit (2026-12-25).** Updated the Impeccable
    skill from 4.5.2 to 4.13.20 (project and user installs), all npm packages to
    current versions (Vite 8.4.6, vtk.js 38.3.3, Playwright 1.66.1, oxlint 1.99.0,
    TypeScript 7.1.2, three 0.188.0), and the Python backend requirements (FastAPI
    0.162.5, uvicorn 0.54.0, pydantic 2.14.4). The native PyVista/VTK/NumPy trio was
    pinned back to 0.43.5 / 9.3.1 / 1.26.4 after CI captured
    `malloc(): unaligned tcache chunk detected` under job churn. Re-recorded
    `scripts/bundle-budget.json` for the vtk.js gzip increase, and wired
    `UX-AUDIT-001` into CI with committed screenshots and video.
11. **Intent guide + upgraded UX audit (2026-12-25).** Added three multiple-choice
    questions that deduce the template, decision (safe speed, efficiency,
    whole-envelope clearance, solver fit) and deliverable, with a live Deduced
    intent panel and action; report and manifest now record the deduced intent.
    Upgraded `UX-AUDIT-001` to drive every choice, assert report/manifest intent
    fields, and record screenshots plus video.
12. **Parametric case, GCI and trade study (2026-12-25, current change).**
    Added `backend/hydrofoil_study.py` and `/api/hydrofoil/gci`: generated STL and
    OpenFOAM cases from span/chord/pitch/water inputs, `/api/solve` accepts a
    `hydrofoil` spec, and `/api/hydrofoil/gci` runs a three-mesh Celik/ASME V&V 20
    GCI or a labelled synthetic preview on the light backend. Added the **GCI**
    panel and **Trade-study comparison (2C)** view with CSV/HTML/JSON exports and
    best-candidate markers; upgraded the CI UX audit and media (ten screenshots,
    294 s video), with host evidence in `docs/evidence/parametric-hydrofoil-solve.json`
    and the real inconclusive GCI in `docs/evidence/hydrofoil-gci-real.json`.
13. **Physics boundary screens + better-scaled GCI rerun (2026-12-25).** Added
    `src/lib/physicsScreens.ts` and the Hydro page **Physics boundary screens**
    panel: free-surface/ventilation proximity, cavitation inception, structural
    root-bending/class screen (material, spar cap width/thickness, safety factor),
    low-Re transition for AUVs, and unsteady pitch reduced frequency for racing
    foils, with JSON export and explicit limits. Reran real GCI with closer
    better-scaled meshes (71,699 / 108,974 / 165,556 cells, 120 iterations):
    still **inconclusive** (oscillatory Cd/Cl) in
    `docs/evidence/hydrofoil-gci-real-v2.json`, strengthening the need for a
    wall-resolved/finer or mesh-consistent near-wall study.
14. **GCI diagnosis and wall-treatment fix (2026-12-25).** Fixed `compute_gci`
    so an out-of-range order (for example p=11.8) is reported `inconclusive`
    instead of `ok`; fixed the template typo `minMedianAxisAngle` ->
    `minMedialAxisAngle`; added a k-omega SST case option with blended
    low/high-Re wall fields (`nutUSpaldingWallFunction`, `kLowReWallFunction`,
    `omegaWallFunction`) and `yPlus` diagnostics to GCI levels. Third host run
    (32,818 / 58,125 / 96,688 cells, 100 iterations, kOmegaSST):
    `inconclusive` (Cd non-bracketed, Cl oscillatory) in
    `docs/evidence/hydrofoil-gci-real-v3.json`; body y+ average was
    `1302` / `1027` / `877`, proving the wall cells are far outside the
    wall-function log-layer guide and explaining the mesh-dependent forces.
15. **Prism layers + y+ target (2026-12-26).** Enabled 5-layer snappy prism
    layers (`firstLayerThickness 0.0012`..`0.0015`, relaxed skewness-limited
    controls) with `nutUSpaldingWallFunction`; GCI switched to kEpsilon on the
    layered mesh (kOmegaSST diverged on the high-aspect layer mesh). Fourth
    host run (`docs/evidence/hydrofoil-gci-real-v4.json`): 42,074 / 72,515 /
    119,516 cells, all Mesh OK, body y+ averages **176 / 97 / 81** (≤300) with
    local max 2497-3749 on unlayered faces; GCI still inconclusive (Cd p=5.33,
    GCI fine 20.7%, asymptotic ratio 0.808; Cl oscillatory).
16. **Closer prism-layer coverage (2026-12-26).** Raised the layer first-cell
    thickness to **0.0015 m**; level-1 face coverage rose to **~99%** (44,314
    cells) and levels 2/3 are 72,921 / 123,514 cells, all Mesh OK. Fifth host
    GCI run (`docs/evidence/hydrofoil-gci-real-v5.json`, 100 iterations,
    1,013.6 s): body-average y+ **341 / 330 / 314** (near, still slightly above
    the 300 guide; local max 2557-3459), GCI still **inconclusive**: Cd
    `0.0570 / 0.0595 / 0.0472`, Cl `0.3256 / 0.1943 / 0.3451` both oscillate.
    Real UI verified in Chrome from the saved API result:
    `docs/evidence/screenshots/gci-v5-real-ui.png` shows `GCI INCONCLUSIVE`,
    `OpenFOAM 3-mesh · kEpsilon`, y+ avg values, and the >300 warning.
17. **Finer GCI grid family; y+ under 300 (2026-12-26).** Moved GCI to a finer
    family (54/62/70 blocks, 123,696 / 178,646 / 250,033 cells) with a **1.3 mm**
    first layer: prism coverage 99.9 / 99.7 / 99.6%, all Mesh OK, body-average
    y+ **269 / 264 / 277** (all under 300), local max 1815-2050 on <0.4%
    unlayered faces. Sixth host run (`docs/evidence/hydrofoil-gci-real-v6.json`,
    80 iterations, 2,001.7 s): Cd 0.0468 / 0.0513 / 0.0374, Cl 0.3400 / 0.3301
    / 0.3509 — still oscillatory, so GCI stays **inconclusive** (remaining issue
    is mesh-family/discretization consistency, not y+). The UI now shows
    `y+ avg/max` and a nested local-max warning; real Chrome verification from
    the saved API result is `docs/evidence/screenshots/gci-v6-real-ui.png`.
18. **Structured 2D NACA 0012 GCI completed (2026-12-26).** Added
    `backend/gci_structured.py` + `backend/cases/naca0012-2d`: the standard
    body-fitted C-grid topology (projected NACA 0012 STL, one empty extrude
    layer) scaled to the study Reynolds number 1.404e6 and 4.5° incidence. Real
    run (`docs/evidence/hydrofoil-gci-structured-2d.json`, 4000 / 10,240 /
    25,200 cells, 1200 iterations, 955 s): all Mesh OK, y+ avg **124 / 86 / 58**
    (max 175 / 120 / 84), Cd GCI **ok** (p=4.25, GCI fine 0.94%, asymptotic
    ratio 0.981), Cl GCI **ok** (p=3.19, GCI fine 0.29%, ratio 1.004). This is
    a 2D infinite-span section verification (no wing-tip effects); the 3D
    finite-span snappy path stays inconclusive. UI button **Run structured 2D
    GCI**, real Chrome screenshot `docs/evidence/screenshots/gci-structured-2d-real-ui.png`.
19. **Arbitrary STL/OBJ 3D GCI path (2026-12-27, benchmark passed).** Added
    source contract hardening (`components` count, finite/single-body/units/
    orientation checks), `backend/gci_stl.py` generic snappyHexMesh case builder
    with explicit/derived reference values and source SHA-256, optional
    body-box refinement, surfaceFeatureExtract sharp-edge features, laminar
    low-Re support, `POST /api/geometry/gci` asynchronous multipart job with
    progress polling plus a light-backend labelled synthetic preview, and the
    Hydro workbench **Arbitrary STL/OBJ 3D GCI** panel (upload, provenance,
    reference warnings, level/GCI display). Fixtures `gci-sphere.stl`,
    `gci-bluff-box.stl` and the named benchmark `gci-ellipsoid.stl` live in
    `backend/fixtures/` with manifests and SHA-256 values.
    **Host benchmark pass (`docs/evidence/gci-stl-benchmark.json`):**
    `gci-ellipsoid.stl` laminar Re≈97, 11,769 / 34,473 / 90,352 cells, h ratios
    **1.379 / 1.431**, all three standard `checkMesh` **Mesh OK**, wall y+ max
    **1.45 / 1.07 / 0.80** (≤300), Cd `3.7391 / 3.9433 / 4.0456` GCI **ok**
    (p=1.71, fine GCI 4.33%, asym 1.026), Cl `0.1753 / 0.2007 / 0.2080` GCI
    **ok** (p=3.29, fine GCI 2.35%, asym 1.037), residual reductions >3 orders,
    last-20 drift <0.5%. Mesh fixes came from the official OpenFOAM
    snappyHexMesh/feature-extraction and layer docs, OpenFOAM-dev GitHub case
    dictionary code, the CFD-Online thread on `checkMesh -allGeometry`
    concave-cell interpretation, and a public snappyHexMesh +
    `surfaceFeatureExtract` example (links in `backend/fixtures/README.md` and
    below). Standard `checkMesh` is the primary gate; `-allGeometry -allTopology`
    concave-cell counts (722/1512/2341) are recorded as advisory.
    UI verified in Chrome on both the light-backend synthetic path
    (`docs/evidence/screenshots/gci-stl-synthetic-ui.png` / `.mp4`) and the real
    host OpenFOAM backend (`docs/evidence/screenshots/gci-stl-host-ui.png` /
    `.mp4`, three solved levels with progress polling and provenance). Fixed the
    first-paint backend-probe timeout so a slow first paint no longer falls
    through to a stale local backend.

20. **Finite-span 3D structured grading + M3 attempt (2026-12-28/29).**
    `backend/gci_finite_wing.py` inserts a wall-normal wall strip in the
    conformal H-grid (pre-selected `R=1.2`, 4 base layers scaling to 5/7,
    target `y+≈200` from Schlichting flat-plate `Cf`), clusters the tip-farfield
    stations toward `wingTip`, and clusters the LE/TE closure faces. The full
    1200-iteration host M3 run (`fwgci-20261228T200404Z-369970`, 4509.7 s)
    completed all three levels (27,216 / 59,742 / 129,700 cells): standard
    `checkMesh` is **Mesh OK** on all levels, wall `y+` max is **203.29 /
    196.06 / 185.23** on `wing` and **119.98 / 120.01 / 123.18** on `wingTip`
    (y+ gate passed at 300), residual reduction and last-20 drift gates passed,
    and h ratios are **1.2949 / 1.2996**. Cd (**-0.030933 / -0.031498 /
    -0.030693**) and Cl (**-0.355273 / -0.354705 / -0.356621**) are
    oscillatory, so both GCI gates are **inconclusive**. Strict
    `-allGeometry -allTopology` remains advisory-red (`CHECKMESH_STRICT_FAILED`
    warnings, 3 failed checks, 0 concave cells), not a hidden pass. Reusable
    tools: `bash scripts/gci-finite-wing-e2e.sh` (full pipeline with
    `--levels 1 2 3 --iterations 1200 --resume`), which writes `events.jsonl`,
    `errors.json`, `gci.json`, `evaluation.json` and primary evidence only on a
    full gate pass (otherwise the labelled attempt evidence);
    `bash scripts/verify-finite-wing-gci.sh` verifies hashes/counts, prints
    verbatim EVENT/ERROR/SYSTEM/APP records, and writes
    `evaluation-summary.json`, `gci_errors.json`, `telemetry-once.jsonl`
    without overwriting `evaluation.json`; `--ui` also runs
    `bash scripts/record-finite-wing-evidence.sh` (Playwright WebM -> H.264 MP4
    with screenshot-frame fallback). Captured UI evidence:
    `docs/evidence/screenshots/gci-finite-wing-ui.mp4`,
    `gci-finite-wing-real-ui.png` and `gci-finite-wing-ui-evaluation.json`
    (30-iteration live host demonstration, GCI inconclusive). The full M3
    evidence file remains absent honestly because the GCI gates are
    inconclusive; `docs/evidence/hydrofoil-gci-finite-wing-attempt.json` records
    the attempt.

21. **End-to-end arbitrary STL replay on rebuilt backend (2026-12-29).** The
    running 8002 container was a stale Dec-26 image whose API schema lacked
    `structuredX3d` (HTTP 422); rebuilt `foil-cfd-site-backend:openfoam` with
    `docker compose -f docker-compose.openfoam.yml up -d --build backend` and
    verified `/api/health` (`online`, `solver_available=true`) plus the
    OpenAPI pattern `^(snappy3d|structured2d|structuredX3d)$`. Replayed the
    3DBenchy computer-use walkthrough in real Chrome against the rebuilt
    backend: upload/validate -> configure -> run -> poll -> result. Playwright
    `1 passed (27.9 m)` (test 27.6 m), zero non-benign console errors, zero
    serious/critical axe-core violations, job
    `20a4ac9b-e12c-438c-baad-a8283e62dc71` completed all three levels
    (`10,913 / 28,917 / 82,779` cells, Cd `0.30650 / 0.32448 / 0.34669`,
    Cl `-0.08048 / -0.08288 / -0.07950`, all Mesh OK, result
    `inconclusive` as expected for 20 iterations). Refreshed
    `docs/evidence/screenshots/benchy-e2e-*.png` (6 screenshots) and
    `public/media/foil-cfd-3dbenchy-e2e.mp4` (1,330,399 bytes; H.264 Baseline,
    1280x800, 5 fps, 3850 frames, 770.0 s; full `ffmpeg` decode `rc=0`), plus
    `docs/evidence/benchy-e2e-rerun-2026-12-29.json`.

22. **One-command local stack and UX audit (2026-12-29).** The `how to use`
    audit found duplicated manual startup paths and a six-step shell/browser
    sequence. Added `scripts/start-local.sh` + `scripts/local_stack.py` to
    check/start the backend, build same-origin, serve, optionally open the
    browser, and stream structured `EVENT` / `ERROR` / `SYSTEM` / `APP` JSONL
    (with 2 s progress/heartbeat lines and `logs/local-stack-<utc>-<pid>.jsonl`).
    Updated `scripts/record-benchy-e2e.sh` to build/start and always stop its
    own same-origin preview when a server is not already serving. Audited the
    launcher with `--check` (build, backend-health, server-ready, cleanup),
    already-running idempotence, forced failure (`rc=2`, `ERROR` + remediation,
    stop log `exit_code=2`), and a forced-browser-failure recorder smoke test
    (preview auto-started and stopped, no listener left, existing evidence
    untouched). Audit bugs fixed transparently: the same-origin health probe
    path, early-return `exit_code` accounting, and PID-unique log filenames.
    Audit telemetry/counts: `docs/evidence/local-stack-ux-audit-2026-12-29.json`.

23. **Solved flow-field visualisation + backend provisioning (2026-12-30).**
    Fixed the GCI `/surface.vtp` fallback: it had returned the 246-point default
    NACA wing for geometry-GCI jobs; it now resolves the finest `level-3` case,
    extracts the `body` wall patch (3,899 points / 3,614 polys) and exports it
    with `U, p, yPlus`. Added `/api/jobs/{job_id}/flow.vtp` (clipped `y=0`
    mid-plane slice, 2,540 points / 3,857 polys, 92,194-point / 82,779-cell
    level-3 mesh at t=20 s). Added `xvfb` and `ffmpeg` to both backend images;
    verified PyVista offscreen rendering in the rebuilt OpenFOAM container. Added
    **Solved surface / Flow field slice** toggle in the 3D Lab, adaptive velocity
    glyph sizing and small-value legend formatting, a Hydro result link
    `?job=<id>#cfd`, and README `<video>` rendering. Rendered
    `public/media/foil-cfd-3dbenchy-flow.mp4` (120 frames, 12 fps, 10.0 s,
    1,581,377 bytes, H.264 Baseline, decode `rc=0`) and recorded the Chrome flow
    viewer `public/media/foil-cfd-3dbenchy-flow-viewer.mp4` (71.9 s, 719 frames,
    924,433 bytes, H.264 Baseline, decode `rc=0`). Playwright flow-viewer test
    passed (3.2 m), axe/console clean. Evidence:
    `docs/evidence/flow-field-3dbenchy.json`, `benchy-flow-*.png`, and
    `benchy-flow-viewer-*.png`; scripts:
    `scripts/render-flow-evidence.sh`, `scripts/render-flow-frames.py`,
    `scripts/record-flow-viewer.sh`.

24. **Realistic hero streamlines + non-silent STEP upload diagnostics (2026-12-30).**
    Replaced the hero's random square particle cloud with coherent streamlines:
    `vtkStreamTracer` exports 49 OpenFOAM level-3 streamlines (1,626 points) for
    3DBenchy into `public/demo/benchy-flow-streamlines.json`; the R3F overlay
    draws speed-coloured line segments and soft circular particles advecting along
    them. Other/NACA bodies use potential-flow streamlines, explicitly labelled
    illustrative. Sidebar upload now reports current stage, elapsed seconds,
    progress bar and an `Upload diagnostics` log with verbatim `[EVENT]` /
    `[SYSTEM]` / `[ERROR]` lines from the STEP worker (WASM load, tessellation,
    mesh/triangle counts) plus a 120 s timeout; `cube.stp` loaded through
    OpenCASCADE in 6.4 s and the optional SketchForge-3D editor is stated as not
    required. Added Playwright coverage and evidence
    `docs/evidence/hero-flow-upload-diagnostics-2026-12-30.json`.

25. **Per-model solved hero streamlines + What's really happening panel (2026-12-30).**
    Added backend `GET /api/jobs/{job_id}/streamlines.json` (finest-case
    `vtkStreamTracer` normalized streamlines) and `GET /api/flow-match?sha256=…`
    (latest completed job matching uploaded STL/OBJ source hash). Sidebar upload
    hashes STL/OBJ with SubtleCrypto and stores `flowUrl/flowJobId/flowSource` on
    the model so the hero loads per-model solved streamlines (`On — solved
    streamlines · job <id>`); 3DBenchy keeps its static reference fallback and
    unmatched/NACA bodies stay labelled potential-flow. Replaced duplicate upload
    status with one visible **What's really happening** panel directly under the
    drop zone: drop zone shows only Loading + percent/elapsed/ETA; panel shows
    stage, determinate progress bar, percent/elapsed/ETA (size/stage estimate)
    and a visible scrollable verbatim `[EVENT]`/`[SYSTEM]`/`[ERROR]` transcript.
    Verified `foil-media.spec.ts` 4 passed (3.5 m), including
    `matched solved job loads per-model hero streamlines`.

26. **Lab layout overlap + stall telemetry (2026-12-30).** The 3D Lab tab kept
    `.hero-section { height: 100vh }` while its cards exceeded 2700 px, so the
    following QuickStart/Media sections were positioned at 100vh and visibly
    overlapped Surface pressure, PV/T and Wind field cards. Added
    `.hero-section-lab { height: auto; min-height: 100vh }`,
    `html { scroll-padding-top: 5rem }`, `hero-lab scroll-margin-top: 5rem`,
    capped the wind-field SVG at 640 px (412 px tall) with rotor labels clamped
    inside the plot, and added a layout regression test. Verified at 1280×800:
    hero 2755 px tall, hero bottom 2875 px, media top 3417 px, zero overlap,
    wind SVG 640×412 px, horizontal overflow 0. Added stall telemetry tooling:
    `scripts/run-with-stall-telemetry.sh` / `run_with_stall_telemetry.py` and
    `scripts/gh-run-watch-telemetry.sh` emit `STALL` JSON every ≥2 s of silence
    (elapsed, silent_s, pid, state, RSS, CPU ticks, load1, last line) plus
    RUN/EXIT events and mirror rows to `logs/stall-telemetry-*.jsonl`; verified
    with a 5 s synthetic stall (2 STALL rows at 2.03 s and 4.03 s, rc=0).

## Where we are now

- **Same-origin local stack (`scripts/start-local.sh`, lower-level `scripts/serve-local.sh`).**
  Serves the built app and proxies `/api` on one origin, so a local browser can
  use the solver with no CORS, mixed content, or local-network prompt.
  `start-local.sh` also checks/starts the backend, builds the app, opens the
  browser, and streams labeled telemetry. Use it for live solves; the Pages site
  stays static-only.
- **Arbitrary STL/OBJ CFD runs end to end (verified 2026-12-29).** Rebuilt the
  canonical backend on `127.0.0.1:8002` (`foil-cfd-site-backend:openfoam`,
  healthy, OpenAPI pattern includes `structuredX3d`). The 3DBenchy
  upload -> validation -> 3-level snappyHexMesh + simpleFoam computer-use
  replay passed in Chrome (job `20a4ac9b-e12c-438c-baad-a8283e62dc71`; all
  three Mesh OK; `GCI INCONCLUSIVE` expected at 20 iterations; no fatal
  errors). Evidence: `docs/evidence/screenshots/benchy-e2e-*.png`,
  `public/media/foil-cfd-3dbenchy-e2e.mp4`, and
  `docs/evidence/benchy-e2e-rerun-2026-12-29.json`. The named
  `gci-ellipsoid.stl` benchmark is the `GCI COMPLETE` path.
- **One-command local launch with telemetry (2026-12-29).**
  `bash scripts/start-local.sh --open` checks/starts the backend, builds
  same-origin, serves on `127.0.0.1:4174`, opens the browser, and prints/writes
  `EVENT` / `ERROR` / `SYSTEM` / `APP` JSONL (`logs/local-stack-*.jsonl`).
  `--check` verifies and exits; `--no-build` / `--port` / `--no-start-backend`
  remain available for controlled runs. `scripts/record-benchy-e2e.sh` now
  auto-starts and cleans up its own evidence preview.
- **In-app media players + 3D file viewer (2026-12-30).** The `Demos` nav link
  (`#media`) opens seven native `<video controls>` players — the 3DBenchy
  process clip, **3DBenchy solved flow field**, **in-browser 3DBenchy flow lab**,
  CI UX audit, study walkthrough, live-solve demo, and guide tour — with posters
  and direct MP4 links. The no-audio 3DBenchy clips carry `muted` so Chrome keeps
  the controls visible instead of showing the autoplay/screening warning. The
  same section has a local 3D file player for
  STL/OBJ/glTF/GLB/PLY/FBX/DAE/3MF/WRL/STEP/STP (up to 50 MB) that renders
  in-browser with no upload; STEP/STP is tessellated locally with OpenCASCADE
  WebAssembly in a background worker (verification:
  `docs/evidence/step-3d-player-2026-12-29.json` and
  `docs/evidence/step-3dbenchy-player-2026-12-29.png`). The 3DBenchy clips are
  H.264 Baseline and verified `loadeddata` in Chrome; the in-app Guide links to
  `#media` too.
- **Backend flow-field viewer (2026-12-30).** Completed geometry-GCI jobs expose
  `/api/jobs/{id}/surface.vtp` (level-3 body patch) and `/api/jobs/{id}/flow.vtp`
  (mid-plane flow slice). In the 3D Lab, **Solved surface / Flow field slice**
  switches between them; colour by `p`, `|U|`, or `y+`, toggle velocity vectors,
  rotate/zoom, probe, and export VTP/CSV/probe JSON. The Hydro GCI result links
  directly to `?job=<id>#cfd`. Backend image provisions `xvfb` + `ffmpeg` for
  PyVista offscreen renders; README embeds the resulting MP4s and screenshots
  (the in-app README renders `<video>` tags from `README.md`).
- **Realistic hero streamlines + upload diagnostics (2026-12-30).** 3DBenchy in
  the hero overview uses 49 solved OpenFOAM level-3 streamlines / 1,626 points
  (`public/demo/benchy-flow-streamlines.json`) rendered as speed-coloured lines
  with soft advected particles; uploaded STL/OBJ models hash-match completed
  solved jobs via `/api/flow-match` and load per-model streamlines from
  `/api/jobs/{id}/streamlines.json`; unmatched/NACA models use labelled
  potential-flow streamlines. Sidebar 3D upload shows one **What's really
  happening** panel with stage, percent, elapsed, size/stage-based ETA,
  determinate progress bar and visible verbatim `[EVENT]` / `[SYSTEM]` /
  `[ERROR]` transcript (plus a 120 s STEP timeout). Evidence:
  `docs/evidence/hero-flow-upload-diagnostics-2026-12-30.json` and
  `docs/evidence/screenshots/step-upload-diagnostics*.png`.
- **Lab layout + stall telemetry (2026-12-30).** The 3D Lab tab now grows with
  its content (auto-height hero in lab mode), so QuickStart/Media no longer
  overlap the Lab cards; sticky-nav scroll padding is 5rem and the wind-field
  SVG is capped at 640px with clamped rotor labels. Layout regression test:
  `tests/e2e/foil-components.spec.ts :: lab sections do not overlap following
  media and wind field stays bounded`. Long-running commands must use
  `scripts/run-with-stall-telemetry.sh` / `scripts/gh-run-watch-telemetry.sh`
  (STALL telemetry every ≥2 s of silence, never pipe through `tail`); evidence:
  `docs/evidence/layout-stall-telemetry-2026-12-30.json`.
- **Synced README + quick start (2026-12-29).** The in-app README imports
  `README.md` at build time (the same file as GitHub), renders headings, tables,
  links, code blocks with copy buttons, and lazy-loaded evidence images, and
  adds an “On this page” table of contents. The new `Start` nav panel shows the
  one copyable `bash scripts/start-local.sh --open` command, the three browser
  actions, and a disclosure listing where every `EVENT` / `ERROR` / `SYSTEM` /
  `APP` message appears. `README.txt` is now only a pointer to `README.md`.
  This replaces the old plain-text `README.txt` render, so “Where we are now”,
  “How we got here”, and “How to use” cannot drift from the repository README.
  Audit measurements and test results:
  `docs/evidence/readme-ux-audit-2026-12-29.json`.
- **In-app guide.** "How to use every tool" covers ~65 controls and cards across
  11 areas (run locally, sidebar, 3D lab, analysis, concepts/units, data truth,
  backend, hydro, keyboard, troubleshooting), with a live filter and the demo
  clips.
- **URANS path.** The backend selects the solver from `controlDict application`.
  A URANS cylinder case (pimpleFoam + k‑omega SST) and time-averaged coefficients
  exist; the coarse mesh still damps shedding, so the 1.2 target stays gated.
- **Restart-safe jobs.** Each job writes `job.json`, so `/api/jobs`, `/analysis`,
  and the saved surface survive a backend restart.
- **Lift-coefficient fix.** `forceCoeffs` Cl is read from column 4, not the
  friction-drag column.
- **Static mode (default).** Works with no backend: an explicit "Static demo ·
  sample wing" pill, the bundled demo dataset drives the charts, the 3D lab
  renders, and a **Connect local backend** action is offered. The operator
  command to self-host lives in a collapsed "Self-host the solver" disclosure,
  not in the primary status.
- **Online mode.** With a local backend the pill becomes "Live solver ready" (or
  "Live solver connected · preview mode" when the CFD solver is absent) and the
  lab header shows "Solver ready". The sidebar exposes the solve control with an
  honest note ("3D NACA 0012 hydrofoil · snappyHexMesh + simpleFoam · several minutes"), a
  three-step progress indicator, elapsed seconds, a copyable job ID, a
  "Stop watching" action that leaves the host job alone, and retry. A job goes to
  `/api/solve`, is polled with bounded retries, and its analysis plus
  `surface.vtp` are shown. The Field menu is discovered from the dataset (so a
  solved case offers `k`, `epsilon`, and `nut`, and drops `T` when it is absent),
  and a completed job drives the Cp chart and `Cn` from the solved surface
  pressure instead of the synthetic preview curve. The lab view (field, NACA
  code, speed, flow toggle, rotations, and job id) is mirrored into the URL, and
  **Copy link** reproduces it in another tab.
- **Bundled hydrofoil is the default 3D solver case** (`backend/cases/hydrofoil/`):
  NACA 0012 wing, 1 m chord, 2 m span, pitched 4° nose-up, solved with
  `blockMesh` + `snappyHexMesh` + `simpleFoam` in seawater. A host run on
  2026-12-25 measured **Cd 0.0405, Cl 0.2256** at 11.3 m/s with a 2 m² planform
  area (job `3c9e1382`); `force.dat` and `coefficient.dat` agree, `checkMesh` is
  OK, and the run is recorded in `docs/evidence/external-case-hydrofoil.json`.
  Screening evidence only; not a cavitation or structural certification.
- **Fast channel placeholder** (`backend/cases/naca0012/`), named for API
  compatibility but not a NACA airfoil mesh. It remains for the light backend and
  short checks so the solver path can run without `snappyHexMesh`.
- **External-aero building case (verified 2026-12-05, screening).**
  `backend/cases/building/` adds a `blockMesh` + `snappyHexMesh` template over a
  closed body, with the OpenFOAM `forces` and `forceCoeffs` function objects.
  A host run measured **Cd 1.148, Cl -0.0187** at 10 m/s with a 2 m² reference
  area (job `e607a317`); `force.dat` and `coefficient.dat` agree to 6 decimals,
  and the measurement is recorded in `docs/evidence/external-case-building.json`.
  The backend parses the output into newtons and Cd/Cl; the catalog marks the
  case verified, and the UI still calls it screening (not ASCE/SEI 7-22).
  See `docs/EXTERNAL-AERO-PLAN-2026-12-05.md`.
- **Guided hydrofoil design study (`hydro.html`).** Three multiple-choice **Intent guide** questions (design, decision, deliverable) deduce the template, highest cavitation-safe speed, best non-cavitating L/D, geometry fit, or export recommendation. Four steps (Mission, Geometry, Envelope, Solver & report) turn a craft brief into a reproducible screening deliverable: water properties, Reynolds and cavitation numbers, assumption ledger, nine-point operating envelope CSV, self-contained HTML report, JSON manifest, a three-mesh **GCI** panel, and a **trade-study comparison** of saved candidates with best markers and CSV/HTML/JSON exports. Live solve generates a **parametric NACA 0012 case** from the study inputs (real host run: 64,160 cells, checkMesh OK, Cd `0.0519`, Cl `0.3834` at 60 iterations; the 3D snappy GCI runs returned honest **inconclusive** at 150, 120, 100, 100, 100 and 80 iterations (latest finer 54/62/70-block family, 99.6-99.9% coverage, y+ 264-277, Mesh OK); the new **structured 2D NACA 0012 GCI verification completed** (Cd and Cl ok, GCI fine 0.94% / 0.29%, asymptotic ratios 0.981 / 1.004; infinite span, no tip effects). Reports and manifests record deduced intent; "Open 3D Lab with study inputs" carries the brief and a completed solve attaches to the Deliverable panel; **Physics boundary screens** add free-surface, cavitation, structural, low-Re and unsteady indicators with JSON export.
- **Current dependencies.** `npm outdated` is empty; Python backend requirements
  were upgraded and verified against `/api/health` and a saved hydrofoil analysis
  (Cd/Cl unchanged). Backend system packages now include `xvfb` and `ffmpeg`
  (with `libgl1`, `libglx-mesa0`) for PyVista offscreen rendering and video
  encoding. JS transfer budget is re-recorded at 2026-12-25 in
  `scripts/bundle-budget.json` after the vtk.js 38.3.3 upgrade.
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

## How to use

Start with one command:

```bash
bash scripts/start-local.sh --open
```

It checks/starts the backend, builds same-origin, serves
`http://127.0.0.1:4174/foil-cfd-site/`, opens the browser with `--open`, and
prints `EVENT` / `ERROR` / `SYSTEM` / `APP` JSON lines while writing
`logs/local-stack-<utc>-<pid>.jsonl`. For a non-interactive verification run
`bash scripts/start-local.sh --check`. The status pill turns green
(`Live solver` / `Backend online`) when the OpenFOAM backend answers; use
**Solver & report** -> **Arbitrary STL/OBJ 3D GCI** for any closed STL/OBJ
upload. `serve-local.sh` remains the lower-level static+proxy server for
existing setups that already manage the backend and build. On the page, the
`Start` panel repeats this command with a **Copy command** button, lists the
three browser actions, and discloses where the launcher, job watcher, evidence
recorder and finite-wing watcher print `EVENT` / `ERROR` / `SYSTEM` / `APP`
messages. Every README code block also has a **Copy code** button.

### UX audit: how to use, collapsed with transparency (2026-12-29)

| Before | After |
|---|---|
| Six numbered steps across two terminals: Docker compose, health `curl`, `serve-local.sh`, open URL, upload, configure/run | One command (`start-local.sh --open`) plus three browser actions: open panel, upload, press Run; reference values may stay blank and are labelled `derived_from_bounds` |
| Manual preview needed before the evidence recorder | `record-benchy-e2e.sh` builds same-origin if needed, starts the preview, waits with readiness lines, and always stops it (existing evidence kept on failure) |
| Format/health diagnostics spread across UI, terminal and job files | Launcher/job watcher/recorder emit labeled `EVENT`/`ERROR`/`SYSTEM`/`APP`; launcher mirrors every line to `logs/local-stack-*.jsonl`; the Start panel lists where each message appears; UI shows progress/result; job files keep `telemetry.jsonl` and logs |
| Commands had to be retyped from prose | The Start panel has a **Copy command** button; every README code block has **Copy code**; the browser flow is listed as three plain actions |
| In-app README could drift from the repo README (plain `README.txt` copy) | `ReadmeSection` imports `README.md` directly; headings, tables, links, evidence images, TOC and copy buttons render from the same source as the repository README |
| Failures could leave a stale proxy or hide the cause | Fatal failures emit `ERROR` with remediation and non-zero exit; `--check` smoke-tests and stops; auto-preview cleanup is verified with no listener left |

From the opened page, follow a goal instead of hunting for controls:

### Deliverable: e-foil concept screening

1. Open `hydro.html` and answer the three multiple-choice **Intent guide** questions
   (design, decision, deliverable). The Deduced intent panel updates live and its
   action jumps to `Compute envelope` or `Open 3D Lab with study inputs`
   (`docs/evidence/screenshots/ux-audit-00-intent-guide.png`). Pick a preset or
   then set craft mass, speed range, depth, water temperature, and salinity in
   **Mission**. The page derives density, viscosity, dynamic pressure, Reynolds
   number, cavitation number, and reference lift (`docs/evidence/screenshots/study-mission.png`).

   ![Intent guide](docs/evidence/screenshots/ux-audit-00-intent-guide.png)

   ![Study mission inputs](docs/evidence/screenshots/study-mission.png)

2. Press **Review geometry** to compare span, chord, angle of attack, and speed
   against the verified 3D case. The table marks values inside or outside the
   verified envelope (`docs/evidence/screenshots/study-geometry.png`).

   ![Geometry comparison](docs/evidence/screenshots/study-geometry.png)

3. Press **Compute envelope** and export the nine-point **operating envelope CSV**
   (`docs/evidence/screenshots/study-envelope.png`). Each row shows lift, drag,
   L/D, Re, σ, −Cp,min, cavitation inception, and lift-target status.

   ![Operating envelope](docs/evidence/screenshots/study-envelope.png)

4. Press **Prepare solver & report**. Read the preflight and assumptions ledger,
   then download the **HTML report** and **JSON manifest**
   (`docs/evidence/screenshots/study-preflight.png`,
   `docs/evidence/screenshots/report-preview.png`). The report contains the
   executive verdict, deduced intent, inputs, envelope, assumption ledger,
   verified solver reference evidence and deltas, limitations, next actions, and citations.

   ![Solver preflight](docs/evidence/screenshots/study-preflight.png)
   ![Screening report](docs/evidence/screenshots/report-preview.png)

5. Press **Run GCI (3 meshes)** for the 3D snappy finite-span geometry, or
   **Run structured 2D GCI** for the body-fitted NACA 0012 C-grid section
   verification at the same Reynolds number and angle. The panel shows mesh
   levels, cells, h, Cd/Cl, y+ avg/max, apparent order p, extrapolated Cd, GCI
   fine %, asymptotic ratio, and limitations (`docs/evidence/screenshots/ux-audit-07-gci-panel.png`).
   The light backend returns a labelled synthetic preview. On the OpenFOAM host,
   the structured 2D verification **completed**: 4,000 / 10,240 / 25,200 cells,
   all Mesh OK, y+ averages 124 / 86 / 58, Cd GCI ok (p=4.25, GCI 0.94%, ratio
   0.981), Cl GCI ok (p=3.19, GCI 0.29%, ratio 1.004)
   (`docs/evidence/hydrofoil-gci-structured-2d.json`,
   `docs/evidence/screenshots/gci-structured-2d-real-ui.png`) — an infinite-span
   section result, not a finite-wing tip result. The 3D snappy runs
   (`docs/evidence/hydrofoil-gci-real.json` through `...-v6.json`) remain honestly
   **inconclusive**: wall y+ is now 264–277 with 99.6–99.9% prism coverage, but
   snapping/TE topology makes 3D Cd/Cl oscillate.

   ![Mesh convergence panel](docs/evidence/screenshots/ux-audit-07-gci-panel.png)

6. Name the design and press **Save design to trade study**. Change span, chord,
   pitch, or use-case, save another candidate, then compare them in
   **Trade-study comparison (2C)**: side-by-side verdict, safe points, max safe
   speed, best non-cavitating L/D, lift target, GCI, a best-L/D chart, Load/Remove
   actions, and **Export comparison CSV / HTML / JSON**
   (`docs/evidence/screenshots/ux-audit-08-trade-study.png`).

   ![Trade-study comparison](docs/evidence/screenshots/ux-audit-08-trade-study.png)

   Add or adjust the **Physics boundary screens** below it: free-surface/ventilation
   proximity (depth Froude, depth/chord), cavitation inception margin, structural
   root-bending screen (material, spar cap width/thickness, safety factor),
   low-Reynolds transition regime for AUVs, and unsteady pitch reduced frequency
   for racing foils. Each card states its screening model, shows status, and
   exports JSON (`docs/evidence/screenshots/ux-audit-09-physics-screens.png`).

7. Press **Open 3D Lab with study inputs**. Live solve now generates a
   **parametric NACA 0012 case** from your study span, chord, pitch, speed, depth,
   and water properties (recorded in `docs/evidence/parametric-hydrofoil-solve.json`),
   rather than reusing the verified reference geometry. The lab displays the
   study brief and a completed solve attaches its job ID and coefficients
   (`docs/evidence/screenshots/lab-study-handoff.png`). Watch the
   [study walkthrough](public/media/foil-cfd-study-walkthrough.mp4) for the full path.

   ![Lab study handoff](docs/evidence/screenshots/lab-study-handoff.png)

The same steps apply to **High-Speed Racing T-Foil** and **Subsea AUV
Hydroplane** templates; the in-app Guide has a playbook for each.

### Using the 3D Lab directly

Open the **3D Lab** tab, pick a solve case in the sidebar (`hydrofoil` is the
default with the full OpenFOAM backend), review the **Preflight** line, then press
**Run live solve**. Watch the telemetry, copy the job ID, probe the 3D surface,
switch **Colour by**, and export VTP, CSV, or probe JSON. See the
[live solve walkthrough](public/media/foil-cfd-demo-live-solve.mp4).

### Verify the build and media

```bash
npm run typecheck && npm run lint && npm run build && node scripts/check-bundle-budget.mjs
python3 -m unittest discover -s backend -p 'test_*.py' -v
PLAYWRIGHT_CHROME_PATH=/path/to/chrome npx playwright test tests/e2e/foil-study.spec.ts tests/e2e/foil-ux-audit.spec.ts
bash scripts/record-study-demo.sh
bash scripts/record-ux-audit.sh
```

`scripts/record-study-demo.sh` regenerates
`public/media/foil-cfd-study-walkthrough.mp4` and its poster, plus
`docs/evidence/screenshots/report-preview.png`, from the real Chrome browser.
`scripts/record-ux-audit.sh` regenerates `public/media/foil-cfd-ux-audit.mp4` and
the ten `docs/evidence/screenshots/ux-audit-*.png` frames from the CI audit test.
For a local recording against a light/preview backend, start a preview server with
`--api http://127.0.0.1:8005` and pass `PLAYWRIGHT_BASE_URL` to the script.

## CI computer-use UX audit test case

[`UX-AUDIT-001`](docs/UX-AUDIT-TEST-CASE.md) is wired into `.github/workflows/deploy.yml`
(`Run advanced e2e`) and runs `tests/e2e/foil-ux-audit.spec.ts` in real Chrome on
every push and pull request. It checks the multiple-choice Intent guide, the full guided deliverable path, verifies
CSV/HTML/JSON download contents (including deduced-intent labels), runs axe-core WCAG (Web Content Accessibility
Guidelines) 2 A/AA on both pages, checks 390 px phone overflow and sidebar focus,
asserts zero non-benign console errors, and always records ten screenshots plus a video
in `test-results`, uploaded by `Upload CI UX audit artifacts` before the offline
suite starts.

[![CI UX audit walkthrough](public/media/foil-cfd-ux-audit.png)](public/media/foil-cfd-ux-audit.mp4)

![Intent guide](docs/evidence/screenshots/ux-audit-00-intent-guide.png)
![Mission inputs](docs/evidence/screenshots/ux-audit-01-hydro-mission.png)
![Geometry delta](docs/evidence/screenshots/ux-audit-02-geometry-delta.png)
![Operating envelope](docs/evidence/screenshots/ux-audit-03-operating-envelope.png)
![Preflight and report](docs/evidence/screenshots/ux-audit-04-preflight-report.png)
![Lab handoff](docs/evidence/screenshots/ux-audit-05-lab-handoff.png)
![Phone sidebar](docs/evidence/screenshots/ux-audit-06-phone-sidebar.png)
![Mesh convergence GCI](docs/evidence/screenshots/ux-audit-07-gci-panel.png)
![Trade-study comparison](docs/evidence/screenshots/ux-audit-08-trade-study.png)
![Physics boundary screens](docs/evidence/screenshots/ux-audit-09-physics-screens.png)

Host OpenFOAM GCI results rendered in Chrome with the real API payload:
![GCI v6 real UI](docs/evidence/screenshots/gci-v6-real-ui.png)
![Structured 2D GCI real UI](docs/evidence/screenshots/gci-structured-2d-real-ui.png)

### What is not included yet

The **Physics boundary screens** cover cavitation inception, free-surface/ventilation
proximity, structural root bending, low-Re transition and unsteady pitch as
explicit screening indicators (with model notes and JSON export). Full multiphase
cavitation/free-surface CFD, FEA, transition-resolved or URANS racing solvers,
and class-rule certification remain out of scope. Six real **3D snappy** GCI attempts (150 iterations on 25k/47k/93k cells; 120
iterations on better-scaled 72k/109k/166k cells; kOmegaSST with blended wall
functions on 33k/58k/97k cells; kEpsilon with 5 prism layers at 0.00012 m on
42k/73k/120k cells; 0.0015 m layers at ~99% coverage on 44k/73k/124k cells; and
a finer 54/62/70-block family at 1.3 mm with 123k/179k/250k cells) all returned
**inconclusive**; evidence is in `docs/evidence/hydrofoil-gci-real.json` through
`hydrofoil-gci-real-v6.json`. The separate structured 2D section verification
**completed** (see evidence above). The latest snappy run has all body-average y+
under 300 (264-277) with 99.6-99.9% prism coverage and all meshes Mesh OK, but
3D finite-span Cd and Cl still oscillate across the grids. The structured 2D
NACA 0012 section verification **completed** (Cd/Cl GCI ok, y+ ≤175, all Mesh
OK) and is labelled infinite-span/no-tip-effects. Treat the 3D snappy path and
all physics screens as provisional screening evidence, not validation.
Root-cause probes (B58–B70), trailing-edge measurements, and the fixed-mesh
plan are in [`docs/GCI-VERIFICATION-PLAN.md`](docs/GCI-VERIFICATION-PLAN.md);
the deterministic finite-span 3D structured-wing handoff (topology, citations,
determinism contract, milestones and testing protocol) is in
[`docs/HANDOFF-2026-12-26-finite-span-3d-structured-gci.md`](docs/HANDOFF-2026-12-26-finite-span-3d-structured-gci.md).
Its conformal half-wing H-grid topology is fixed and wall-normal graded:
levels 1-3 (27,216 / 59,742 / 129,700 cells) pass `blockMesh` and standard
`checkMesh` **Mesh OK** with one region, no `defaultFaces`; the full
1200-iteration host M3 run (`fwgci-20261228T200404Z-369970`, 4509.7 s) had
wall y+ max **203.29 / 196.06 / 185.23** (`wing`) and **119.98 / 120.01 /
123.18** (`wingTip`) with h ratios **1.2949 / 1.2996**. Residual reduction,
last-20 drift and y+ gates passed, but Cd/Cl are oscillatory so GCI is
**inconclusive**. Strict `-allGeometry -allTopology` is recorded advisory-red
(3 failed checks, 0 concave cells), not hidden. Primary
`docs/evidence/hydrofoil-gci-finite-wing.json` remains absent honestly;
`docs/evidence/hydrofoil-gci-finite-wing-attempt.json` records the attempt.
Reusable verifier: `bash scripts/verify-finite-wing-gci.sh [--require-pass]
[--ui]`; the arbitrary STL/OBJ 3D GCI handoff (source-file contract, snappy
family, async API, provenance/evidence gate) is in
[`docs/HANDOFF-2026-12-27-arbitrary-stl-obj-gci.md`](docs/HANDOFF-2026-12-27-arbitrary-stl-obj-gci.md).

## What it can screen, and the standards boundary

The viewer and the solver are not limited to aerofoils. The static viewer accepts
uploaded meshes (STL/OBJ/GLTF/GLB/PLY/FBX/DAE/3MF/WRL/STEP/STP), and the lab now includes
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

### Reused from the other swipswaps repositories

The PV/T channel tool is ported from `swipswaps/solar-nostoc-cad-bridge`
([repository](https://github.com/swipswaps/solar-nostoc-cad-bridge)). Its
`backend/main.py` computes hydraulic diameter `Dh = 4A/P`, Reynolds number
`Re = U Dh / ν`, flow rate in litres per minute, the laminar/turbulent regime,
and the plane Poiseuille maximum velocity `Umax = 1.5 Umean`. That file cites
Frank M. White, *Fluid Mechanics*, 8th ed., McGraw-Hill, 2016, ISBN
978-0-07-339827-3.

The thermal/electric side comes from `swipswaps/LECDS-Configurator`
([repository](https://github.com/swipswaps/LECDS-Configurator)). Its README
states, verbatim:

> “Standard photovoltaic (PV) panels lose efficiency as they heat up. By
> integrating a multi-layered evaporative cooling system directly onto the back
> of the panel, we can maintain lower operating temperatures.”

The foil.cfd card deliberately stops at the hydraulic screen. It does not claim
to predict PV electrical efficiency, thermal yield, or distillate output; those
remain in the LECDS model and need their own validation. The OpenFOAM case
export remains in the Solar Nostoc bridge.

Other applicable repositories:

| Repository | Reusable capability | Use in foil.cfd |
|---|---|---|
| `swipswaps/wick-cfd` | two-phase/thermal-fluid model, OpenFOAM benchmark harness | future panel cooling and electronics thermal screens |
| `swipswaps/parachute-cfd-game` | wind-field JSON schema, trilinear interpolation, planned rotor visualization | browser rotor field implemented; terrain and thermal lift remain planned |
| `swipswaps/rheoTool` | non-Newtonian and viscoelastic OpenFOAM solvers | coating, slurry, and polymer-flow cases |
| `swipswaps/precice` | partitioned conjugate heat transfer and fluid–structure coupling | thermal-structural panel studies |

### From parachute-cfd-game: wind field to rotors

The `swipswaps/parachute-cfd-game` repository
([GitHub](https://github.com/swipswaps/parachute-cfd-game)) describes the
planned visualization verbatim:

> “Land a parachute accurately by reading real-time wind conditions visualized
> as 3D rotating wind rotors (turbines) placed over the actual terrain. Wind
> patterns will include: Building wake turbulence — rotors show wind deflection
> around structures; Tree canopy effects — reduced wind speed, turbulence
> visualization; Solar thermal lift — rising air columns over heated surfaces
> (parking lots, roofs); Terrain channeling — valley/street wind acceleration
> zones.”

Its `godot_project/scripts/wind_field.gd` already loads the exported
`wind_field.json` grid and provides trilinear interpolation, citing Bourke
(1999). Its `rotor_visualizer.gd` is currently empty, so the rotor visualization
is planned rather than implemented.

foil.cfd implements a browser-side inspection piece, not the full Godot
visualization. `src/lib/windField.ts` keeps the same schema and interpolation;
`WindFieldCard` loads a `wind_field.json`, draws a top-down vector field, marks
the three highest-speed sample points, and estimates RPM from the tip-speed
ratio `λ = ΩR/U`. This is a screening view. It is not the Godot terrain, not the
live game, and not a validated rotor model.

| Implemented in foil.cfd | Still planned in parachute-cfd-game |
|---|---|
| Read and validate the `wind_field.json` schema | Godot terrain import and scene |
| Trilinear sampling, with bounds clamping | Live 3D rotating rotor animation |
| Top-down vector field and three rotor markers | Building-wake, tree-canopy, and thermal-lift visualization |
| RPM screening from `λ = ΩR/U` | Rotor performance validation and game physics |
| JSON upload and a Playwright regression test | Runtime coupling between the browser and the game |

The concrete follow-up is to feed the same exported JSON to both: the browser
for inspection and the game for live rotors. The browser piece does not wait for
the Godot work, but it does not replace it either.

## Engineering evidence: why this is not just a demo

![Blacklist-guard blocks](docs/evidence/guard-evidence.svg)

Source: the read-only `:5099` observability API, the same data the `/app`
dashboard shows. `scripts/guard-evidence.py` generates the chart and the JSON
snapshot. The 2026-12-04 snapshot:

- **5,940** guard events, **247** blocks, **277** `2>/dev/null` rewrites.
- Blocks: `sed` **136**, `rm -rf` **24**, `subprocess.run` **11**, `exit 1`
  **2**, `set -e` **1**.
- Blocks occur in **10 active weeks** from 2026-09-27 to 2026-12-04; **54** in
  the final week alone.

Why the code blocks these shapes:

- **`sed`**: the observed use was not careful editing; it was in-place or
  range-based mutation that hid the surrounding lines and bypassed the
  read-then-edit contract. RULES #7 prefers `python3`, `awk`, then
  `grep`/`find`, which keep the evidence inspectable.
- **`2>/dev/null`**: 276 rewrites because hiding stderr turns a failure into a
  false success. RULES #8 removes the redirect and restores stderr as proof.
- **`set -e`**: can exit on the first failure without naming the failing step;
  the harness uses explicit checks and a `main` wrapper so the failure is
  attributable. See the Bash manual’s `set` entry and BashFAQ/105.
- **`exit 1`** at top level: terminates the shell before cleanup and evidence
  return. The scripts return from `main` instead.
- **`subprocess.run`**: captures or withholds child output and was the recurring
  process-bypass shape. The source guard and guard require
  `subprocess.Popen(..., PIPE)` plus `communicate()`; see the Python
  `subprocess` documentation.
- **`rm -rf`**: irreversible removal. The harness requires named paths,
  backups, and a dry-run; see RULES #7 and the `agent-host-ops` skill.

The logs show a repeatable loop, not a single bad prompt: the model
acknowledges a rule, then under context pressure emits the same forbidden shape;
the guard catches it, the tool result surfaces the replacement, and the next
turn can repeat. Apologies do not change the probability. A deterministic guard,
a tested replacement path, and a visible audit trail do. That is why the rules
are code, not advice.

This is the transferable experience behind the project: more than a year of
saved chat logs across providers, turned into failure classes, rules, guard
code, tests, scripts, and handoffs. The local guard log covers
2026-09-27 → 2026-12-04; the wider corpus is the longer record. The point is not
that a model was “bad.” The point is that the failure was measurable, repeatable,
and therefore fixable in code.

### Maintainer note

I built the harness because I was the one pasting the commands. The chart is my
own audit trail: repeatable model failures, not a story about one prompt. The
skill is turning that record into rules, guard code, tests, and a replacement
path. That is what I bring to foil.cfd and to any team that needs agents to
finish complex tasks instead of producing another confident partial answer.

## Project thesis and business model

**What it is.** A browser-first computational fluid dynamics (CFD) screening app
with a 3D surface, pressure and force estimates, and an optional local OpenFOAM
solve. The app and `/api` share one secure origin, so there is no CORS or mixed
content and solver data stays private.

**Who it is for.** Small marine and aerospace teams, solar and construction
planners, tent and facade manufacturers, university fluids groups, and design
shops that need a first answer before buying a seat in a full CAD/CAE stack.

**The problem.** CFD is either expensive desktop software or a static demo that
looks real but is not. The gap is trust and time-to-first-answer: users cannot
tell preview from solve, or screening from code compliance. The wedge is honest
provenance plus local compute.

**The model.** Free open-core browser screening and a self-hosted Docker
solver. Donations support the free tier now. Paid private deployments,
white-label configurators for foil, solar, and tent/awning brands, and
engineering support for custom geometry and meshing are planned, not yet
offered. The heavy compute stays on the customer’s machine, so the cost base
is software-like instead of cloud-GPU-like.

**Support now.** foil.cfd is free and open-core. Donations are accepted via
Cash App at [$swipswaps](https://cash.app/$swipswaps) or PayPal at
`airjos@yahoo.com`. Paid deployments and support remain planned; the donation
link is for people who want the free work to continue.

**Current state.** The static site, same-origin HTTPS app, local solver path,
screening cards, standards boundary, and browser tests are working. The live
solver defaults to a bundled 3D NACA 0012 hydrofoil case, with verified building
and benchmark paths alongside it; the next gate is broader validated geometry and
one paid pilot. The unresolved gaps are technical (general geometry), commercial
(no paying customer yet), and capital (one round to first revenue).

**Sources.** NASA Glenn lift and drag equations; ASCE/SEI 7-22 (ISBN
978-0-7844-1578-8); Taniguchi (1942), DOI 10.3130/aijsaxxxx.26.0_73; Ishizaki
& Yoshikawa (1972), Kyoto University; White, *Fluid Mechanics*, 8th ed., ISBN
978-0-07-339827-3; [OpenFOAM solver and `forces` documentation](https://doc.openfoam.com/2606/tools/post-processing/function-objects/forces/forces/);
[Python `subprocess` documentation](https://docs.python.org/3/library/subprocess.html);
[GNU Bash `set` manual](https://www.gnu.org/software/bash/manual/html_node/The-Set-Builtin.html);
[BashFAQ/105 on `set -e`](https://mywiki.wooledge.org/BashFAQ/105);
[GitHub protected branch documentation](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches);
and the `swipswaps` repositories listed above.

## Exactly how to use

### A. Just view the site (static, no backend)
Open <https://swipswaps.github.io/foil-cfd-site/>. If you loaded it during a
deploy and see "App failed to load", hard reload once (Ctrl+Shift+R); after the
self-heal fix this is handled automatically.

### B. Run the app with the real solver (one command, recommended)
```bash
bash scripts/start-local.sh --open
# EVENT/ERROR/SYSTEM/APP JSONL + logs/local-stack-<utc>-<pid>.jsonl
# URL: http://127.0.0.1:4174/foil-cfd-site/
```
Use `bash scripts/start-local.sh --check` for a non-interactive startup check,
`--no-build` to reuse `dist/`, `--port N` for another port, or
`--no-start-backend` when you manage Docker yourself. Lower-level/manual
alternative:
```bash
docker compose -f docker-compose.openfoam.yml up -d --build backend
curl -sS http://127.0.0.1:8002/api/health
# -> {"status":"online","solver_available":true,...}
bash scripts/serve-local.sh --build --port 4174
```
Open `http://127.0.0.1:4174/foil-cfd-site/hydro.html` (or use `--open`). The
pill should read "Live solver ready". `start-local.sh` (and the lower-level
`serve-local.sh`) serves the built app at both the root and base path and
proxies `/api` on one origin, so there is no CORS, mixed-content, or
local-network prompt; the launcher prints `EVENT` / `ERROR` / `SYSTEM` / `APP`
JSONL and mirrors it to `logs/local-stack-<utc>-<pid>.jsonl`. If you instead
open the GitHub Pages site, click **Connect local backend** and grant the
local-network prompt.
Light backend without the solver: `docker compose up -d --build backend`
(health online, `solver_available:false`). Solver concurrency defaults to one
job; set `FOIL_MAX_CONCURRENT_SOLVES` to allow more (and `FOIL_MAX_JOBS` /
`FOIL_JOB_TTL_DAYS` to adjust retention).

### B2. Validate a CAD export before solving

Any CAD tool can export STL or OBJ; the backend normalizes that export before
it becomes a case. This is the shared adapter for Onshape, FreeCAD, CadQuery,
gmsh, OpenVSCAD, and OpenVSP:

```bash
curl -sS -X POST \
  "http://127.0.0.1:8002/api/geometry/inspect?filename=cube.stl&units=mm" \
  -H 'Content-Type: application/octet-stream' \
  --data-binary @backend/fixtures/cube.stl
```

The JSON manifest reports source SHA-256, units, bounds, dimensions in metres,
triangle/vertex counts, surface area, volume, watertightness, edge defects, and
orientation. An export that is open or inconsistently oriented is rejected as a
CFD candidate instead of silently producing a leaking mesh. The sidebar shows
the same watertight/edge status after an STL or OBJ upload when the backend is
online. STEP/STP can be previewed locally in the browser 3D file player
(OpenCASCADE WebAssembly), but are not accepted by this backend watertightness
layer yet; export STL or OBJ for CFD. Parasolid still needs a CAD kernel and is
not accepted by this layer.

### B2b. Arbitrary STL/OBJ 3D GCI (asynchronous screening)

Upload a closed STL or OBJ and reference values as multipart form data:

```bash
curl -sS -X POST http://127.0.0.1:8002/api/geometry/gci \
  -F "file=@backend/fixtures/gci-bluff-box.stl;filename=gci-bluff-box.stl" \
  -F units=m -F speed_ms=10 -F aoa_deg=4 -F iterations=120
# poll GET /api/jobs/<job_id> until completed/failed; result is under .result
```

The endpoint validates before queueing (known units, watertight/manifold
single positive-orientation component, finite dimensions), stores the exact
bytes with a checked SHA-256, runs three snappyHexMesh levels in a background
thread, and exposes per-tool/per-level progress, log hashes, `checkMesh`
quality, wall-patch validation, `yPlus`, force coefficients, `h_m` from actual
cells and the fixed domain volume, and Cd/Cl GCI status. Optional request/policy
fields include `turbulence` (`kOmegaSST`, `kEpsilon`, or `laminar`),
`wall_layers`, `refinement_box_level` / `refinement_box_margin` for a
body-hugging refined region, and `surface_features` (runs
`surfaceFeatureExtract` with included angle 150 before snappy so sharp edges
are preserved). On a light backend it returns a labelled synthetic preview and
never writes evidence. Blank reference values are derived from bounds and
tagged `derived_from_bounds`; uploads stay **screening / unverified geometry**
unless their SHA-256 matches recorded evidence. The named benchmark now passes:
`docs/evidence/gci-stl-benchmark.json` (fixture `gci-ellipsoid.stl`,
laminar Re≈97, three levels, Cd/Cl GCI ok, Mesh OK, y+≤300); the older
bluff-box attempt is superseded. `scripts/gci-stl-e2e.sh` is the host runner
and only writes the evidence file after every gate passes.

Mesh-quality gate policy (documented in the evidence): primary gate is standard
`checkMesh` `Mesh OK`; the stricter `checkMesh -allGeometry -allTopology` run is
recorded as advisory because split-hex snappy transition/snap cells commonly
produce concave cells while standard single-phase solves run on them. Sources
used for the fix:

- OpenFOAM user guide, snappyHexMesh (features/refinement/layers):
  <https://www.openfoam.com/documentation/user-guide/4-mesh-generation-and-conversion/4.4-mesh-generation-with-the-snappyhexmesh-utility>
- OpenFOAM layer-addition reference:
  <https://doc.openfoam.com/2606/tools/pre-processing/mesh/generation/snappyhexmesh/layers>
- OpenFOAM-dev GitHub case dictionaries (`snappyHexMeshDict.cfg`,
  `surfaceFeatureExtractDict.cfg`):
  <https://github.com/OpenFOAM/OpenFOAM-dev/blob/master/etc/caseDicts/mesh/generation/snappyHexMeshDict.cfg>
- CFD-Online forum thread on `checkMesh -allGeometry` concave cells:
  <https://www.cfd-online.com/Forums/openfoam-meshing/257368-resolving-high-concave-cells-after-snappyhexmesh-question-about-checkmesh.html>
- Public GitHub snappyHexMesh + `surfaceFeatureExtract` example:
  <https://github.com/ignaciobartol/snappyHexMesh-example-surface>

### B3. Verify the external-aero case (host, OpenFOAM)

The hydrofoil case was verified on a host on 2026-12-25 (Cd 0.0405, Cl 0.2256);
the building case was verified on 2026-12-05 (Cd 1.148, Cl -0.0187). Re-run this
proof after changing the body geometry, mesh, or numerics; a verified external
case must keep `docs/evidence/external-case-<case_id>.json` consistent with the
run:

```bash
bash scripts/verify-external-case.sh                 # hydrofoil (default)
FOIL_CASE=building bash scripts/verify-external-case.sh
```

For a fast check that the function objects load without waiting for the full
300-step solve (about a minute):

```bash
bash scripts/verify-external-case.sh --smoke
```

The smoke copies the case, sets `endTime 2`, runs `blockMesh`,
`snappyHexMesh`, and two `simpleFoam` steps, and asserts that
`postProcessing/forces/<time>/force.dat` (newtons) or
`postProcessing/forceCoeffs/<time>/coefficient.dat` (Cd/Cl) appears. It prints `SMOKE PASS` with the file path
and last data row, or `SMOKE FAIL` with the exact OpenFOAM warning and the
`postProcessing` tree.

The full run builds the backend, checks `/api/health` and `/api/cases`, runs
`case_id=hydrofoil` by default (or `FOIL_CASE=building`), polls to completion,
and accepts either force output. It
prints `PASS: job … produced force output (Cd=…, Cl=…)` only when Cd/Cl were
computed with the catalog reference area. It also stops early if the log
contains `Unknown function type`, which is what happens when a function object
is missing `libs ("libforces.so")`.

### C. Frontend dev
```bash
npm ci
npm run dev                       # http://localhost:5173/
# production preview:
VITE_BACKEND_URL=http://127.0.0.1:8002 npm run build
npx vite preview --port 4173 --strictPort --host 127.0.0.1
```

### D. Tests

Python geometry and backend tests (no browser, no Docker, no user):
```bash
python3 -m unittest discover -s backend -p 'test_*.py' -v
```
The suite now covers 133 tests: the geometry adapter (ASCII/binary STL, OBJ
quads, unit conversion, watertight vs open meshes, connected components,
finite-coordinate checks, deterministic manifests, invalid inputs), the
arbitrary STL/OBJ GCI source contract, fixture manifests (including 3DBenchy),
evidence recompute (`test_gci_stl_evidence_recomputes`), case-builder
determinism, non-metre unit scaling, OBJ conversion hashes, angle-of-attack
rotation, refinement-box/feature/laminar options, finite-wing flow-case
iteration/rho/field/patch, conformal H-grid topology and wall-normal grading
coverage (including the 14-wing/15-tip block split, blunt LE/TE closure and
selected R=1.2 / 4-layer y+ target), both-Cd/Cl finalize gating and
log parsers, job retention, the OpenFOAM force parser (six-group and four-group
rows, latest-time selection, reference-area gating), the case catalog's
unverified-screening flag, and structural gates on the external template
(required dictionaries, `body` patches, closed body STL, and an evidence-file
requirement before an external case may be marked verified).

Playwright browser tests:

Offline / static + components (no backend needed):
```bash
npm ci && npm run build
npx vite preview --port 4175 --strictPort --host 127.0.0.1 &
PLAYWRIGHT_BASE_URL=http://127.0.0.1:4175/foil-cfd-site \
  npx playwright test tests/e2e/foil-static.spec.ts tests/e2e/foil-ux.spec.ts \
    tests/e2e/foil-offline.spec.ts tests/e2e/foil-components.spec.ts
```

Recorded demo clips (needs the same-origin server + backend):
```bash
bash scripts/serve-local.sh --port 4399 &
bash scripts/record-demo.sh          # writes public/media/*.mp4 and stills
```
`tests/e2e/demo-use-case.spec.ts` forces video on and is excluded from CI.
Finite-span 3D structured GCI tools:
```bash
bash scripts/gci-finite-wing-e2e.sh --mesh-only
bash scripts/gci-finite-wing-e2e.sh --levels 1 2 3 --iterations 1200 --resume
bash scripts/verify-finite-wing-gci.sh         # verify/export newest run + telemetry
bash scripts/verify-finite-wing-gci.sh --ui    # also record UI evidence
bash scripts/record-finite-wing-evidence.sh   # requires FOIL_API backend
bash scripts/watch-finite-wing-gci.sh          # live root + active-level monitor
```
`--resume` without `--out` reuses the newest incomplete
`backend/jobs/finite-wing-gci-*` root and skips levels that already have a
matching `level-result.json`; an interrupted level directory is removed for a
clean restart, and an advisory `.run.lock` plus active-pipeline PID check
prevents two resume runs colliding. Progress is printed live (tool
start/finish plus 15 s heartbeats with the latest `Time=`).
`scripts/watch-finite-wing-gci.sh` follows the active level automatically and
prints one JSON record per line with labels: `EVENT <exact events.jsonl line>`,
`ERROR <verbatim error record>`, `SYSTEM <host/process/active-level snapshot>`,
and `APP <raw application log lines>`; finished levels do not print false stalls.
`scripts/watch-job.sh --once <level-dir>` remains the compact human snapshot.
Long-running commands / CI watches must not stall silently for more than 2 s:
```bash
# generic wrapper: emits STALL JSON every >=2 s of silence + RUN/EXIT events
bash scripts/run-with-stall-telemetry.sh --stall-seconds 2 -- <command...>
# GitHub Actions watch convenience wrapper (do NOT pipe through tail)
bash scripts/gh-run-watch-telemetry.sh <run-id> --exit-status --interval 15
```
STALL rows include `elapsed_s`, `silent_s`, child `pid`/`state`/`rss_kb`/
`cpu_ticks`, `load1`, and `last_line`; every row is mirrored to
`logs/stall-telemetry-<utc>-<pid>.jsonl`. Piping through `tail` buffers until
EOF and hides stalls, so use the wrapper directly.
The pipeline writes
`backend/jobs/finite-wing-gci-*/{events.jsonl,errors.json,gci.json,evaluation.json}`;
`scripts/verify-finite-wing-gci.sh` validates hashes/counts and writes
`{evaluation-summary.json,gci_errors.json,telemetry-once.jsonl}` beside them,
and `--require-pass` fails unless the run status is `completed`. The recorder
writes `docs/evidence/screenshots/gci-finite-wing-ui.mp4`, the key PNGs and
`gci-finite-wing-ui-evaluation.json` (built-in WebM first, screenshot-frame MP4
fallback if needed).

Online (needs a running backend + a build that points at it):
```bash
docker compose -f docker-compose.openfoam.yml up -d --build backend
VITE_BACKEND_URL=http://127.0.0.1:8002 npm run build
npx vite preview --port 4173 --strictPort --host 127.0.0.1 &
PLAYWRIGHT_BASE_URL=http://127.0.0.1:4173/foil-cfd-site FOIL_API=http://127.0.0.1:8002 \
  npx playwright test tests/e2e/foil-advanced.spec.ts tests/e2e/foil-geometry-gci.spec.ts tests/e2e/foil-components.spec.ts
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
| `malloc(): unaligned tcache chunk detected` in backend | Native heap corruption from newer VTK/NumPy/PyVista under job churn | Keep `backend/requirements.txt` on the pinned PyVista 0.43.5 / VTK 9.3.1 / NumPy 1.26.4 trio; upgrade only pure-Python packages |
| `Found another Vite preview process for this project` | Vite 8 command lock survives when the CI `npx` wrapper is killed | Both `vite preview` steps in `.github/workflows/deploy.yml` pass `--bypass-lock` |
| `UI GCI error: [object Object]` / HTTP 422 `String should match pattern '^(snappy3d|structured2d|structured3d)$'` | Running backend container predates the `structuredX3d` naming (stale image) | Rebuild/restart the current backend image (`docker compose -f docker-compose.openfoam.yml up -d --build backend`) or run a current image; verify `/api/health` and that the pattern includes `structuredX3d` |
| `scripts/verify-finite-wing-gci.sh --ui` leaves no proxy | Fixed 2026-12-29: cleanup trap had lost the function-local `server_pid` on function return | Script now uses file-scope `SERVER_PID`/`SERVE_LOG`; `bash -n` + cleanup smoke test kill 4397 |

## Repo layout
- `src/sections/` — Hero, CfdLab, HydroLab, ProjectShowcase, ReadmeSection
- `src/components/` — NavBar, Sidebar, BackendBadge, CpDistributionChart, CfdVtkViewer, ...
- `src/hooks/useBackendProbe.ts` — online/offline detection (reads `VITE_BACKEND_URL`)
- `src/lib/backendFetch.ts` — LNA `targetAddressSpace` helper
- `backend/` — FastAPI app, `cfd_analysis.py`, `job_retention.py`, `geometry_adapter.py`, `case_catalog.py`, `forces_reader.py`, `fixtures/`, `cases/hydrofoil/`, `cases/building/`, `cases/naca0012/`
- `docker-compose.openfoam.yml` — solver image (OpenFOAM 2312 + uvicorn)
- `tests/e2e/` — static, offline, advanced (online), components
