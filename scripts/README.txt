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
    Env: FOIL_WATCH_INTERVAL=5 FOIL_STALL_SECONDS=60 FOIL_SOLVER_TIMEOUT=1500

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

One-shot repairs (not maintained here)
--------------------------------------
Repair and migration scripts that depend on machine-local inputs (for example
a /tmp source report with a fixed checksum) are deliberately kept out of
scripts/. They are archived under .repair-backups/ (git-ignored) so they cannot
be mistaken for reproducible tooling or re-run against a newer tree.

If a repair is needed again, promote a cleaned, self-locating version into
scripts/ with idempotent preconditions, a backup, a rollback, and a named
verification step.
