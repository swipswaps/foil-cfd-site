FOIL.CFD scripts
================

Maintained tools
----------------
bootstrap_gh_pages.sh
    Idempotent GitHub Pages bootstrap: creates the repo if missing, enables
    Pages (build_type=workflow), pushes main, watches the run, polls the URL.

test_cfd_tools.sh
    Backend API smoke test. Usage: bash scripts/test_cfd_tools.sh [base-url]
    Default base: http://127.0.0.1:8002. Exits non-zero on any failed check.
    Normalizes curl's 000 and allows 30 s for the cold PyVista import.

make_demo_vtp.py
    Generates public/demo/surface.vtp (static 3D wing, 246 pts / 320 polys)
    for the backend-less CFD lab. Stdlib only; reproducible.

watch-job.sh
    Live evidence for one OpenFOAM job read directly from the job artifacts, so
    it works even on a backend that predates the message API: status, progress
    (Time/Cd/residuals/continuity), system (elapsed/timeout/log age/load/mem/
    disk/pid), events, the application log lines, and an idle stall block.
    The app and bench surface the same stream. Usage:
    bash scripts/watch-job.sh [job-id]   (default: newest under backend/jobs)
    Env: FOIL_WATCH_INTERVAL=5 FOIL_STALL_SECONDS=5 FOIL_SOLVER_TIMEOUT=1500

e2e-local.sh
    Build (optional), start vite preview directly with node on a free port,
    wait for HTTP 200, run Playwright against that base URL, and always stop
    the preview on exit (Ctrl-C included). Avoids fixed ports and stopped or
    zombie preview servers. Usage:
    bash scripts/e2e-local.sh [--build] [playwright args...]

make_building_stl.py
    Writes the closed 1 m x 1 m x 2 m building body STL for the external-aero
    case. Usage: python3 scripts/make_building_stl.py <output.stl>
    Stdlib only; deterministic; the output passes the geometry adapter as
    watertight. Re-run after changing the body dimensions.

verify-external-case.sh
    Host verifier for the external-aero template. Builds the OpenFOAM backend,
    runs case_id=building, polls to completion, and asserts that
    postProcessing/forces parsed into newtons plus Cd/Cl. Prints measured
    health, cases, job status, and force summary. Exits 2 when Docker/curl/
    python3 is absent (run it on the host, not in the sandbox). Usage:
    bash scripts/verify-external-case.sh
    Overrides: FOIL_API, FOIL_CASE, FOIL_MAX_WAIT.

serve-local.sh
    Recommended local entry point. Serves the built app under /foil-cfd-site/
    and proxies /api to http://127.0.0.1:8002 on one origin, so the browser uses
    the solver without CORS, mixed content, or a local-network prompt. Builds
    dist if missing. Usage: bash scripts/serve-local.sh [--build] [--port N]
    [--api URL] [--listen HOST:PORT] [--dist DIR]. Env: FOIL_API.

serve_local.py
    The HTTP server behind serve-local.sh: static files plus an /api reverse
    proxy, base-path aware, loopback-bound by default. Usage:
    python3 scripts/serve_local.py --dist dist --base /foil-cfd-site/
    --api http://127.0.0.1:8002 --listen 127.0.0.1:4399

start-local.sh
    One-command local stack: checks /api/health, starts the OpenFOAM backend
    via docker compose only if down, builds the same-origin app, serves
    127.0.0.1:4174, optionally opens the browser, and streams EVENT / ERROR /
    SYSTEM / APP JSON lines to stdout and logs/local-stack-<utc>-<pid>.jsonl.
    Usage: bash scripts/start-local.sh [--open] [--check] [--port N]
    [--no-build] [--no-start-backend] [--api URL] [--heartbeat SECONDS].
    --check starts, verifies UI + proxied health, then stops the local server
    (previews/errors include remediation and non-zero exit).

local_stack.py
    Python implementation behind start-local.sh: backend health/start, build
    with same-origin env, serve_local process supervision, HTTP/API readiness,
    host/system snapshots, structured JSONL telemetry, signal cleanup and
    already-running detection.

record-demo.sh
    Records the Playwright walkthroughs (tests/e2e/demo-use-case.spec.ts) and
    converts the webm output to public/media/*.mp4 plus poster stills. Needs the
    same-origin server running and the backend up for the live clip. Usage:
    bash scripts/serve-local.sh --port 4399 & bash scripts/record-demo.sh

record-benchy-e2e.sh
    One-command Playwright/Chrome 3DBenchy arbitrary-STL walkthrough. Checks
    backend health at FOIL_API, builds same-origin and starts its own preview at
    PLAYWRIGHT_BASE_URL (default http://127.0.0.1:4173/foil-cfd-site) when not
    already serving, runs tests/e2e/foil-benchy-walkthrough.spec.ts with
    BENCHY_E2E=1, copies six benchy-e2e-*.png screenshots to
    docs/evidence/screenshots/, encodes the WebM to
    public/media/foil-cfd-3dbenchy-e2e.mp4 (H.264 Baseline, 5 fps) plus poster,
    and always stops its preview (existing evidence kept on failure). Env:
    FOIL_API, PLAYWRIGHT_BASE_URL, BENCHY_E2E_PORT, PLAYWRIGHT_CHROME_PATH.
    Verified 2026-12-29: 1 passed (27.9 m), 6 screenshots, 770.0 s MP4;
    auto-preview + cleanup smoke-tested with a forced browser launch failure.

render-flow-frames.py
    PyVista offscreen renderer run inside the OpenFOAM backend container under
    xvfb-run. Reads the completed job's finest level(-3) OpenFOAM case, extracts
    the mid-plane y=0 velocity/pressure slice and body patch, writes rotated
    frames plus 3D/side/pressure stills, and emits summary.json.

render-flow-evidence.sh
    One-command flow-field evidence render. Checks backend health and container
    xvfb/ffmpeg deps, runs render-flow-frames.py under Xvfb, encodes the 120
    frames to public/media/foil-cfd-3dbenchy-flow.mp4 (H.264 Baseline, 12 fps,
    10 s), traces 49 OpenFOAM level-3 streamlines (1,626 points) with
    vtkStreamTracer into public/demo/benchy-flow-streamlines.json, copies stills
    to docs/evidence/screenshots/benchy-flow-*.png and summary to
    docs/evidence/flow-field-3dbenchy.json, verifies decode rc=0, and cleans its
    render directory. Usage: bash scripts/render-flow-evidence.sh [JOB_ID]
    (default: recorded 3DBenchy job 20a4ac9b...). Env: FLOW_FRAMES.

run-with-stall-telemetry.sh
    Run any command without silent stalls. Streams stdout/stderr unchanged and
    emits STALL JSON every >=2 s of silence (elapsed, silent time, child PID,
    state, RSS, CPU ticks, load1, last output line) plus RUN/EXIT events; logs
    each row to logs/stall-telemetry-<utc>-<pid>.jsonl. Usage:
    bash scripts/run-with-stall-telemetry.sh [--stall-seconds 2] -- <command...>
    Do not pipe through tail (tail buffers until EOF and hides stalls).

run_with_stall_telemetry.py
    Python implementation of the stall-telemetry wrapper: select-loop over the
    child pipe, 0.2 s poll, empty-chunk EOF break, /proc pid stats, JSONL mirror,
    SIGINT forwarding/exit code propagation.

gh-run-watch-telemetry.sh
    Convenience wrapper for GitHub Actions runs with the 2 s stall telemetry:
    bash scripts/gh-run-watch-telemetry.sh <run-id> [gh run watch args...]
    Example: bash scripts/gh-run-watch-telemetry.sh 52844589092 --exit-status --interval 15

verify-real-upload.mjs
    Real-browser proof of the per-model solved-streamline upload path (no route
    mocks): drives a real solved STL through the sidebar, waits for the live
    /api/flow-match matched=true response and the real streamlines.json 200,
    and asserts the solved-job note/toggle/transcript labels. Emits stage logs
    with elapsed seconds and a JSON summary; on failure prints diagnostics and
    takes a screenshot. Usage:
      node scripts/verify-real-upload.mjs
      FOIL_BENCHY_STL=/path/to/3dbenchy.stl node scripts/verify-real-upload.mjs
    Without FOIL_BENCHY_STL it auto-discovers a completed local backend job
    (backend/jobs/*/source/body.stl matching a 3DBenchy job), then
    tests/fixtures/3dbenchy.stl.
    Env: FOIL_BASE_URL, FOIL_BENCHY_STL, FOIL_SCREENSHOT, FOIL_CHROME_PATH,
    FOIL_TIMEOUT_MS.
    The companion env-gated Playwright case is
    tests/e2e/foil-real-upload.spec.ts (skipped unless FOIL_BENCHY_STL is set).

record-flow-viewer.sh
    Real-Chrome walkthrough of the solved GCI flow viewer using the local
    backend: loads /?job=<id>#cfd, switches Solved surface -> Flow field slice,
    toggles velocity vectors, rotates/zooms, probes, switches to pressure, saves
    screenshots and encodes the WebM to
    public/media/foil-cfd-3dbenchy-flow-viewer.mp4 (H.264 Baseline) plus poster.
    Usage: bash scripts/record-flow-viewer.sh [JOB_ID]. Env: FOIL_API,
    PLAYWRIGHT_BASE_URL, FLOW_VIEWER_PORT, FLOW_JOB_ID.

gci-finite-wing-e2e.sh
    Thin wrapper for finite_wing_gci_e2e.py: deterministic graded half-wing
    GCI pipeline. Supports --mesh-only, --levels, --iterations, --resume,
    --openfoam-mode auto|host|docker. Prints live tool start/finish and 15 s
    heartbeats with the current simpleFoam Time. --resume without --out reuses
    the newest backend/jobs/finite-wing-gci-* root and skips matching completed
    levels. Writes level cases under backend/jobs, events.jsonl, errors.json,
    evaluation.json, and primary evidence only on a full gate pass (else the
    labelled attempt evidence).

finite_wing_gci_e2e.py
    Reusable Python implementation behind gci-finite-wing-e2e.sh: wall-strip
    grading, blockMesh/checkMesh/simpleFoam/yPlus/forceCoeffs, GCI finalize,
    primary/advisory mesh gates, y+/residual/drift gates, and structured
    event/error/evaluation schemas (foil-cfd.gci.*.v1).

record-finite-wing-evidence.sh
    Records the live finite-span 3D GCI UI flow in Chrome through the
    same-origin local proxy. Uses Playwright built-in WebM video, converts to
    H.264 MP4, falls back to a screenshot-frame MP4 if needed, verifies with
    ffprobe, and writes screenshots + gci-finite-wing-ui-evaluation.json.

finite_wing_ui_evidence.mjs
    Node/Playwright driver behind record-finite-wing-evidence.sh; captures
    screenshots, DOM result table, localStorage result, events/errors and
    video/fallback frames.

watch-finite-wing-gci.sh
    Thin wrapper for finite_wing_telemetry.py. Auto-follows the newest
    finite-wing-gci-* pipeline root and prints verbatim JSON-line records:
    EVENT (exact events.jsonl line), ERROR (verbatim error row), SYSTEM
    (host/mem/disk/process/active-level snapshot), APP (raw relevant
    application log lines). Env: FOIL_WATCH_INTERVAL.

finite_wing_telemetry.py
    Python implementation of verbatim finite-wing telemetry; also imported by
    finite_wing_gci_e2e.py so future pipeline runs print EVENT/ERROR/SYSTEM/APP
    records to stdout directly.

verify-finite-wing-gci.sh
    Thin wrapper for finite_wing_gci_verify.py. Verifies a completed or
    inconclusive run without overwriting canonical files: checks
    events/errors hashes and counts, writes evaluation-summary.json,
    gci_errors.json and telemetry-once.jsonl under the run root, and prints
    verbatim EVENT/ERROR/SYSTEM/APP lines. Usage:
    bash scripts/verify-finite-wing-gci.sh [--require-pass] [--ui] [root]
    Env: FOIL_GCI_ROOT (default: newest finite-wing-gci-* root).

finite_wing_gci_verify.py
    Python implementation behind verify-finite-wing-gci.sh; optional --ui runs
    scripts/record-finite-wing-evidence.sh for the Chrome/Playwright UI flow.

One-shot repairs (not maintained here)
--------------------------------------
Repair and migration scripts that depend on machine-local inputs (for example
a /tmp source report with a fixed checksum) are deliberately kept out of
scripts/. They are archived under .repair-backups/ (git-ignored) so they cannot
be mistaken for reproducible tooling or re-run against a newer tree.

If a repair is needed again, promote a cleaned, self-locating version into
scripts/ with idempotent preconditions, a backup, a rollback, and a named
verification step.
