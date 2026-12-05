FOIL.CFD
========

foil.cfd is a browser-first computational fluid dynamics (CFD) screening app
with a 3D surface, pressure and force estimates, and an optional local OpenFOAM
solve; the app and /api share one secure origin, so there are no CORS or
mixed-content problems and solver data stays private.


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

The bundled case (backend/cases/naca0012) is a 2D channel mesh, not an
airfoil. Replace it with snappyHexMesh plus a NACA0012 STL for a real
airfoil RANS case. The light backend runs synthetic previews; the OpenFOAM
backend runs blockMesh and simpleFoam and exports the solved surface.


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
