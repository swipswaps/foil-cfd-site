External-aero case template: flow over a closed 3D NACA 0012 hydrofoil.

STATUS: verified on the OpenFOAM host 2026-12-25 (Cd 0.0405, Cl 0.2256 at
300 iterations, checkMesh OK). The catalog records verified=True only because
docs/evidence/external-case-hydrofoil.json exists.

What it does:
1. blockMesh builds the background box (-4..8 x -4..4 x -4..4, flow +x).
2. snappyHexMesh carves constant/triSurface/body.stl out of that box and
   creates a `body` wall patch.
3. simpleFoam runs k-epsilon with the `forces` and `forceCoeffs` function
   objects. In OpenFOAM v2312, `forces` writes
   postProcessing/forces/<time>/force.dat (newtons; columns are total,
   pressure, viscous) plus moment.dat; `forceCoeffs` writes
   postProcessing/forceCoeffs/<time>/coefficient.dat (Cd/Cl/Cm). The backend
   accepts either and never treats moment.dat as a force. Both objects load
   libs ("libforces.so"); without it OpenFOAM warns "Unknown function type"
   and writes no force files even though the solve finishes.
4. The backend parses the latest forces.dat (newtons) and coefficient.dat
   (Cd/Cl/Cm when present) via backend/forces_reader.py.

Body: NACA 0012 section, chord 1 m, span 2 m, pitched 4 degrees nose-up about
the quarter chord (planform reference area 2 m^2).
Free stream: 11.3 m/s seawater, rho 1025 kg/m^3, nu 1e-6 m^2/s.
Regenerate the body STL with:

    python3 scripts/make_hydrofoil_stl.py backend/cases/hydrofoil/constant/triSurface/body.stl

Standards boundary: this is a screening case, not a validated foil design or a
cavitation/structural certification.
