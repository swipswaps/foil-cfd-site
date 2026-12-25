FOIL.CFD
========

foil.cfd is a browser-first computational fluid dynamics (CFD) screening app
with a 3D surface, pressure and force estimates, and an optional local OpenFOAM
solve; the app and /api share one secure origin, so there are no CORS or
mixed-content problems and solver data stays private.


WHAT'S NEW (2026-12-07)
-----------------------

- Run locally in one command: bash scripts/serve-local.sh (serves the app and
  proxies /api on one origin; no CORS, mixed content, or local-network prompt).
- In-app guide: "How to use every tool" (~65 controls and cards across 11 areas)
  with a filter and two recorded walkthroughs.
- URANS path: the backend can run pimpleFoam + k-omega SST with time-averaged
  coefficients. The cylinder's coarse mesh still damps shedding, so its target
  stays gated.
- Jobs survive a backend restart (job.json); the lift coefficient reads the
  correct forceCoeffs column.
- Demo clips: public/media/foil-cfd-demo-live-solve.mp4 and
  public/media/foil-cfd-demo-guide.mp4 (also linked from the in-app Guide).


HOW IT WORKS
------------

Browser: a static React/Vite app renders the body and charts.

Secure origin: the app and /api are served from one HTTPS origin by a local
proxy plus Tailscale Serve.

Local backend: FastAPI receives a job, copies the case, runs OpenFOAM
blockMesh and simpleFoam, and exports the surface and summary.

On the user's computer: Docker, OpenFOAM, Python/FastAPI, PyVista/VTK, the case
files, and the job output. The browser only renders and orchestrates.

Why local, not cloud: CFD jobs are bursty and can be large. Local compute keeps
marginal cost near zero, keeps geometry private, and avoids paying for idle
cloud machines.


RUN LOCALLY (RECOMMENDED)
-------------------------

Serve the built app and the API on one origin so the browser can use the
solver without Cross-Origin Resource Sharing (CORS), mixed-content, or
local-network prompts:

    bash scripts/serve-local.sh

It builds the site if needed, checks the backend, serves dist/ at
http://127.0.0.1:<port>/ and /foil-cfd-site/, and proxies /api to
http://127.0.0.1:8002. Open either URL.

Start the backend first if it is not running:

    docker compose -f docker-compose.openfoam.yml up -d --build

The GitHub Pages deploy is static-only: a public HTTPS page cannot call a
local http solver. Use the local server (or a same-origin tailnet HTTPS
proxy) for live solves.


USING THE APP
-------------

The in-app guide (nav: Guide) explains every tool and component: the sidebar
scene and solve controls, the 3D lab camera, probe, exports, and Cp chart, the
screening and solver cards, the hydro page, keyboard shortcuts, and
troubleshooting. Open it from the Guide link or the "How to use" button in the
3D Lab.

Quick start:
  1. Open hydro.html, answer the three multiple-choice Intent guide questions, pick a
     preset, and work through the four-step Design study (Mission, Geometry,
     Envelope, Solver & report) to export an operating envelope CSV, a
     self-contained HTML report, and a JSON manifest.
  2. In Solver & report press Run GCI (3 meshes). The light backend shows a labelled
     synthetic preview; the OpenFOAM host runs three nested meshes and reports the
     Grid Convergence Index (GCI) or an honest inconclusive warning.
  3. Name and Save design to trade study, vary span/chord/pitch/use-case, save at
     least two candidates, then compare best L/D, max safe speed, lift target, GCI
     and export the comparison CSV/HTML/JSON.
  4. Press "Open 3D Lab with study inputs". Live solve generates a parametric NACA
     0012 case from the study geometry and water properties, then attaches the
     completed job to the Deliverable panel.
  5. Use Physics boundary screens for free-surface/ventilation, cavitation,
     structural root-bending, low-Re transition and unsteady pitch indicators;
     export the JSON and read the stated limits.
  6. Probe the surface, switch Colour by, and export VTP/CSV/probe JSON.
  7. Screening cards, GCI and physics screens are estimates/indicators, not
     code-compliant design or class certification.

Completed jobs are saved on disk, so their status and analysis survive a
backend restart and reopen with the ?job=<id> URL parameter.


OVERVIEW
--------

FOIL.CFD is a portfolio and lab notebook for computational fluid dynamics,
computer-aided design, and real-time 3D simulation work. The site itself
doubles as a demonstration: the hero animation is a live React Three Fiber
scene rendering a cambered NACA 16-series airfoil with a particle flow field.

Stack: Vite, React, TypeScript, React Three Fiber, Three.js.


LOCAL DEVELOPMENT
-----------------

    npm install
    npm run dev

Vite serves at http://localhost:5173/. On first load, the app probes
http://127.0.0.1:8000/api/health. If the backend is up, the status pill
turns green. If not, the site runs in static mode — same experience as
the GitHub Pages deploy.

To run the optional backend locally (FastAPI + PyVista; synthetic previews):

    docker compose up --build -d

To run the OpenFOAM image with a real simpleFoam solve:

    docker compose -f docker-compose.openfoam.yml up -d --build

The default live case (backend/cases/hydrofoil) is a 3D NACA 0012 wing solved
with snappyHexMesh plus simpleFoam in seawater (1 m chord, 2 m span, 4 degrees
pitch). The fast channel placeholder (backend/cases/naca0012) remains for the
light backend and short checks; it is a rectangular channel, not an airfoil.
The light backend runs synthetic previews; the OpenFOAM backend runs blockMesh,
snappyHexMesh, and simpleFoam and exports the solved surface.


DEPLOYMENT
----------

Production builds deploy to GitHub Pages via GitHub Actions.

    ./scripts/bootstrap_gh_pages.sh

The script is idempotent. It creates the repository if missing, enables
Pages with build_type=workflow, pushes to main, watches the deploy run,
polls the Pages URL until HTTP 200, and opens it.

Manual equivalent:

    git push origin main
    gh run watch


SUPPORT
-------

foil.cfd is free and open-core. Donations support the free work now:

    Cash App:  https://cash.app/$swipswaps
    PayPal:    airjos@yahoo.com

Paid private deployments, white-label configurators, and engineering support
are planned, not yet offered. The donation link is not a purchase and does not
create a support contract.


LICENSE
-------

MIT
