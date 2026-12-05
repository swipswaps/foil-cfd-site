External-aero case template: flow over a closed bluff body.

STATUS: unverified template. It has not been run on an OpenFOAM host yet, so
the catalog keeps verified=False and the UI must call it screening, not solver
output. Verify with:

    bash scripts/verify-external-case.sh

What it does:
1. blockMesh builds the background box (-5..10 x -5..5 x -1..8, flow +x).
2. snappyHexMesh carves constant/triSurface/body.stl out of that box and
   creates a `body` wall patch.
3. simpleFoam runs k-epsilon with the `forces` and `forceCoeffs` function
   objects. In OpenFOAM v2312, `forces` writes
   postProcessing/forces/<time>/force.dat (newtons; columns are total,
   pressure, viscous) plus moment.dat; `forceCoeffs` writes
   postProcessing/forceCoeffs/<time>/coefficient.dat (Cd/Cl/Cm). The backend
   accepts either and never treats moment.dat as a force. Both objects load `libs ("libforces.so")`; without it
   OpenFOAM warns "Unknown function type" and writes no force files even
   though the solve finishes.
4. The backend parses the latest forces.dat (newtons) and coefficient.dat
   (Cd/Cl/Cm when present) via backend/forces_reader.py.

Body: 1 m x 1 m footprint, 2 m tall (projected frontal area 2 m^2).
Free stream: 10 m/s air, rho 1.225 kg/m^3.
Regenerate the body STL with:

    python3 scripts/make_building_stl.py backend/cases/building/constant/triSurface/body.stl

Standards boundary: this is a screening case. It is not an ASCE/SEI 7-22
building load and not a substitute for a licensed engineer.
