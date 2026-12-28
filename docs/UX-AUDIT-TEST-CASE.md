# UX-AUDIT-001 — End-to-end CI computer-use UX audit

**Objective.** Prove in a real browser, on every CI run, that the guided hydrofoil design study takes a user from mission inputs to a reproducible deliverable, hands off honestly to the 3D Lab, passes accessibility and responsive checks, and produces video plus screenshot evidence.

**Scope.** Real Google Chrome (SwiftShader WebGL), desktop 1440×900 and phone 390×844 viewports, the local same-origin server, and the light backend in CI. The full OpenFOAM backend is verified separately by `scripts/record-study-demo.sh` and `docs/evidence/external-case-hydrofoil.json`.

**Where it runs.**
- CI: `.github/workflows/deploy.yml` → `Run advanced e2e` includes `tests/e2e/foil-ux-audit.spec.ts` and `tests/e2e/foil-geometry-gci.spec.ts`.
- Artifacts: `Upload CI UX audit artifacts` runs immediately after `Run advanced e2e` and saves `test-results/**/ux-audit/*.png` plus `video.webm` at 1280×800 before the offline suite cleans `test-results`; `Upload Playwright report` saves the combined report.
- Committed evidence: `public/media/foil-cfd-ux-audit.mp4` (1280×800, h264), `public/media/foil-cfd-ux-audit.png`, and ten `docs/evidence/screenshots/ux-audit-*.png`.

## Steps and expected results

| Step | Action | Expected result | Screenshot |
|---|---|---|---|
| 1 | Open `hydro.html` at 1440×900 | Heading `Cavitation-Safe Hydrofoil & Subsea Wing Engineering`, `Design study: e-Foil Cruiser`, non-empty solver status button, zero console errors | `ux-audit-01-hydro-mission.png` |
| 2 | Use the multiple-choice **Intent guide** | Racing deduces highest cavitation-safe speed; efficiency deduces best non-cavitating L/D; solver-ready states the geometry delta; e-Foil + clear + screening report deduces the export recommendation and action | `ux-audit-00-intent-guide.png` |
| 3 | Press `Review geometry` | Delta table compares study span/chord/angle/speed with the verified 3D case and marks each within or outside the envelope | `ux-audit-02-geometry-delta.png` |
| 4 | Press `Compute envelope`; export CSV | Nine operating points; CSV header starts `speed_kt,aoa_deg` and contains lift, drag, L/D, Reynolds number, cavitation number, and margin | `ux-audit-03-operating-envelope.png` |
| 5 | Press `Prepare solver & report`; export HTML report and JSON manifest | Preflight names the parametric generated case and reference; HTML contains `Hydrofoil Screening Deliverable`, `Deduced intent:` and `Assumptions ledger`; manifest has `notCodeCompliant: true`, `compatibility.depthModelled: false`, and `intent` labels | `ux-audit-04-preflight-report.png` |
| 6 | Press `Run GCI (3 meshes)` on the light backend | Labelled `SYNTHETIC PREVIEW · not OpenFOAM`; status complete/inconclusive; three mesh-level rows with cells, h, Cd, Cl; Cd GCI %, apparent order p, extrapolated Cd, asymptotic ratio; matches current inputs | `ux-audit-07-gci-panel.png` |
| 7 | Save candidate, change chord, save a second, compare | Two candidate rows; best markers; chart `Best L/D by candidate`; CSV export contains both names; HTML export contains `Hydrofoil Trade Study Comparison`; JSON, load, clear, remove controls present | `ux-audit-08-trade-study.png` |
| 8 | Open Physics boundary screens; switch material/cap thickness; export JSON | Free-surface, cavitation, structural, low-Re and unsteady cards visible; aluminium + 3 mm cap triggers `exceeds the 276 MPa allowable`; carbon + 4 mm + SF 2 passes; exported JSON has `foil-physics-screens/1`, structural `pass` and free-surface `clear` | `ux-audit-09-physics-screens.png` |
| 9 | Run axe-core WCAG (Web Content Accessibility Guidelines) 2 A/AA on the hydro page | Zero serious or critical violations | — |
| 10 | Press `Open 3D Lab with study inputs` | Dismissible `Study inputs received: e-Foil Cruiser` banner appears with deltas; Deliverable panel shows verdict, deduced intent, assumptions, and report/manifest buttons | `ux-audit-05-lab-handoff.png` |
| 11 | Run axe-core WCAG 2 A/AA on the 3D Lab | Zero serious or critical violations | — |
| 12 | Resize to 390×844; open and close the sidebar | Horizontal overflow ≤ 2 px; sidebar opens on `#nav-burger` and closes on `Escape` | `ux-audit-06-phone-sidebar.png` |
| 13 | Check collected console and page errors | No non-benign errors (favicon, WebGL fallback, and loopback probe noise are explicitly allowed) | — |

## Record and verify locally

```bash
cd /home/owner/Documents/6af8cd4d-b390-83ea-80a1-abdf7f0df839/foil-cfd-site
bash scripts/serve-local.sh
PLAYWRIGHT_CHROME_PATH=/path/to/chrome npx playwright test tests/e2e/foil-ux-audit.spec.ts --project=desktop-chrome
bash scripts/record-ux-audit.sh
```

`scripts/record-ux-audit.sh` runs the exact CI test with `--retries=0`, copies the ten screenshots to `docs/evidence/screenshots/ux-audit-*.png`, and converts the Playwright WebM recording to `public/media/foil-cfd-ux-audit.mp4` plus its poster with `ffmpeg` (`libopenh264`). For local recording against the light preview backend, run a `serve_local.py` instance with `--api http://127.0.0.1:8005` and pass its URL as `PLAYWRIGHT_BASE_URL`.

Measured 2026-12-25 in Chrome 159 with SwiftShader: `1 passed`, axe violations `[]` on both pages, phone overflow `0 px`, console errors `[]`; MP4 2,116,190 bytes, 1280×800, 293.76 s. Logs: `logs/ux-closeout/foil-cfd-2026-12-24/live-backend/ux-audit-*.log` in the harness repository. Host GCI evidence: `docs/evidence/hydrofoil-gci-real.json` (inconclusive at 150 iterations), `docs/evidence/hydrofoil-gci-real-v2.json` (better-scaled 120 iterations, also inconclusive), `docs/evidence/hydrofoil-gci-real-v3.json` (kOmegaSST blended wall functions, 100 iterations, body y+ averages 1302 / 1027 / 877, inconclusive), `docs/evidence/hydrofoil-gci-real-v4.json` (5 prism layers + kEpsilon, 42k/73k/120k cells, y+ averages 176 / 97 / 81, Mesh OK; GCI still inconclusive: p=5.33/GCI 20.7%/ratio 0.808, Cl oscillatory), `docs/evidence/hydrofoil-gci-real-v5.json` (0.0015 m first layer, ~99% face coverage, 44,314 / 72,921 / 123,514 cells, Mesh OK, y+ averages 341 / 330 / 314, GCI still inconclusive; real UI screenshot `docs/evidence/screenshots/gci-v5-real-ui.png`), and `docs/evidence/hydrofoil-gci-real-v6.json` (finer 54/62/70-block family, 1.3 mm first layer, 123,696 / 178,646 / 250,033 cells, 99.6-99.9% coverage, all Mesh OK, body-average y+ 269 / 264 / 277 under 300, avg/max UI + local-max warning verified in Chrome `docs/evidence/screenshots/gci-v6-real-ui.png`; GCI still inconclusive); host parametric solve evidence: `docs/evidence/parametric-hydrofoil-solve.json` (64,160 cells, Cd 0.0519, Cl 0.3834 at 60 iterations).

## Arbitrary STL/OBJ GCI spec (2026-12-27)

`tests/e2e/foil-geometry-gci.spec.ts` adds two real-Chrome checks alongside
`UX-AUDIT-001`:

- **API:** `POST /api/geometry/gci` rejects an empty/open mesh and unknown units
  with HTTP 400, accepts a multipart upload of `backend/fixtures/gci-bluff-box.stl`,
  returns a queued job whose source SHA-256 matches the fixture, polls
  `GET /api/jobs/{job_id}` to completion, and verifies `kind=geometry-gci`,
  `mesh_mode=snappyStl3d`, `provenance.label = screening / unverified geometry`,
  and a labelled synthetic preview when the backend has no OpenFOAM
  (`solver_available=false`, the CI light backend); a host OpenFOAM backend
  returns `synthetic=false`.
- **UI + accessibility:** on `hydro.html` at step **Solver & report**, upload
  the bluff-box STL through the **Arbitrary STL/OBJ 3D GCI** panel, assert the
  watertight/48-triangle/orientation/units/SHA provenance line, run it, poll to
  a `GCI COMPLETE|GCI INCONCLUSIVE|FAILED` result, assert the provenance badge
  `screening / unverified geometry` and `source sha256:` line, screenshot
  `geometry-gci-result.png` under `test-results/.../geometry-gci/`, run axe-core
  scoped to `.hydro-stl-gci-panel` (zero serious/critical), and assert zero
  non-benign console/page errors. Video is forced on and converted for
  `docs/evidence/screenshots/gci-stl-synthetic-ui.mp4` (+ `.png`).

Measured locally on 2026-12-27 in Chrome 159:

- **Light backend:** `4 passed (1.1m)` — STL API poll, closed OBJ multipart
  acceptance (materially converted and tagged `format: obj`; light synthetic
  preview), recorded ellipsoid fixture provenance `verified benchmark fixture`
  (matching `docs/evidence/gci-stl-benchmark.json` SHA), and the browser UI
  upload/poll/provenance/axe flow; synthetic screenshot and MP4 written.
- **Host OpenFOAM backend:** `2 passed, 2 skipped (6.4m)` — the API test and
  the UI browser test both ran a real three-level `snappyHexMesh` +
  `simpleFoam` job to completion (the two light-only tests skip by design on a
  solver host), polled progress, rendered three mesh-level rows with `Mesh OK`,
  provenance `screening / unverified geometry`, gate failures, axe clean, zero
  non-benign console errors; host screenshot/MP4 at
  `docs/evidence/screenshots/gci-stl-host-ui.png` / `.mp4`. The host probe fix
  gives the first loopback/private backend candidate the 10 s first-paint grace
  so a busy first paint cannot silently fall through to a stale backend on
  another port.

The named benchmark now passes: `docs/evidence/gci-stl-benchmark.json`
(`gci-ellipsoid.stl`, laminar Re≈97, Cd/Cl GCI ok, Mesh OK, y+≤300);
the earlier bluff-box inconclusive attempt is superseded.

## What will fail

- A broken handoff link, missing download, changed report/manifest schema, wrong deduced-intent label or absent Deduced intent in the report fails steps 2–5 and 7 immediately.
- Any serious or critical accessibility violation fails steps 6 and 8.
- Horizontal overflow on a 390 px phone, a stuck sidebar, or non-benign console errors fail steps 9–10.
- On a static-only Pages host the solver status will report offline; this test asserts the study and handoff flow, not a completed OpenFOAM solve. Run `tests/e2e/foil-study.spec.ts` and `scripts/record-study-demo.sh` for the full local-backend path.
- The CI audit returns a **synthetic GCI preview** on the light backend and does not run OpenFOAM. Host attempts `docs/evidence/hydrofoil-gci-real.json` (150 iterations), `hydrofoil-gci-real-v2.json` (120 iterations on better-scaled meshes), `hydrofoil-gci-real-v3.json` (100 iterations, kOmegaSST, y+ 877-1302), `hydrofoil-gci-real-v4.json` (100 iterations, 5 prism layers + kEpsilon, y+ 81-176), `hydrofoil-gci-real-v5.json` (100 iterations, 5 prism layers at 0.0015 m, ~99% face coverage, y+ 314-341), and `hydrofoil-gci-real-v6.json` (80 iterations, finer 54/62/70-block family at 1.3 mm, 99.6-99.9% coverage, y+ 264-277 ≤300) were all inconclusive. Neither proves mesh convergence or validates cavitation, free-surface, structural, or class-rule behavior. Root-cause probes and the fixed-mesh plan are in `docs/GCI-VERIFICATION-PLAN.md`. Structured 2D verification (`POST /api/hydrofoil/gci mode=structured2d`, `docs/evidence/hydrofoil-gci-structured-2d.json`) **completed** with Cd/Cl GCI ok and is verified in Chrome `docs/evidence/screenshots/gci-structured-2d-real-ui.png`; the CI audit also exercises the structured button on the synthetic-preview path.
