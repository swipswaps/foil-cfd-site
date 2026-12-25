# UX-AUDIT-001 — End-to-end CI computer-use UX audit

**Objective.** Prove in a real browser, on every CI run, that the guided hydrofoil design study takes a user from mission inputs to a reproducible deliverable, hands off honestly to the 3D Lab, passes accessibility and responsive checks, and produces video plus screenshot evidence.

**Scope.** Real Google Chrome (SwiftShader WebGL), desktop 1440×900 and phone 390×844 viewports, the local same-origin server, and the light backend in CI. The full OpenFOAM backend is verified separately by `scripts/record-study-demo.sh` and `docs/evidence/external-case-hydrofoil.json`.

**Where it runs.**
- CI: `.github/workflows/deploy.yml` → `Run advanced e2e` includes `tests/e2e/foil-ux-audit.spec.ts`.
- Artifacts: `Upload CI UX audit artifacts` runs immediately after `Run advanced e2e` and saves `test-results/**/ux-audit/*.png` plus `video.webm` at 1280×800 before the offline suite cleans `test-results`; `Upload Playwright report` saves the combined report.
- Committed evidence: `public/media/foil-cfd-ux-audit.mp4` (1280×800, h264, 73.36 s), `public/media/foil-cfd-ux-audit.png`, and six `docs/evidence/screenshots/ux-audit-*.png`.

## Steps and expected results

| Step | Action | Expected result | Screenshot |
|---|---|---|---|
| 1 | Open `hydro.html` at 1440×900 | Heading `Cavitation-Safe Hydrofoil & Subsea Wing Engineering`, `Design study: e-Foil Cruiser`, non-empty solver status button, zero console errors | `ux-audit-01-hydro-mission.png` |
| 2 | Press `Review geometry` | Delta table compares study span/chord/angle/speed with the verified 3D case and marks each within or outside the envelope | `ux-audit-02-geometry-delta.png` |
| 3 | Press `Compute envelope`; export CSV | Nine operating points; CSV header starts `speed_kt,aoa_deg` and contains lift, drag, L/D, Reynolds number, cavitation number, and margin | `ux-audit-03-operating-envelope.png` |
| 4 | Press `Prepare solver & report`; export HTML report and JSON manifest | Preflight names the fixed 3D case and its four limitations; HTML contains `Hydrofoil Screening Deliverable` and `Assumptions ledger`; manifest has `notCodeCompliant: true` and `compatibility.depthModelled: false` | `ux-audit-04-preflight-report.png` |
| 5 | Run axe-core WCAG (Web Content Accessibility Guidelines) 2 A/AA on the hydro page | Zero serious or critical violations | — |
| 6 | Press `Open 3D Lab with study inputs` | Dismissible `Study inputs received: e-Foil Cruiser` banner appears with deltas; Deliverable panel shows verdict, assumptions, and report/manifest buttons | `ux-audit-05-lab-handoff.png` |
| 7 | Run axe-core WCAG 2 A/AA on the 3D Lab | Zero serious or critical violations | — |
| 8 | Resize to 390×844; open and close the sidebar | Horizontal overflow ≤ 2 px; sidebar opens on `#nav-burger` and closes on `Escape` | `ux-audit-06-phone-sidebar.png` |
| 9 | Check collected console and page errors | No non-benign errors (favicon, WebGL fallback, and loopback probe noise are explicitly allowed) | — |

## Record and verify locally

```bash
cd /home/owner/Documents/6af8cd4d-b390-83ea-80a1-abdf7f0df839/foil-cfd-site
bash scripts/serve-local.sh
PLAYWRIGHT_CHROME_PATH=/path/to/chrome npx playwright test tests/e2e/foil-ux-audit.spec.ts --project=desktop-chrome
bash scripts/record-ux-audit.sh
```

`scripts/record-ux-audit.sh` runs the exact CI test with `--retries=0`, copies the six screenshots to `docs/evidence/screenshots/ux-audit-*.png`, and converts the Playwright WebM recording to `public/media/foil-cfd-ux-audit.mp4` plus its poster with `ffmpeg` (`libopenh264`).

Measured 2026-12-25 in Chrome 159 with SwiftShader: `1 passed`, axe violations `[]` on both pages, phone overflow `0 px`, console errors `[]`; MP4 1,435,940 bytes, 1280×800, 73.36 s. Logs: `logs/ux-closeout/foil-cfd-2026-12-24/live-backend/ux-audit-*.log` in the harness repository.

## What will fail

- A broken handoff link, missing download, or changed report/manifest schema fails steps 3–4 and 6 immediately.
- Any serious or critical accessibility violation fails steps 5 and 7.
- Horizontal overflow on a 390 px phone, a stuck sidebar, or non-benign console errors fail steps 8–9.
- On a static-only Pages host the solver status will report offline; this test asserts the study and handoff flow, not a completed OpenFOAM solve. Run `tests/e2e/foil-study.spec.ts` and `scripts/record-study-demo.sh` for the full local-backend path.
- The fixed 3D case does not inherit the study geometry; no cavitation, free-surface, structural, or class-rule certification is implied by a passing audit.
